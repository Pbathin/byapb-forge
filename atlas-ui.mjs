// Atlas: local project metadata, architecture, source comparison and scoped retrieval.
import {el,text,button,badge,panel,field,select,input,textarea,metric,empty,alert,table,api,action} from './studio-components.mjs';
import {architectureMap} from './cortex-graph.mjs';

function exportText(filename,lines){
  const url=URL.createObjectURL(new Blob([lines.join('\n')],{type:'text/plain;charset=utf-8'}));
  const anchor=el('a',{href:url,download:filename});document.body.append(anchor);anchor.click();anchor.remove();
  setTimeout(()=>URL.revokeObjectURL(url),1000);
}
function compareLines(r){
  const symbols=s=>s.map(x=>x.kind+' '+x.name).join(', ')||'None';
  return ['FORGE ATLAS / COLLECTION COMPARISON','Project: '+r.project.name+' | Revision '+r.project.revision,
    'Baseline: '+r.baseline,'Candidate: '+r.candidate,
    ...Object.entries(r.counts).map(([k,v])=>k+': '+v),
    '\nCHANGED FILES',...r.files.flatMap(f=>[f.kind.toUpperCase()+' | '+f.path,'  Lines +'+f.added_lines+' / -'+f.removed_lines,
      '  Added symbols: '+symbols(f.added_symbols),'  Removed symbols: '+symbols(f.removed_symbols),
      '  Baseline SHA-256: '+(f.before_digest||'—'),'  Candidate SHA-256: '+(f.after_digest||'—')]),
    '\nNEW RESOLVED IMPORTS',...r.added_edges.map(e=>e.from+' → '+e.to),
    '\nREMOVED RESOLVED IMPORTS',...r.removed_edges.map(e=>e.from+' → '+e.to),
    'Unresolved imports: '+r.unresolved_before+' → '+r.unresolved_after,'\nLIMITATIONS',r.notice,'No source changed.'];
}
export function atlasLab(resultView){
  let data={projects:[],collections:[],limits:{projects:12,collections_per_project:3}},active=null,epoch=0,graphEpoch=0,sourceEpoch=0;
  let comparison=null,retrieval=null;
  const projects=el('div',{class:'atlas-project-list'}),summary=el('div',{class:'metrics metrics-three'});
  const name=input({maxlength:64,placeholder:'e.g. Personal engineering workspace'}),description=input({maxlength:240,placeholder:'What this project is for'});
  const collectionLinks=el('div',{class:'cortex-scopes'}),status=el('div',{class:'status','aria-live':'polite'});
  const editorTitle=el('h3',{},'New project'),editorMeta=el('p',{class:'muted'});
  const graphCollection=select([['','No saved project']],'');
  const baseline=select([['','Select baseline']],'');const candidate=select([['','Select candidate']],'');
  const graphOut=el('div',{class:'result-stack'},empty('Save a project and link at least one collection.')),sourceOut=el('div',{class:'result-stack'});
  const graphStatus=el('div',{class:'status','aria-live':'polite'}),compareStatus=el('div',{class:'status','aria-live':'polite'}),searchStatus=el('div',{class:'status','aria-live':'polite'});
  const compareOut=el('div',{class:'result-stack'},empty('Link two collections and compare them.')),searchOut=el('div',{class:'result-stack'},empty('Search the saved project collections.'));
  const query=textarea({rows:3,maxlength:500,value:'tenant validation and access policy'}),embed=select([['','Hashed features (offline)']],'');
  const removeConfirm=el('input',{type:'checkbox',class:'check-control','aria-label':'Confirm removal of project metadata only'});
  const removeConfirmRow=el('label',{class:'check-row',hidden:true},removeConfirm,'Confirm removal of project metadata only; indexed files are retained.');
  const selectedLinks=()=>[...collectionLinks.querySelectorAll('input:checked')].map(c=>c.value);
  const identity=()=>{if(!active||active.archived)throw Error('Select an active saved project.');return {id:active.id,revision:active.revision};};
  function clearAnalysis(){
    comparison=null;retrieval=null;exportComparison.disabled=true;exportSearch.disabled=true;
    graphOut.replaceChildren(empty('Choose a project collection to inspect.'));sourceOut.replaceChildren();compareOut.replaceChildren(empty('Compare two project collections.'));searchOut.replaceChildren(empty('Ask a question about this saved project.'));
    for(const s of [graphStatus,compareStatus,searchStatus])s.replaceChildren();
  }
  function updateLinks(linked){
    collectionLinks.replaceChildren(...data.collections.map(c=>{
      const check=el('input',{type:'checkbox',class:'check-control',value:c.name,checked:linked.includes(c.name),'aria-label':'Link '+c.name});
      check.disabled=!!active?.archived;
      check.addEventListener('change',()=>{if(selectedLinks().length>3){check.checked=false;status.replaceChildren(alert('Link at most three collections.'));}});
      return el('label',{class:'cortex-scope'},check,el('span',{},c.name,el('small',{},' · '+c.files+' files')));
    }));
    if(!data.collections.length)collectionLinks.replaceChildren(empty('No collections yet. Import trusted files or the synthetic example in Nexus.'));
  }
  function drawProjects(){
    const list=data.projects;
    summary.replaceChildren(metric('Saved projects',list.length+' / '+data.limits.projects),metric('Active projects',list.filter(p=>!p.archived).length),metric('Source collections',data.collections.length));
    projects.replaceChildren(...(list.length?list.map(p=>{
      const b=button('',()=>chooseProject(p),'atlas-project '+(active?.id===p.id?'active':''),{'aria-pressed':String(active?.id===p.id),'aria-label':'Open project '+p.name});
      b.append(el('div',{class:'atlas-project-head'},el('strong',{},p.name),badge(p.archived?'Archived':'Active',p.archived?'':'green')),text(p.description||'No description.'),el('small',{},p.collections.length+' collections · '+p.files+' files · revision '+p.revision));
      return b;
    }):[empty('Create your first project. No sources will be copied.')]));
  }
  function replaceOptions(control,values,placeholder,selected){
    control.replaceChildren(el('option',{value:''},placeholder),...values.map(n=>el('option',{value:n},n)));control.value=selected||'';
  }
  function chooseProject(p){
    active=p;epoch++;graphEpoch++;sourceEpoch++;clearAnalysis();
    name.value=p?.name||'';description.value=p?.description||'';
    editorTitle.textContent=p?'Edit workspace':'New project';
    editorMeta.textContent=p?p.archived?'Archived metadata. Restore before editing or analyzing.':'Analysis uses the saved project revision. Save membership changes first.':'Link up to three existing collections. Sources remain in Nexus.';
    name.disabled=!!p?.archived;description.disabled=!!p?.archived;
    updateLinks(p?.collections||[]);
    save.disabled=!!p?.archived;archive.disabled=!p;archive.textContent=p?.archived?'Restore project':'Archive project';
    removeConfirm.checked=false;removeConfirmRow.hidden=!p?.archived;remove.hidden=!p?.archived;remove.disabled=true;
    const linked=p&&!p.archived?p.collections:[];
    replaceOptions(graphCollection,linked,'Select collection',linked[0]);replaceOptions(baseline,linked,'Select baseline',linked[0]);replaceOptions(candidate,linked,'Select candidate',linked[1]);
    graphButton.disabled=!linked.length;compareButton.disabled=linked.length<2;ask.disabled=!linked.length;
    projectReport.disabled=!p;drawProjects();
  }
  async function refresh(preferred=active?.id){
    data=await api('atlas');chooseProject(data.projects.find(p=>p.id===preferred)||null);
  }
  const refreshButton=button('Refresh workspaces',()=>action(refreshButton,status,async()=>{await refresh();status.replaceChildren(alert('Workspace inventory refreshed.','success'));}),'button subtle');
  const create=button('New project',()=>{chooseProject(null);status.replaceChildren();name.focus();},'button primary');
  const save=button('Save project →',()=>action(save,status,async()=>{
    const payload={name:name.value,description:description.value,collections:selectedLinks(),archived:false};
    if(active)Object.assign(payload,{id:active.id,revision:active.revision});
    const p=await api('atlas/save',payload);await refresh(p.id);status.replaceChildren(alert('Project saved locally.','success'));
  }),'button primary');
  const archive=button('Archive project',()=>action(archive,status,async()=>{
    if(!active)throw Error('Select a saved project.');
    const p=await api('atlas/save',{id:active.id,revision:active.revision,name:active.name,description:active.description,collections:active.collections,archived:!active.archived});
    await refresh(p.id);status.replaceChildren(alert(p.archived?'Project archived. Sources retained.':'Project restored.','success'));
  }),'button subtle',{disabled:true});
  const remove=button('Remove archived metadata',()=>action(remove,status,async()=>{
    if(!active?.archived||!removeConfirm.checked)throw Error('Confirm archived metadata removal.');
    await api('atlas/remove',{id:active.id,revision:active.revision});await refresh(null);status.replaceChildren(alert('Project metadata removed. All source files retained.','success'));
  }),'button subtle',{disabled:true,hidden:true});
  removeConfirm.addEventListener('change',()=>{remove.disabled=!removeConfirm.checked||!active?.archived;});
  const projectReport=button('Export project inventory',()=>{if(active)exportText('forge-atlas-project.txt',['FORGE ATLAS / PROJECT INVENTORY','Name: '+active.name,'Description: '+active.description,'Revision: '+active.revision,'Status: '+(active.archived?'Archived':'Active'),'Linked collections:',...active.collections,'Source files: '+(active.files??0),'No source text included.']);},'button subtle',{disabled:true});
  function graphReset(){++graphEpoch;++sourceEpoch;graphOut.replaceChildren(empty('Load the selected graph.'));sourceOut.replaceChildren();}
  graphCollection.addEventListener('change',graphReset);
  const graphButton=button('Explore project architecture →',()=>action(graphButton,graphStatus,async()=>{
    const p=identity(),stamp=epoch,requestId=++graphEpoch,collection=graphCollection.value;
    if(!collection)throw Error('Select a linked collection.');
    const g=await api('atlas/graph',{...p,collection});
    if(stamp!==epoch||requestId!==graphEpoch)return;
    sourceOut.replaceChildren();
    graphOut.replaceChildren(el('div',{class:'metrics metrics-three'},metric('Source nodes',g.nodes.length),metric('Resolved imports',g.edges.length),metric('Unresolved',g.unresolved.length)),architectureMap(g,async path=>{
      const id=++sourceEpoch;
      try{
        const s=await api('atlas/source',{...p,collection,path});
        if(stamp!==epoch||requestId!==graphEpoch||id!==sourceEpoch)return;
        sourceOut.replaceChildren(panel('Indexed source',s.path,el('pre',{class:'answer cortex-baseline'},s.text)));
      }catch(e){if(stamp===epoch&&id===sourceEpoch)sourceOut.replaceChildren(alert(e.message));}
    },{selectLabel:'Inspect indexed source'}),g.unresolved.length?el('details',{class:'source-chunks'},el('summary',{},'Unresolved imports ('+g.unresolved.length+')'),table(['File','Target','Line'],g.unresolved.map(e=>[e.from,e.target,e.line]))):text('All recognized imports resolve within this collection.'));
    graphStatus.replaceChildren(alert('Project architecture loaded.','success'));
  }),'button primary',{disabled:true});
  const exportComparison=button('Export comparison report',()=>{if(comparison)exportText('forge-atlas-comparison.txt',compareLines(comparison));},'button subtle',{disabled:true});
  function clearComparison(){comparison=null;exportComparison.disabled=true;compareOut.replaceChildren(empty('Run comparison on the selected pair.'));}
  baseline.addEventListener('change',clearComparison);candidate.addEventListener('change',clearComparison);
  const compareButton=button('Compare project collections →',()=>action(compareButton,compareStatus,async()=>{
    const p=identity(),stamp=epoch,a=baseline.value,b=candidate.value;
    if(!a||!b||a===b)throw Error('Choose two distinct linked collections.');
    const r=await api('atlas/compare',{...p,baseline:a,candidate:b});
    if(stamp!==epoch||a!==baseline.value||b!==candidate.value)return;
    comparison=r;exportComparison.disabled=false;
    const edgeTable=(title,edges)=>el('details',{class:'source-chunks'},el('summary',{},title+' ('+edges.length+')'),edges.length?table(['From','To'],edges.map(e=>[e.from,e.to])):text('None'));
    compareOut.replaceChildren(el('div',{class:'atlas-compare-metrics'},...Object.entries(r.counts).map(([k,v])=>metric(k[0].toUpperCase()+k.slice(1),v))),
      panel('Source comparison',r.notice,r.files.length?table(['Path','State','Lines +','Lines −','Symbols +/−'],r.files.map(f=>[f.path,badge(f.kind,f.kind==='added'?'green':f.kind==='removed'?'red':''),f.added_lines,f.removed_lines,f.added_symbols.length+' / '+f.removed_symbols.length])):text('Identical indexed file content.'),
      ...r.files.map(f=>el('details',{class:'source-chunks'},el('summary',{},f.path+' · '+f.kind),text('Added: '+(f.added_symbols.map(s=>s.kind+' '+s.name).join(', ')||'None')),text('Removed: '+(f.removed_symbols.map(s=>s.kind+' '+s.name).join(', ')||'None')),text('Baseline digest: '+(f.before_digest||'—')),text('Candidate digest: '+(f.after_digest||'—')))),
      edgeTable('Added resolved imports',r.added_edges),edgeTable('Removed resolved imports',r.removed_edges),text('Unresolved imports '+r.unresolved_before+' → '+r.unresolved_after)));
    compareStatus.replaceChildren(alert('Collection comparison completed. No source changed.','success'));
  }),'button primary',{disabled:true});
  const exportSearch=button('Export evidence report',()=>{if(retrieval)exportText('forge-atlas-evidence.txt',['FORGE ATLAS / EVIDENCE REPORT','Project: '+retrieval.project.name+' | revision '+retrieval.project.revision,'Collections: '+retrieval.collections.join(', '),'Question: '+retrieval.query,'Response mode: '+retrieval.mode,'Answer:',retrieval.answer,'\nSOURCE CITATIONS',...retrieval.selected.map(x=>x.id+' | '+x.title),'Review source evidence before drawing conclusions.']);},'button subtle',{disabled:true});
  const ask=button('Search project evidence →',()=>action(ask,searchStatus,async()=>{
    const p=identity(),stamp=epoch,q=query.value,e=embed.value;
    const r=await api('atlas/retrieve',{...p,query:q,embedding:e});
    if(stamp!==epoch||query.value!==q||embed.value!==e)return;
    retrieval=r;exportSearch.disabled=false;searchOut.replaceChildren(text('Searched '+r.collections.join(', ')+' · revision '+r.project.revision),resultView(r));
    searchStatus.replaceChildren(alert('Project retrieval completed locally.','success'));
  }),'button primary',{disabled:true});
  for(const control of [query,embed])control.addEventListener('input',()=>{retrieval=null;exportSearch.disabled=true;searchOut.replaceChildren(empty('Search with the current question and model.'));});
  refresh(null).catch(e=>status.replaceChildren(alert(e.message)));
  api('models').then(r=>r.models.forEach(m=>embed.append(el('option',{value:m.name},m.name)))).catch(()=>{});
  return el('div',{class:'workspace atlas-workspace'},
    panel('Project launchpad','Choose a saved project or create one from already indexed Nexus collections.',summary,
      el('div',{class:'actions'},create,refreshButton,el('a',{class:'button',href:'#nexus'},'Import sources in Nexus')),
      projects),
    panel('Workspace settings','Manage local metadata and collection links without moving or copying any source.',editorTitle,editorMeta,field('Atlas project name',name),field('Project description',description),el('div',{class:'field'},el('span',{class:'label'},'Linked source collections'),collectionLinks),el('div',{class:'actions'},save,archive,projectReport),removeConfirmRow,remove,status),
    panel('Project architecture','Filter node paths, trace imports and consumers, or use arrow keys to select a node.',field('Project graph collection',graphCollection),graphButton,graphStatus,graphOut,sourceOut),
    panel('Compare indexed collections','Compare two explicit indexed snapshots by relative file path, symbols and recognized import edges.',el('div',{class:'field-grid two'},field('Baseline collection',baseline),field('Candidate collection',candidate)),el('div',{class:'actions'},compareButton,exportComparison),compareStatus,compareOut),
    panel('Project intelligence','Retrieval is restricted server-side to this saved active project. Select learned local embeddings optionally.',field('Project question',query),field('Project embeddings',embed),el('div',{class:'actions'},ask,exportSearch),searchStatus,searchOut));
}
