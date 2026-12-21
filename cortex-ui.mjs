// Cortex: scoped conversations, read-only impact analysis and local reports.
import {el,text,button,badge,panel,field,select,input,textarea,metric,empty,alert,table,api,action} from './studio-components.mjs';
import {readEvents} from './neural-ui.mjs';
import {architectureMap} from './cortex-graph.mjs';
let running=null;
export function cancelCortex(){if(running){running.abort();running=null;}}
function download(name,body){
  const url=URL.createObjectURL(new Blob([body],{type:'text/plain;charset=utf-8'}));
  const link=el('a',{href:url,download:name});document.body.append(link);link.click();link.remove();
  setTimeout(()=>URL.revokeObjectURL(url),1000);
}
function bytes(n){return n===null?'—':(n/1048576).toFixed(2)+' MiB';}
function changeText(r){
  return ['FORGE CORTEX / CHANGE IMPACT REPORT','Collection: '+r.collection,'Source: '+r.path,'Baseline SHA-256: '+r.base_digest,'Changed: '+r.changed,
    'Added lines: '+r.added_lines+' / removed lines: '+r.removed_lines,'Parser: '+r.parser_before+' → '+r.parser_after,
    'ADDED SYMBOLS',...r.added_symbols.map(x=>x.kind+' '+x.name),'REMOVED SYMBOLS',...r.removed_symbols.map(x=>x.kind+' '+x.name),
    'DEPENDENCIES ADDED',...r.added_dependencies,'DEPENDENCIES REMOVED',...r.removed_dependencies,
    'POTENTIALLY AFFECTED SOURCES',...r.affected.map(x=>'Depth '+x.distance+' | '+x.path+' via '+x.via),
    'CHANGE RANGES ('+r.ranges.length+' of '+r.range_count+')',...r.ranges.map(x=>x.kind+' | old L'+x.before_start+' ('+x.before_count+' lines) → new L'+x.after_start+' ('+x.after_count+' lines)'),
    'LIMITATIONS',r.notice,...(r.ai_summary?['LOCAL MODEL SUMMARY ('+r.ai_summary.mode+')',r.ai_summary.answer,r.ai_summary.generation||'']:[]),'No proposed changes were applied.'].join('\n');
}
export function cortexLab(resultView){
  let baseline=null,graph=null,turns=[],selectedScopes=[],lastReport=null,loadId=0,sourceId=0;
  const collection=select([['','Import or stage sources in Nexus']],'');
  const path=select([['','Select a source']],'');
  const baselineText=el('pre',{class:'answer cortex-baseline'},'Select an indexed text file.');
  const proposed=textarea({rows:8,maxlength:12000,placeholder:'Paste a full proposed replacement for the selected source.'});
  const graphStatus=el('div',{class:'status','aria-live':'polite'}),impactStatus=el('div',{class:'status','aria-live':'polite'}),graphOut=el('div',{class:'result-stack'},empty('Import a collection in Nexus first.')),impactOut=el('div',{class:'result-stack'},empty('Compare a proposed change without modifying your source.'));
  const impactModel=select([['','Static analysis only']],'');
  const question=textarea({rows:3,maxlength:500,value:'What are the responsibilities and design constraints across these sources?'});
  const chat=select([['','Extractive response (no model)']],'');
  const embed=select([['','Hashed features (offline)']],'');
  const scopeBox=el('div',{class:'cortex-scopes'}),history=el('div',{class:'conversation'}),conversationOut=el('div',{class:'result-stack'},empty('Choose one to three collections and ask a question.')),
        conversationStatus=el('div',{class:'status','aria-live':'polite'}),runtime=el('div',{class:'result-stack'},empty('Refresh runtime metrics.')),runtimeStatus=el('div',{class:'status','aria-live':'polite'});
  const scopeControls=[];
  function resetConversation(){
    cancelCortex();turns=[];drawHistory();conversationOut.replaceChildren(empty('Conversation reset for the selected collections.'));conversationStatus.replaceChildren();
  }
  function drawHistory(){
    history.replaceChildren(...(turns.length?turns.map((t,i)=>el('details',{class:'conversation-turn'},el('summary',{},el('span',{class:'rank'},String(i+1)),t.question),el('pre',{},t.answer))):[empty('No recent conversation turns. Nothing is saved to disk.')]));
    exportChat.disabled=!turns.length;
  }
  function invalidateReport(){
    lastReport=null;exportReport.disabled=true;impactOut.replaceChildren(empty('Compare the proposed text to see review candidates.'));
  }
  const exportReport=button('Export impact report',()=>{if(lastReport)download('forge-cortex-impact.txt',changeText(lastReport));},'button subtle',{disabled:true});
  const exportChat=button('Export conversation',()=>{if(turns.length)download('forge-cortex-conversation.txt',['FORGE CORTEX / CONVERSATION','Collections: '+selectedScopes.join(', '),...turns.flatMap(t=>['\nQUESTION',t.question,'ANSWER',t.answer]),'Citation IDs are validated; factual accuracy is not guaranteed.'].join('\n'));},'button subtle',{disabled:true});
  async function loadBaseline(){
    const id=++sourceId;baseline=null;proposed.value='';invalidateReport();
    if(!collection.value||!path.value){baselineText.textContent='Select an indexed text file.';return;}
    const data=await api('cortex/source',{collection:collection.value,path:path.value});
    if(id!==sourceId)return;
    baseline=data;baselineText.textContent=data.text;proposed.value=data.text;
  }
  async function loadGraph(){
    const id=++loadId;++sourceId;baseline=null;invalidateReport();path.replaceChildren(el('option',{value:''},'Select a source'));baselineText.textContent='Select an indexed text file.';proposed.value='';
    if(!collection.value){graphOut.replaceChildren(empty('Import a source collection in Nexus first.'));return;}
    const data=await api('cortex/graph',{collection:collection.value});
    if(id!==loadId)return;
    graph=data;
    const paths=graph.nodes.filter(n=>!n.path.toLowerCase().endsWith('.pdf'));
    path.replaceChildren(el('option',{value:''},'Select a text source'),...paths.map(n=>el('option',{value:n.path},n.path)));
    graphOut.replaceChildren(el('div',{class:'metrics metrics-three'},metric('Files',graph.nodes.length),metric('Resolved imports',graph.edges.length),metric('Unresolved',graph.unresolved.length)),
      architectureMap(graph,p=>{if(paths.some(x=>x.path===p)){path.value=p;loadBaseline().catch(e=>impactStatus.replaceChildren(alert(e.message)));proposed.focus();}else impactStatus.replaceChildren(alert('PDFs cannot be compared as source code.'));}),
      graph.unresolved.length?el('details',{class:'source-chunks'},el('summary',{},'Unresolved/external dependencies ('+graph.unresolved.length+')'),table(['File','Import','Line'],graph.unresolved.map(x=>[x.from,x.target,x.line]))):text('All recognized imports resolved within this collection.'));
  }
  collection.addEventListener('change',()=>loadGraph().catch(e=>graphStatus.replaceChildren(alert(e.message))));
  path.addEventListener('change',()=>loadBaseline().catch(e=>impactStatus.replaceChildren(alert(e.message))));
  proposed.addEventListener('input',invalidateReport);
  impactModel.addEventListener('change',invalidateReport);
  const compare=button('Analyze proposed change →',()=>action(compare,impactStatus,async()=>{
    if(!baseline||!path.value)throw Error('Load an indexed source before comparing.');
    const stamp=sourceId,before=baseline.digest,current=proposed.value,chosen=collection.value,model=impactModel.value;
    if(new TextEncoder().encode(JSON.stringify({collection:chosen,path:path.value,base_digest:before,proposed:current,chat:model})).length>64000)throw Error('Proposed text exceeds the request limit.');
    const r=await api('cortex/impact',{collection:chosen,path:path.value,base_digest:before,proposed:current,chat:model});
    if(stamp!==sourceId||proposed.value!==current||impactModel.value!==model)return;
    lastReport=r;exportReport.disabled=false;
    impactOut.replaceChildren(el('div',{class:'metrics metrics-three'},metric('Added lines',r.added_lines),metric('Removed lines',r.removed_lines),metric('Review candidates',r.affected.length)),
      panel('Potential impact',r.notice,r.affected.length?table(['Candidate','Distance','Through'],r.affected.map(x=>[x.path,x.distance,x.via])):text('No dependent source candidates identified.')),
      panel('Change summary',r.changed?'Proposed text differs; indexed source has not changed.':'No changes detected.',table(['Added symbols','Removed symbols'],[[r.added_symbols.map(s=>s.name).join(', ')||'—',r.removed_symbols.map(s=>s.name).join(', ')||'—']]),table(['New imports','Removed imports'],[[r.added_dependencies.join(', ')||'—',r.removed_dependencies.join(', ')||'—']]),
        el('details',{class:'source-chunks'},el('summary',{},'Line change ranges ('+r.ranges.length+' / '+r.range_count+')'),table(['Change','Original start/count','Proposed start/count'],r.ranges.map(x=>[x.kind,x.before_start+' / '+x.before_count,x.after_start+' / '+x.after_count])))),
      ...(r.ai_summary?[panel('Local AI review',r.ai_summary.generation||'Extractive fallback',el('pre',{class:'answer'},r.ai_summary.answer))]:[]));
    impactStatus.replaceChildren(alert('Impact analysis complete. No source changed.','success'));
  }),'button primary');
  const clearChat=button('Clear Cortex conversation',resetConversation,'button subtle');
  const stop=button('Stop Cortex response',()=>{cancelCortex();conversationOut.replaceChildren(empty('Response stopped. Unfinished draft discarded.'));conversationStatus.replaceChildren(alert('Response stopped.','info'));},'button subtle',{disabled:true});
  const follow=el('input',{type:'checkbox',class:'check-control',checked:true,'aria-label':'Use previous question as context'});
  const ask=button('Ask selected collections →',async()=>{
    if(running)return;
    if(!selectedScopes.length){conversationStatus.replaceChildren(alert('Select at least one source collection.'));return;}
    const ctrl=new AbortController();running=ctrl;ask.disabled=true;stop.disabled=false;exportChat.disabled=true;
    const snapshot=selectedScopes.slice(),q=question.value,model=chat.value,emb=embed.value;
    conversationStatus.replaceChildren(alert('Retrieving selected collections…','info'));
    try{
      await readEvents({scope:snapshot,query:q,strategy:'hybrid',limit:5,embedding:emb,chat:model,history:turns.slice(-4),followup:follow.checked},e=>{
        if(ctrl.signal.aborted||running!==ctrl)return;
        if(e.type==='retrieval')conversationOut.replaceChildren(panel('Selected evidence',e.result.selected.length+' ranked passages across selected sources.',...e.result.selected.map(x=>el('p',{class:'muted'},x.title+' · '+x.id))),el('pre',{class:'answer draft-text','aria-label':'Provisional response'}));
        if(e.type==='delta')conversationOut.lastElementChild?.append(document.createTextNode(e.text));
        if(e.type==='final'){
          const r=e.result;conversationOut.replaceChildren(resultView(r),el('div',{class:'metrics metrics-three'},metric('Index construction',r.index_storage),metric('Reused in index',r.reused_passages??'—'),metric('Embedded in index',r.embedded_passages??'—')));
          turns=[...turns,{question:r.query,answer:r.answer.slice(0,2000)}].slice(-4);drawHistory();conversationStatus.replaceChildren(alert('Scoped response completed locally.','success'));
        }
      },ctrl.signal);
    }catch(e){if(!ctrl.signal.aborted)conversationStatus.replaceChildren(alert(e.message));else if(running===ctrl)conversationStatus.replaceChildren(alert('Response stopped.','info'));}
    finally{if(running===ctrl)running=null;ask.disabled=false;stop.disabled=true;exportChat.disabled=!turns.length;}
  },'button primary');
  function drawScopes(names){
    scopeControls.length=0;selectedScopes=names.slice(0,1);
    scopeBox.replaceChildren(...names.map(name=>{
      const checkbox=el('input',{type:'checkbox',class:'check-control','aria-label':'Include '+name,checked:selectedScopes.includes(name)});
      scopeControls.push([name,checkbox]);
      checkbox.addEventListener('change',()=>{
        if(checkbox.checked&&selectedScopes.length>=3){checkbox.checked=false;conversationStatus.replaceChildren(alert('Select at most three collections.'));return;}
        selectedScopes=scopeControls.filter(([,x])=>x.checked).map(([n])=>n);resetConversation();
      });
      return el('label',{class:'cortex-scope'},checkbox,el('span',{},name));
    }));
    if(!names.length)scopeBox.replaceChildren(empty('No source collections. Import them in Nexus.'));
  }
  async function loadRuntime(){
    const r=await api('cortex/runtime');
    runtime.replaceChildren(el('div',{class:'actions'},badge(r.connected?'Local runtime connected':r.enabled?'Local runtime unavailable':'Ollama disabled',r.connected?'green':'')),
      el('div',{class:'metrics metrics-three'},metric('Whole indexes',r.indexes),metric('Reusable vectors',r.incremental.entries),metric('Vector data',bytes(r.index_bytes+r.incremental.bytes))),
      r.models.length?table(['Loaded model','Memory size','VRAM size','Context'],r.models.map(m=>[m.name,bytes(m.size),bytes(m.size_vram),m.context_length??'—'])):text('No loaded local models reported.')),
      runtimeStatus.replaceChildren(alert('Local metrics refreshed.','success'));
  }
  const refresh=button('Refresh local metrics',()=>action(refresh,runtimeStatus,loadRuntime),'button subtle');
  const load=button('Refresh source collections',()=>action(load,graphStatus,async()=>{
    const r=await api('nexus/status');const previous=collection.value;
    collection.replaceChildren(el('option',{value:''},'Choose a collection'),...r.collections.map(n=>el('option',{value:n},n)));
    collection.value=r.collections.includes(previous)?previous:r.collections[0]||'';drawScopes(r.collections);resetConversation();await loadGraph();
  }),'button subtle');
  async function initial(){
    const r=await api('nexus/status');
    collection.replaceChildren(el('option',{value:''},'Choose a collection'),...r.collections.map(n=>el('option',{value:n},n)));
    collection.value=r.collections[0]||'';drawScopes(r.collections);drawHistory();await loadGraph();
    const models=await api('models');
    [chat,embed,impactModel].forEach(s=>models.models.forEach(m=>s.append(el('option',{value:m.name},m.name))));
    await loadRuntime();
  }
  initial().catch(e=>graphStatus.replaceChildren(alert(e.message)));
  return el('div',{class:'workspace cortex-workspace'},
    panel('Architecture explorer','Inspect real static imports. Select a node to explore its dependencies and consumers.',field('Architecture collection',collection),load,graphStatus,graphOut),
    panel('Change impact analysis','Compare full proposed text to the stored baseline. Nothing is applied or executed.',field('Source file',path),el('div',{class:'cortex-compare'},el('div',{class:'cortex-original'},el('span',{class:'label'},'Indexed baseline'),baselineText),field('Proposed source',proposed)),field('Optional impact model',impactModel),el('div',{class:'actions'},compare,exportReport),impactStatus,impactOut),
    panel('Cross-collection conversation','Select up to three collections. Current source citations are validated; no chat history is stored on disk.',el('div',{class:'field'},el('span',{class:'label'},'Source collections'),scopeBox),el('div',{class:'field-grid two'},field('Conversation model',chat),field('Conversation embeddings',embed)),field('Cortex question',question),el('label',{class:'check-row'},follow,'Use previous question as context'),el('div',{class:'actions'},ask,stop,clearChat,exportChat),conversationStatus,conversationOut,history),
    panel('Local model & storage monitor','Live loaded-model memory and local vector-cache metrics; no telemetry or cloud calls.',refresh,runtimeStatus,runtime));
}
