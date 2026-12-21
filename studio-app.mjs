import {el,text,button,badge,panel,field,select,input,textarea,metric,empty,alert,evidenceCard,table,api,action} from './studio-components.mjs';
import {neuralLab,cancelNeural} from './neural-ui.mjs';
import {nexusLab} from './nexus-ui.mjs';
import {cortexLab,cancelCortex} from './cortex-ui.mjs';
import {atlasLab} from './atlas-ui.mjs';
import {workflowGraph} from './workflow-graph.mjs';
import {authorize,redact} from './forge-security.mjs';

const nav=[
 ['retrieval','Retrieval','⟐','RAG Playground','Inspect the evidence behind every answer.'],
 ['neural','Neural','✳','Neural Lab','Stream local model responses and execute controlled AI workflows.'],
 ['documents','Documents','▤','Document Library','Build your own bounded, local knowledge base.'],
 ['nexus','Nexus','⌬','Nexus Workspace','Explore source intelligence, persistent vector indexes and measured model performance.'],
 ['cortex','Cortex','◈','Cortex Workspace','Compare proposed code changes, explore architecture and converse across source collections.'],
 ['atlas','Atlas','▦','Atlas Workspace','Organize local projects, compare source collections and inspect architecture.'],
 ['evaluation','Evaluation','▥','Evaluation Lab','Measure retrieval quality against transparent ground truth.'],
 ['agents','Workflows','⌘','Agent Lab','Trace bounded tool workflows, one step at a time.'],
 ['security','Security','◇','Security Lab','Explore access boundaries and untrusted input.']
];
let inventory=null;
const app=document.querySelector('#app');
const main=el('main',{id:'main',tabindex:'-1'});
const navEl=el('nav',{'aria-label':'Studio modules',class:'nav'});
const connection=el('span',{class:'connection'},'Connecting…');
const header=el('header',{class:'topbar'},el('a',{href:'#retrieval',class:'brand'},el('span',{class:'brand-mark','aria-hidden':'true'},'F'),el('span',{},'forge',el('span',{class:'brand-dot'},'.')),el('small',{},'INTELLIGENCE STUDIO')),el('div',{class:'header-right'},connection,el('span',{class:'version'},'v1.0.0-rc.1')));
const rail=el('aside',{class:'rail'},el('div',{class:'rail-top'},el('span',{class:'eyebrow'},'WORKSPACE'),navEl),el('div',{class:'rail-bottom'},el('span',{class:'local-orbit','aria-hidden':'true'},'◉'),el('strong',{},'Local environment'),text('No required cloud services. Use trusted offline models.'),el('a',{href:'https://github.com/Pbathin/byapb-forge',target:'_blank',rel:'noopener noreferrer',class:'repo-link'},'Source repository ↗')));
app.append(header,el('div',{class:'shell'},rail,main));
const scopeSelect=()=>select([['all','Sample + local'],['sample','Sample corpus'],['local','Local documents only']],'all');
function hero(item){
  const idx=nav.indexOf(item);
  return el('div',{class:'hero'},el('div',{},el('div',{class:'crumb'},'FORGE STUDIO',el('span',{},'/'),item[1].toUpperCase()),el('h1',{},item[3]),text(item[4],'subtitle')),el('div',{class:'hero-art','aria-hidden':'true'},el('div',{class:'orbit orbit-a'}),el('div',{class:'orbit orbit-b'}),el('span',{},item[2]),el('small',{},'LOCAL / '+String(idx+1).padStart(2,'0'))));
}
function pipeline(result){
  const counts=result?[result.corpus_size,result.lexical.length,result.vector.length,result.fused.length,result.selected.length]:['—','—','—','—','—'];
  const steps=['Chunk corpus','BM25','Vector','Rank fusion','Evidence'];
  return el('div',{class:'pipeline','aria-label':'Retrieval pipeline'},steps.map((s,i)=>el('div',{class:'pipe '+(result?'done':'')},el('div',{class:'pipe-node'},String(i+1).padStart(2,'0')),el('strong',{},s),el('span',{},counts[i]),i<steps.length-1?el('span',{class:'pipe-arrow','aria-hidden':'true'},'→'):null)));
}
function resultView(result){
  return el('div',{class:'result-stack'},el('div',{class:'metrics metrics-three'},metric('Response mode',result.mode==='abstain'?'Abstain':result.mode==='generated'?'Local LLM':'Extractive'),metric('Elapsed',result.elapsed_ms+' ms'),metric('Sources',result.selected.length)),
     panel('Grounded answer',result.mode==='generated'?'Local model output; citation membership is validated, not factual correctness.':'Exact source excerpts; no language model is required.',el('pre',{class:'answer'},result.answer)),
     panel('Source evidence','Select a source to inspect its original line range.',result.selected.length?result.selected.map(evidenceCard):empty('No source passed the configured retrieval gates.')));
}
function rankView(result){
  return panel('Ranking inspection','Candidate scores are strategy-specific, not calibrated confidence.',el('div',{class:'rank-grid'},[['BM25',result.lexical],['Vector',result.vector],['RRF',result.fused]].map(([name,rows])=>el('div',{class:'rank-col'},el('h3',{},name),rows.length?rows.map((r,i)=>el('div',{class:'rank-row'},el('span',{class:'rank'},String(i+1)),el('div',{},r.title,el('small',{},r.score.toFixed(4))))):text('No matches')))));
}
function retrieval(){
  const q=textarea({rows:3,maxlength:500,placeholder:'How should I retry transient errors?',value:'How should I retry transient errors?'});
  const scope=scopeSelect(), strategy=select([['hybrid','Hybrid · BM25 + vector'],['lexical','Lexical · BM25'],['vector','Vector · similarity']],'hybrid');
  const limit=select([1,2,3,4,5].map(v=>[String(v),String(v)]),'3');
  const embed=input({placeholder:'e.g. bge-m3',maxlength:120,disabled:!inventory?.ollama}),chat=input({placeholder:'e.g. qwen2.5-coder:3b',maxlength:120,disabled:!inventory?.ollama});
  const status=el('div',{class:'status','aria-live':'polite'}), results=el('div',{class:'result-stack'},empty('Run a question to inspect retrieval and grounded evidence.'));
  const visual=el('div',{},pipeline(null));
  const run=button('Run retrieval →',()=>action(run,status,async()=>{
    const response=await api('retrieve',{query:q.value,scope:scope.value,strategy:strategy.value,limit:Number(limit.value),embedding:embed.value.trim(),chat:chat.value.trim()});
    visual.replaceChildren(pipeline(response));results.replaceChildren(resultView(response),rankView(response));status.replaceChildren(alert('Retrieval completed locally.','success'));
  }),'button primary');
  return el('div',{class:'workspace'},panel('Ask the corpus','Choose a retrieval strategy and inspect the actual candidate rankings.',
    field('Question',q),el('div',{class:'examples'},['How should I retry transient errors?','How do tenant boundaries work?','What is the weather on Mars?'].map(example=>button(example,()=>{q.value=example;q.focus();},'chip'))),
    el('div',{class:'field-grid'},field('Corpus',scope),field('Strategy',strategy),field('Top results',limit)),
    el('details',{class:'settings'},el('summary',{},'Optional local models ',badge(inventory?.ollama?'Enabled':'Disabled')),text('Hashed features are the default, not learned embeddings. Start the server with --enable-ollama for explicitly installed offline models. No model is downloaded automatically.'),el('div',{class:'field-grid two'},field('Embedding model',embed),field('Chat model',chat))),
    el('div',{class:'actions'},run,badge('Offline default','green')),status),
    panel('Retrieval pipeline','Live candidate counts for the last request.',visual),results);
}
function documents(){
  const title=input({maxlength:100,placeholder:'e.g. API guidelines'}),body=textarea({rows:7,maxlength:8000,placeholder:'Paste plain text or import a .txt / .md file…'});
  const file=el('input',{type:'file',accept:'.txt,.md,text/plain,text/markdown','aria-label':'Import plain text document'});
  const status=el('div',{class:'status','aria-live':'polite'}), cards=el('div',{class:'document-list'});
  function list(){
    cards.replaceChildren(...(inventory?.documents.length?inventory.documents.map(d=>{
      const remove=button('Remove',()=>action(remove,status,async()=>{await api('delete',{id:d.id});await refresh();list();status.replaceChildren(alert('Local document removed.','success'));}),'button subtle',{ 'aria-label':'Remove '+d.title});
      return el('div',{class:'doc-row'},el('div',{class:'doc-icon','aria-hidden':'true'},'▤'),el('div',{class:'doc-text'},el('strong',{},d.title),el('small',{},d.chunks+' chunks · '+d.text.length+' characters')),remove);
    }):[empty('No local documents yet. Import text to experiment with your own corpus.')]));
  }
  file.addEventListener('change',async()=>{const f=file.files[0];if(!f)return;try{if(!/\.(txt|md)$/i.test(f.name)||f.size>32000)throw Error('Choose a plain text or Markdown file up to 32 KB.');const value=await f.text();if(value.length>8000)throw Error('Document exceeds 8,000 characters.');title.value=f.name.replace(/\.[^.]+$/,'').slice(0,100);body.value=value;status.replaceChildren(alert('File loaded into the form; not stored until you add it.','success'));}catch(e){status.replaceChildren(alert(e.message));}finally{file.value='';}});
  const add=button('Add to local corpus →',()=>action(add,status,async()=>{await api('documents',{title:title.value,text:body.value});title.value='';body.value='';await refresh();list();status.replaceChildren(alert('Document indexed on subsequent retrievals.','success'));}),'button primary');
  list();
  return el('div',{class:'workspace'},el('div',{class:'metrics metrics-three'},metric('Sample passages',inventory?.samples.length??'—'),metric('Local documents',inventory?.documents.length??'—'),metric('Storage','SQLite','Local file only')),
   panel('Import a document','Documents stay in your local SQLite database until removed. Only plain text is accepted.',field('Document title',title),field('Text',body,'8,000 characters maximum; lines up to 800 characters, up to 60 chunks.'),field('Load a text file',file),el('div',{class:'actions'},add),status),
   panel('Local corpus','Remove a document to exclude it from future results.',cards),
   panel('Sample reference corpus','Six synthetic engineering reference documents; included by default.',(inventory?.samples||[]).map((d,i)=>evidenceCard({...d,id:d.citation},i))));
}
function evaluation(){
  const semantic=input({placeholder:'Installed embedding model (optional)',maxlength:120,disabled:!inventory?.ollama});
  const status=el('div',{class:'status','aria-live':'polite'}), out=el('div',{class:'result-stack'},empty('Run the 50-question synthetic evaluation to see comparative metrics and individual misses.'));
  const run=button('Run evaluation →',()=>action(run,status,async()=>{
    const d=await api('evaluate',{embedding:semantic.value.trim()}), a=d.bm25,b=d.hybrid;
    function bar(label,value,total){return el('div',{class:'measure'},el('div',{},el('strong',{},label),el('span',{},value+'/'+total)),el('progress',{value,max:total},value+'/'+total));}
    const summary=panel('Comparison','Synthetic retrieval performance · '+d.elapsed_ms+' ms total',el('div',{class:'metrics metrics-three'},metric('Queries',b.queries),metric('Hybrid top-1',Math.round(b.top1/b.answerable*1000)/10+'%'),metric('Unknowns abstained',b.abstained+'/'+b.unanswerable)),
      el('div',{class:'compare'},el('div',{},el('h3',{},'BM25'),bar('Top-1',a.top1,a.answerable),bar('Hit@3',a.hit_at_3,a.answerable),bar('Abstention',a.abstained,a.unanswerable),text('MRR '+a.mrr)),el('div',{},el('h3',{},'Hybrid'),bar('Top-1',b.top1,b.answerable),bar('Hit@3',b.hit_at_3,b.answerable),bar('Abstention',b.abstained,b.unanswerable),text('MRR '+b.mrr))));
    const filter=select([['all','All questions'],['miss','Hybrid misses only']],'all'),rows=el('div',{});
    function draw(){rows.replaceChildren(table(['Question','Expected source','BM25 rank','Hybrid rank','Hybrid result'],b.rows.map((r,i)=>({r,a:a.rows[i]})).filter(({r})=>filter.value==='all'||!r.pass).map(({r,a})=>[r.query,r.expected??'None',a.rank??'—',r.rank??'—',badge(r.pass?'Pass':'Miss',r.pass?'green':'red')])));}
    filter.addEventListener('change',draw);draw();
    const semanticReport=d.semantic_hybrid?panel('Learned semantic hybrid','Same synthetic cases using the selected local embedding model. A higher score is not assumed.',el('div',{class:'metrics metrics-three'},metric('Top-1',d.semantic_hybrid.top1+'/'+b.answerable),metric('Hit@3',d.semantic_hybrid.hit_at_3+'/'+b.answerable),metric('Unknown false positives',d.semantic_hybrid.false_positive_unknown)),table(['Question','Expected','Semantic rank','Result'],d.semantic_hybrid.rows.map(r=>[r.query,r.expected??'None',r.rank??'—',badge(r.pass?'Pass':'Miss',r.pass?'green':'red')]))):null;
    out.replaceChildren(summary,...(semanticReport?[semanticReport]:[]),panel('Case-by-case report' ,'A miss is retained, not hidden. Results are not a real-world accuracy guarantee.',field('Filter cases',filter),rows));status.replaceChildren(alert('Evaluation completed.','success'));
  }),'button primary');
  return el('div',{class:'workspace'},panel('Retrieval benchmarking','Run the original transparent 50-case fixture against BM25 and hybrid retrieval. Your imported documents are excluded.',field('Semantic embedding model (optional)',semantic,'Installed local embedding model; leave blank for the offline baseline. Model evaluation may take time.'),el('div',{class:'actions'},run,badge('Synthetic dataset')),status),out);
}
function agents(){
  const task=select([['research','Research with evidence'],['compare','Compare retrievers'],['audit','Audit tool boundaries']],'research');
  const q=textarea({rows:3,maxlength:500,value:'How can I keep tenant data isolated?'});
  const scope=scopeSelect(),status=el('div',{class:'status','aria-live':'polite'}),out=el('div',{class:'result-stack'},empty('Run a workflow to see the actual bounded tool trace.'));
  const run=button('Execute workflow →',()=>action(run,status,async()=>{
    const r=await api('agent',{task:task.value,query:q.value,scope:scope.value});
    out.replaceChildren(panel('Execution trace','Deterministic orchestration · no unrestricted model actions.',workflowGraph(r.steps)),resultView(r.result));status.replaceChildren(alert('Workflow completed locally.','success'));
  }),'button primary');
  return el('div',{class:'workspace'},panel('Tool workflow','A deterministic agent-pattern sandbox, not an autonomous LLM agent. Only built-in read-only tools are available.',field('Workflow',task),field('Task question',q),field('Corpus',scope),el('div',{class:'actions'},run),status),out);
}
function security(){
  const actor=select([['tenant-a','Tenant A'],['tenant-b','Tenant B']],'tenant-a'),resource=select([['tenant-a','Tenant A'],['tenant-b','Tenant B']],'tenant-b'),role=select([['viewer','Viewer'],['editor','Editor'],['admin','Admin']],'admin'),op=select([['read','Read'],['write','Write'],['delete','Delete']],'delete');
  const decision=el('div',{class:'decision','aria-live':'polite'});
  function check(){const a=authorize({id:'synthetic-actor',tenantId:actor.value,roles:[role.value]},op.value,{id:'synthetic-resource',tenantId:resource.value});decision.replaceChildren(badge(a.allowed?'ALLOWED':'DENIED',a.allowed?'green':'red'),el('strong',{},a.reason),text('Executed Forge’s actual pure authorization policy; not authentication.'));}
  check();
  const json=textarea({rows:7,maxlength:4000,value:JSON.stringify({route:'demo',authorization:'synthetic-token',profile:{email:'example@example.test',name:'Demo'},requestId:'demo-123'},null,2)});
  const redacted=el('pre',{class:'answer','aria-live':'polite'},'Run redaction to inspect the sanitized JSON.');
  const redactButton=button('Redact metadata',()=>{try{redacted.textContent=JSON.stringify(redact(JSON.parse(json.value)),null,2);}catch{redacted.textContent='Invalid JSON. Enter synthetic JSON metadata.';}},'button primary');
  const proposal=select([['read-evidence','Read evidence'],['shell','Run shell command'],['upload','Send source externally'],['write','Modify local file']],'shell');
  const trace=el('div',{class:'decision','aria-live':'polite'},text('Evaluate a synthetic proposed action.'));
  const gate=button('Evaluate tool policy',()=>{const ok=proposal.value==='read-evidence';trace.replaceChildren(badge(ok?'ALLOWED':'BLOCKED',ok?'green':'red'),text(ok?'Only the read-evidence capability is permitted in this demonstration.':'Action is outside the allowlist. Nothing was executed.'));},'button primary');
  return el('div',{class:'workspace'},panel('Tenant-aware authorization','Change the synthetic actor and resource to verify deny-by-default access.',el('div',{class:'field-grid two'},field('Actor tenant',actor),field('Actor role',role),field('Resource tenant',resource),field('Operation',op)),button('Evaluate access',check,'button primary'),decision),
    panel('Privacy-aware logging','Run the original Forge redaction utility. Use synthetic JSON only; free-form strings may still contain secrets.',field('Input metadata',json),redactButton,redacted),
    panel('Untrusted tool proposal','A deterministic allowlist demonstration for prompt-injection defense. This is not an LLM attack benchmark.',field('Proposed tool',proposal),gate,trace));
}
const pages={retrieval,neural:()=>neuralLab(inventory,resultView),documents,nexus:()=>nexusLab(resultView),cortex:()=>cortexLab(resultView),atlas:()=>atlasLab(resultView),evaluation,agents,security};
async function refresh(){inventory=await api('inventory');connection.textContent='● Local only';connection.classList.add('online');}
function route(focus=false){
  cancelNeural();cancelCortex();
  const key=location.hash.slice(1),item=nav.find(n=>n[0]===key)||nav[0];
  navEl.replaceChildren(...nav.map(n=>el('a',{href:'#'+n[0],class:'nav-link '+(n===item?'active':''),'aria-current':n===item?'page':null},el('span',{class:'nav-icon','aria-hidden':'true'},n[2]),el('span',{},n[1]))));
  main.replaceChildren(hero(item),pages[item[0]](),el('footer',{class:'footer'},'byapb. / LOCAL-FIRST ENGINEERING',el('span',{},'Synthetic examples · No telemetry')));
  if(focus) {main.focus();window.scrollTo(0,0);}
}
window.addEventListener('hashchange',()=>route(true));
try{await refresh();route();}catch(e){connection.textContent='Offline';main.replaceChildren(alert('Could not connect to the local Forge API. Restart studio_server.py, then reload.'));}
