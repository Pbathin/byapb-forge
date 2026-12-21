import {el,text,button,badge,panel,field,select,input,textarea,metric,empty,alert,evidenceCard,table,api,action} from './studio-components.mjs';
const SAMPLE=[
 {path:'app/service.py',text:'from .policy import can_access\n\ndef get_record(actor, record):\n    if not can_access(actor, record):\n        raise PermissionError("tenant mismatch")\n    return record'},
 {path:'app/policy.py',text:'def can_access(actor, record):\n    return actor["tenant"] == record["tenant"]\n'},
 {path:'README.md',text:'# Tenant reference\nThe service calls the policy before returning records.\n# Local tests\nOnly synthetic tenant identifiers are used.\n'}
];
const fileFilter='.py,.js,.jsx,.mjs,.ts,.tsx,.java,.go,.rs,.cs,.css,.html,.sql,.md,.txt,.json,.yaml,.yml,.pdf';
function encodePDF(buffer){
  const bytes=new Uint8Array(buffer);let s='';
  for(let offset=0;offset<bytes.length;offset+=8192)s+=String.fromCharCode(...bytes.subarray(offset,offset+8192));
  return btoa(s);
}
export function nexusLab(resultView){
  let staged=[],state=null,inspected=null,currentFile=null;
  const collection=input({value:'local-project',maxlength:48});
  const files=el('input',{type:'file',multiple:true,accept:fileFilter,'aria-label':'Select local source files'});
  const folder=el('input',{type:'file',multiple:true,webkitdirectory:true,'aria-label':'Select local source folder'});
  const preview=el('div',{class:'staged-files'},empty('Select files or load the synthetic sample. Nothing is stored until you import.'));
  const importStatus=el('div',{class:'status','aria-live':'polite'}),inventoryOut=el('div',{class:'nexus-inventory'}),inspector=el('div',{class:'result-stack'},empty('Import a collection, then inspect its source files and dependencies.'));
  const collectionPicker=select([['','No collections']],'');
  const filter=input({placeholder:'Filter filenames or symbols',maxlength:100});
  const results=el('div',{class:'result-stack'},empty('Select a collection and search its indexed source passages.'));
  const searchStatus=el('div',{class:'status','aria-live':'polite'}),query=textarea({rows:2,maxlength:500,value:'Which function checks tenant access?'});
  const embed=select([['','Hashed features (offline)']],'');
  const modelA=select([['','No learned model']],'');
  const modelB=select([['','No second model']],'');
  const benchStatus=el('div',{class:'status','aria-live':'polite'}),benchResults=el('div',{class:'result-stack'},empty('Run the benchmark to compare retrieval quality and measured latency.'));
  const cacheBox=el('div',{class:'result-stack'},empty('Reading persisted index inventory…'));
  function drawStage(){
    preview.replaceChildren(...(staged.length?staged.map(f=>el('div',{class:'source-row'},badge(f.pdf?'PDF':f.path.split('.').pop().toUpperCase()),el('span',{class:'source-path'},f.path),el('span',{class:'muted'},f.pdf?'text extraction':f.text.length+' chars'))):[empty('No files staged.')]));
    importButton.disabled=!staged.length;
  }
  async function stage(list){
    try{
      const selected=Array.from(list);
      if(!selected.length)return;
      if(selected.length>10)throw Error('Select at most ten files per batch. For large folders select specific files instead.');
      const pdfs=selected.filter(f=>f.name.toLowerCase().endsWith('.pdf'));
      if(pdfs.length&&(selected.length!==1||pdfs[0].size>500000))throw Error('Select one PDF at a time, up to 500 KB.');
      const next=[];
      for(const f of selected){
        let path=f.webkitRelativePath||f.name;
        if(pdfs.length){next.push({path,pdf:encodePDF(await f.arrayBuffer())});continue;}
        if(f.size>48000)throw Error('A source file is too large. Select files up to 12,000 characters.');
        const content=new TextDecoder('utf-8',{fatal:true}).decode(await f.arrayBuffer());
        if(content.length>12000)throw Error('A source file exceeds 12,000 characters.');
        next.push({path,text:content});
      }
      // Explicit same-origin JSON body budget. No silent truncation.
      if(!pdfs.length&&(next.reduce((n,f)=>n+f.text.length,0)>40000||new TextEncoder().encode(JSON.stringify({collection:collection.value,files:next})).length>64000))throw Error('Batch exceeds 40,000 characters or 64 KB request size.');
      staged=next;drawStage();importStatus.replaceChildren(alert('Files staged locally. Review their paths, then import.','success'));
    }catch(e){staged=[];drawStage();importStatus.replaceChildren(alert(e.message));}
    finally{files.value='';folder.value='';}
  }
  files.addEventListener('change',()=>stage(files.files));folder.addEventListener('change',()=>stage(folder.files));
  const sample=button('Stage sample codebase',()=>{staged=SAMPLE.map(f=>({...f}));collection.value='sample-codebase';drawStage();importStatus.replaceChildren(alert('Three synthetic source files staged.','success'));},'button subtle');
  const clearStage=button('Clear selection',()=>{staged=[];drawStage();},'button subtle');
  const importButton=button('Import staged files →',()=>action(importButton,importStatus,async()=>{
    const response=await api(staged[0]?.pdf?'nexus/pdf':'nexus/import',{collection:collection.value,files:staged});
    staged=[];drawStage();await loadState(response.collection);await loadCollection();importStatus.replaceChildren(alert(response.imported+' source files imported locally.'+(response.unchanged?' '+response.unchanged+' unchanged; retained existing indexes.':''),'success'));
  }).finally(()=>{importButton.disabled=!staged.length;}),'button primary',{disabled:true});
  function drawCache(){
    cacheBox.replaceChildren(el('div',{class:'metrics metrics-three'},metric('Persistent indexes',state.indexes.length),metric('Stored vector data',(state.indexes.reduce((n,x)=>n+x.bytes,0)/1024).toFixed(1)+' KB'),metric('Whole index limit','24 MB')),
      text('Incremental reusable source vectors: '+(state.incremental?.entries||0)+' · up to 12 MB.'),state.indexes.length?table(['Model','Dimensions','Passages','Bytes'],state.indexes.map(x=>[x.model,x.dimensions,x.chunks,x.bytes])):empty('No learned indexes yet. Select a local embedding model and run retrieval.'));
  }
  async function loadState(preferred=''){
    state=await api('nexus/status');const prev=preferred||collectionPicker.value;
    collectionPicker.replaceChildren(...(state.collections.length?state.collections.map(c=>el('option',{value:c},c)):[el('option',{value:''},'No collections')]));
    if(state.collections.includes(prev))collectionPicker.value=prev;
    inventoryOut.replaceChildren(el('div',{class:'metrics metrics-three'},metric('Collections',state.collections.length+' / '+state.limits.collections),metric('Source files',state.files.length+' / '+state.limits.files),metric('Source chunks',state.files.reduce((a,r)=>a+r.chunks,0)+' / '+state.limits.chunks)));
    drawCache();
  }
  function drawInspector(){
    if(!inspected){inspector.replaceChildren(empty('No collection available.'));return;}
    const q=filter.value.trim().toLowerCase();
    const visible=inspected.files.filter(f=>!q||f.path.toLowerCase().includes(q)||f.symbols.some(s=>s.name.toLowerCase().includes(q)));
    if(!visible.some(f=>f.id===currentFile))currentFile=visible[0]?.id;
    const focused=visible.find(f=>f.id===currentFile);
    const choose=f=>{currentFile=f.id;drawInspector();};
    const fileButtons=el('div',{class:'source-list','aria-label':'Collection files'},...visible.map(f=>button(f.path,()=>choose(f),'source-select '+(f.id===currentFile?'active':''),{'aria-pressed':f.id===currentFile?'true':'false'})));
    const details=focused?el('div',{class:'source-inspect'},el('h3',{},focused.path),el('div',{class:'actions'},badge(focused.parser),badge(focused.lines+' lines'),badge(focused.chunks.length+' chunks')),
      focused.symbols.length?table(['Symbol','Kind','Line'],focused.symbols.map(s=>[s.name,s.kind,s.line])):text('No recognized symbols in this file.'),
      el('details',{class:'source-chunks'},el('summary',{},'Inspect original source chunks'),...focused.chunks.map(evidenceCard)),
      button('Remove selected file',()=>action(removeStatusButton,importStatus,async()=>{await api('nexus/delete',{id:focused.id});await loadState();await loadCollection();importStatus.replaceChildren(alert('Source removed; cached indexes invalidated.','success'));}),'button subtle')):empty('No file matches the filter.');
    // Use the clicked remove control for action state without relying on external DOM queries.
    const removeStatusButton=focused?details.lastElementChild:null;
    const edges=inspected.edges.length?el('div',{class:'dependency-edges'},...inspected.edges.map(e=>el('div',{class:'dependency-edge'},button(e.from,()=>{filter.value='';currentFile=inspected.files.find(f=>f.path===e.from)?.id;drawInspector();},'edge-node'),el('span',{'aria-hidden':'true'},'→'),button(e.to,()=>{filter.value='';currentFile=inspected.files.find(f=>f.path===e.to)?.id;drawInspector();},'edge-node'),el('small',{},'line '+e.line)))):empty('No resolved internal dependencies.');
    inspector.replaceChildren(panel('Source explorer','Select a file to inspect symbols and source ranges.',el('div',{class:'nexus-split'},fileButtons,details)),panel('Dependency map','Click a resolved source or target. Python AST and JS/TS import heuristics; not a runtime call graph.',edges,inspected.unresolved.length?el('details',{},el('summary',{},'Unresolved or external imports ('+inspected.unresolved.length+')'),table(['Source','Import','Line'],inspected.unresolved.map(e=>[e.from,e.target,e.line]))):null));
  }
  async function loadCollection(){
    currentFile=null;
    if(!collectionPicker.value){inspected=null;drawInspector();return;}
    inspected=await api('nexus/inspect',{collection:collectionPicker.value});drawInspector();
  }
  collectionPicker.addEventListener('change',()=>loadCollection().catch(e=>inspector.replaceChildren(alert(e.message))));
  filter.addEventListener('input',drawInspector);
  const search=button('Search collection →',()=>action(search,searchStatus,async()=>{
    if(!collectionPicker.value)throw Error('Import and select a collection first.');
    const r=await api('retrieve',{query:query.value,scope:'nexus:'+collectionPicker.value,strategy:'hybrid',embedding:embed.value,limit:3});
    results.replaceChildren(resultView(r));await loadState(collectionPicker.value);searchStatus.replaceChildren(alert('Collection retrieval completed locally.','success'));
  }),'button primary');
  const clearCache=button('Clear persisted vectors',()=>action(clearCache,searchStatus,async()=>{
    await api('nexus/clear-vectors',{});await loadState(collectionPicker.value);searchStatus.replaceChildren(alert('Persisted vectors cleared. Source files were retained.','success'));
  }),'button subtle');
  const bench=button('Run model benchmark →',()=>action(bench,benchStatus,async()=>{
    const models=[modelA.value,modelB.value].filter(Boolean);if(new Set(models).size!==models.length)throw Error('Choose distinct models.');
    const result=await api('nexus/benchmark',{models});
    const reports=result.reports;
    benchResults.replaceChildren(panel('Measured comparison',result.dataset,table(['Method','Top-1','Hit@3','Unknowns rejected','MRR','Build ms','p50 ms','p95 ms'],reports.map(r=>r.error?[r.name,r.error,'—','—','—','—','—','—']:[r.name,r.top1+'/'+r.answerable,r.hit_at_3+'/'+r.answerable,r.abstained+'/'+r.unanswerable,r.mrr,r.build_ms,r.p50_ms,r.p95_ms])),...reports.filter(r=>!r.error).map(r=>el('details',{class:'source-chunks'},el('summary',{},r.name+' · per-query misses'),table(['Question','Expected','Rank','Elapsed ms'],r.rows.filter(q=>!q.pass).map(q=>[q.query,q.expected??'None',q.rank??'—',q.elapsed_ms]))))));
    await loadState(collectionPicker.value);benchStatus.replaceChildren(alert('Benchmark completed.','success'));
  }),'button primary');
  async function models(){
    const data=await api('models');[embed,modelA,modelB].forEach(c=>data.models.forEach(m=>c.append(el('option',{value:m.name},m.name))));
  }
  models().catch(()=>{});
  loadState().then(loadCollection).catch(e=>inventoryOut.replaceChildren(alert(e.message)));
  return el('div',{class:'workspace nexus-workspace'},inventoryOut,
    panel('Ingest sources','Select only trusted, non-confidential text/code or a text PDF. No repository cloning, background scanning or remote upload.',field('Collection name',collection),el('div',{class:'field-grid two'},field('Select files',files,'Up to 10 UTF-8 source files, 40,000 characters per batch.'),field('Select small folder',folder,'Folder selection is browser-dependent. No hidden or generated paths.')),el('div',{class:'actions'},sample,clearStage),preview,importButton,importStatus),
    panel('Collection workspace','Inspect, filter, and search in one collection without mixing unrelated source files.',el('div',{class:'field-grid two'},field('Select collection',collectionPicker),field('Filter source explorer',filter)),inspector),
    panel('Source-grounded retrieval','Search only the selected collection. Learned embeddings are opt-in through the local runtime.',field('Question',query),field('Embedding model',embed),search,searchStatus,results),
    panel('Persistent vector storage','Learned vectors are stored in bounded SQLite indexes. No query or answer history is persisted.',cacheBox,clearCache),
    panel('Model benchmark','Compare built-in lexical and hashed baselines plus up to two installed semantic models, using exactly the same 50 synthetic questions.',el('div',{class:'field-grid two'},field('Semantic model A',modelA),field('Semantic model B',modelB)),bench,benchStatus,benchResults));
}
