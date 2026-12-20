// Neural Lab: streaming transport, ephemeral history, explicit model selection.
import {el,text,button,badge,panel,field,select,input,textarea,metric,empty,alert,api,action,evidenceCard} from './studio-components.mjs';
let turns=[];
let active=null;
export function cancelNeural(){if(active){active.abort();active=null;}}
export async function readEvents(payload,onEvent,signal){
  const response=await fetch('/api/chat-stream',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(payload),signal});
  if(!response.ok){const error=await response.json();throw Error(error.error||'Local model request failed.');}
  if(!response.body)throw Error('This browser cannot read streaming responses.');
  const reader=response.body.getReader(), decoder=new TextDecoder();let pending='',count=0,final=false;
  try{
    while(true){
      const {done,value}=await reader.read();
      if(done){pending+=decoder.decode();break;}
      count+=value.byteLength;if(count>2_000_000)throw Error('Stream exceeded client limit.');
      pending+=decoder.decode(value,{stream:true});
      let nl;
      while((nl=pending.indexOf('\n'))>=0){
        const line=pending.slice(0,nl);pending=pending.slice(nl+1);
        if(!line.trim())continue;
        const e=JSON.parse(line);if(e.type==='final')final=true;
        onEvent(e);
      }
    }
    if(pending.trim()||!final)throw Error('Local stream ended without a verified final response.');
  }finally{await reader.cancel().catch(()=>{});}
}
export function neuralLab(inventory,resultView){
  const status=el('div',{class:'status','aria-live':'polite'}),stack=el('div',{class:'result-stack'}),connection=el('div',{class:'model-status'},badge('Checking runtime'));
  const q=textarea({rows:3,maxlength:500,value:'Explain how tenant boundaries protect data.'});
  const scope=select([['all','Sample + local'],['sample','Sample corpus'],['local','Local only']],'all');
  const chat=select([['','Extractive fallback']],'');
  const embedding=select([['','Hashed features (offline)']],'');
  const threshold=select([['0.55','0.55 · balanced'],['0.40','0.40 · permissive'],['0.70','0.70 · strict']],'0.55');
  const follow=el('input',{type:'checkbox',class:'check-control','aria-label':'Include previous question in retrieval'});
  const history=el('div',{class:'conversation'});
  function drawHistory(){history.replaceChildren(...(turns.length?turns.map((turn,i)=>el('details',{class:'conversation-turn'},el('summary',{},el('span',{class:'rank'},String(i+1)),turn.question),el('pre',{},turn.answer))):[empty('Conversation history is empty. It is kept in memory for this tab only.')]));}
  drawHistory();
  const clear=button('Clear conversation',()=>{turns=[];drawHistory();stack.replaceChildren(empty('Conversation cleared.'));},'button subtle');
  const refresh=button('Refresh installed models',()=>action(refresh,status,loadModels),'button subtle');
  async function loadModels(){
    const data=await api('models');
    const names=data.models.map(m=>[m.name,m.name]);
    const prior=chat.value,prevEmb=embedding.value;
    chat.replaceChildren(el('option',{value:''},'Extractive fallback'),...names.map(([v,l])=>el('option',{value:v},l)));
    embedding.replaceChildren(el('option',{value:''},'Hashed features (offline)'),...names.map(([v,l])=>el('option',{value:v},l)));
    if(names.some(n=>n[0]===prior))chat.value=prior;
    if(names.some(n=>n[0]===prevEmb))embedding.value=prevEmb;
    connection.replaceChildren(badge(data.connected?'Local daemon connected':data.enabled?'Daemon unavailable':'Ollama disabled',data.connected?'green':''),text(data.connected?data.models.length+' installed local model entries. Choose an embedding-capable model and/or chat-capable model.':'Start Ollama with OLLAMA_NO_CLOUD=1 and restart Studio with --enable-ollama. No model is pulled automatically.'));
    status.replaceChildren();
  }
  loadModels().catch(e=>connection.replaceChildren(alert(e.message)));
  const stop=button('Stop response',()=>cancelNeural(),'button subtle',{disabled:true});
  const run=button('Generate response →',async()=>{
    if(active)return;
    const controller=new AbortController();active=controller;run.disabled=true;clear.disabled=true;stop.disabled=false;
    status.replaceChildren(alert('Retrieving local evidence…','info'));
    const draft=el('pre',{class:'answer draft-text'}),draftPane=panel('Provisional model draft','Unverified until citations are checked. An invalid result is discarded.',draft);
    stack.replaceChildren(empty('Retrieval in progress…'));
    try{
      let received=false;
      await readEvents({query:q.value,scope:scope.value,strategy:'hybrid',limit:3,chat:chat.value,embedding:embedding.value,threshold:embedding.value?Number(threshold.value):0.23,history:turns.slice(-4),followup:follow.checked},e=>{
        if(e.type==='retrieval'){
          stack.replaceChildren(panel('Retrieved evidence','Actual candidates selected before generation.',e.result.selected.length?e.result.selected.map(evidenceCard):empty('No evidence passed the retrieval gates.')));
          status.replaceChildren(alert(chat.value?'Evidence retrieved. Awaiting local inference…':'Evidence retrieved. Extractive mode.','info'));
        }else if(e.type==='delta'){
          if(!received){received=true;stack.prepend(draftPane);}
          draft.append(document.createTextNode(e.text));
        }else if(e.type==='final'){
          const r=e.result;stack.replaceChildren(resultView(r));
          if(r.generation)stack.prepend(alert(r.generation,r.mode==='generated'?'success':'info'));
          turns=[...turns,{question:r.query,answer:r.answer.slice(0,2000)}].slice(-4);drawHistory();
          status.replaceChildren(alert('Response completed locally.','success'));
        }
      },controller.signal);
    }catch(e){stack.replaceChildren(empty(controller.signal.aborted?'Response stopped. No unfinished draft was retained.':'The response could not be completed.'));status.replaceChildren(alert(controller.signal.aborted?'Stopped.':e.message,controller.signal.aborted?'info':'error'));}
    finally{if(active===controller)active=null;run.disabled=false;clear.disabled=false;stop.disabled=true;}
  },'button primary');
  const agentQ=textarea({rows:2,maxlength:500,value:'Compare retry and idempotency policies.'});
  const agentStatus=el('div',{class:'status','aria-live':'polite'}), agentOut=el('div',{class:'result-stack'});
  const agentRun=button('Run model-planned workflow →',()=>action(agentRun,agentStatus,async()=>{
    if(!chat.value)throw Error('Select an installed chat model first.');
    const r=await api('neural-agent',{query:agentQ.value,scope:scope.value,chat:chat.value,embedding:embedding.value});
    agentOut.replaceChildren(panel('Validated tool trace','Only approved read-only tools executed.',el('ol',{class:'trace'},r.steps.map((s,i)=>el('li',{},el('span',{class:'trace-index'},String(i+1)),el('div',{},el('strong',{},s.name),text(s.detail)),badge('Complete','green'))))),resultView(r.result));agentStatus.replaceChildren(alert('Bounded workflow completed.','success'));
  }),'button primary');
  stack.replaceChildren(empty('Choose a model, ask a question and watch actual local tokens arrive.'));
  return el('div',{class:'workspace neural-workspace'},panel('Local runtime','Explicitly select installed models. The extractive fallback requires no model.',connection,el('div',{class:'field-grid two'},field('Chat model',chat),field('Embedding model',embedding),field('Semantic threshold',threshold),field('Corpus',scope)),refresh),
    panel('Conversation','Real token streaming with verified citation IDs. No conversation is saved to disk.',field('Question',q),el('label',{class:'check-row'},follow,'Include previous question in retrieval'),el('div',{class:'actions'},run,stop,clear),status),
    stack,panel('Recent turns','At most four prior turns are passed as untrusted context.',history),
    panel('Controlled model planner','The model proposes at most three read-only actions; the server validates the entire plan before executing any tool.',field('Workflow question',agentQ),agentRun,agentStatus,agentOut));
}
