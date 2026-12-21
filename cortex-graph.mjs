// Keyboard-accessible dependency navigation; no graph layout library or external requests.
import {el,button,badge,text,empty,input,field} from './studio-components.mjs';
export function architectureMap(graph,onSelect,options={}){
  const graphBox=el('div',{class:'cortex-graph'}),detail=el('div',{class:'cortex-node-detail','aria-live':'polite'});
  const filter=input({placeholder:'Filter by source path',maxlength:160});
  const related=el('input',{type:'checkbox',class:'check-control','aria-label':'Show related sources only'});
  const count=el('p',{class:'muted','aria-live':'polite'});
  let selected=graph.nodes[0]?.path,trail=selected?[selected]:[],cursor=0;
  const controls=[];
  const back=button('Previous node',()=>{if(cursor>0){selected=trail[--cursor];draw();}},'button subtle');
  const forward=button('Next node',()=>{if(cursor<trail.length-1){selected=trail[++cursor];draw();}},'button subtle');
  function adjacent(path){
    return new Set([path,...graph.edges.flatMap(e=>e.from===path?[e.to]:e.to===path?[e.from]:[])]);
  }
  function draw(){
    const query=filter.value.toLowerCase().trim(),neighbors=adjacent(selected);
    let visible=0;
    for(const [path,control] of controls){
      control.classList.toggle('active',path===selected);
      control.setAttribute('aria-pressed',String(path===selected));
      const show=(!query||path.toLowerCase().includes(query))&&(!related.checked||neighbors.has(path));
      control.hidden=!show;
      if(show)visible++;
    }
    count.textContent=visible+' of '+graph.nodes.length+' source nodes';
    back.disabled=cursor<=0;forward.disabled=cursor>=trail.length-1;
    const node=graph.nodes.find(x=>x.path===selected);
    if(!node){detail.replaceChildren(empty('No source files in the collection.'));return;}
    const deps=[...new Set(graph.edges.filter(e=>e.from===selected).map(e=>e.to))],consumers=[...new Set(graph.edges.filter(e=>e.to===selected).map(e=>e.from))];
    const group=(title,items)=>el('div',{class:'cortex-edge-group'},el('strong',{},title),items.length?items.map(p=>button(p,()=>choose(p),'source-select')):text('None resolved'));
    detail.replaceChildren(el('h3',{},node.path),el('div',{class:'actions'},badge(node.symbols+' symbols'),badge(node.imports+' imports'),badge(node.consumers+' consumers')),el('div',{class:'cortex-edges'},group('Imported by ←',consumers),group('Imports →',deps)),button(options.selectLabel||'Load for change analysis',()=>onSelect(node.path),'button primary'));
  }
  function choose(path,focus=false){
    if(path!==selected){selected=path;trail=[...trail.slice(0,cursor+1),path].slice(-40);cursor=trail.length-1;}
    draw();
    if(focus)controls.find(([p,c])=>p===path&&!c.hidden)?.[1].focus();
  }
  filter.addEventListener('input',draw);related.addEventListener('change',draw);
  for(const node of graph.nodes){
    const control=button('',()=>choose(node.path),'cortex-node',{'aria-label':'Inspect '+node.path});
    control.append(el('span',{class:'cortex-node-icon','aria-hidden':'true'},'⌬'),el('strong',{},node.path),el('small',{},node.imports+' imports · '+node.consumers+' consumers'));
    control.addEventListener('keydown',event=>{
      const active=controls.filter(([,c])=>!c.hidden);const i=active.findIndex(([p])=>p===node.path);
      let target=event.key==='Home'?0:event.key==='End'?active.length-1:['ArrowRight','ArrowDown'].includes(event.key)?Math.min(i+1,active.length-1):['ArrowLeft','ArrowUp'].includes(event.key)?Math.max(0,i-1):-1;
      if(target>=0&&active[target]){event.preventDefault();choose(active[target][0],true);}
    });
    controls.push([node.path,control]);graphBox.append(control);
  }
  draw();
  return el('div',{class:'atlas-graph-wrap'},el('div',{class:'atlas-graph-controls'},field('Filter architecture',filter),el('label',{class:'check-row'},related,'Show related sources only'),el('div',{class:'actions'},back,forward),count),el('div',{class:'cortex-map'},graphBox,detail));
}
