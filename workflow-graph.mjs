import {el,text,badge,empty} from './studio-components.mjs';
// Inspect actual completed trace steps. No invented timestamps or simulated actions.
export function workflowGraph(steps) {
  if(!steps?.length)return empty('No execution trace yet.');
  let selected=0;
  const graph=el('div',{class:'workflow-graph','aria-label':'Interactive execution trace'});
  const detail=el('div',{class:'workflow-detail','aria-live':'polite'});
  const controls=[];
  function choose(i){
    selected=i;
    controls.forEach((control,j)=>{control.setAttribute('aria-pressed',String(i===j));control.classList.toggle('active',i===j);});
    const s=steps[i];detail.replaceChildren(el('span',{class:'eyebrow'},'STEP '+String(i+1).padStart(2,'0')),el('h3',{},s.name),text(s.detail),badge(s.status==='complete'?'Completed':s.status,s.status==='complete'?'green':''));
  }
  steps.forEach((step,i)=>{
    const control=el('button',{type:'button',class:'workflow-node','aria-label':'Inspect step '+(i+1)+': '+step.name,'aria-pressed':'false',onClick:()=>choose(i)},el('span',{class:'workflow-number'},String(i+1).padStart(2,'0')),el('span',{class:'workflow-name'},step.name),el('span',{class:'workflow-state','aria-hidden':'true'},step.status==='complete'?'✓':'•'));
    controls.push(control);graph.append(control);
    if(i<steps.length-1)graph.append(el('span',{class:'workflow-connector','aria-hidden':'true'},'→'));
  });
  graph.addEventListener('keydown',e=>{
    if(!['ArrowRight','ArrowLeft','ArrowDown','ArrowUp','Home','End'].includes(e.key))return;
    e.preventDefault();const i=e.key==='Home'?0:e.key==='End'?steps.length-1:(selected+(['ArrowRight','ArrowDown'].includes(e.key)?1:-1)+steps.length)%steps.length;
    choose(i);controls[i].focus();
  });
  choose(0);return el('div',{class:'workflow-wrap'},graph,detail);
}
