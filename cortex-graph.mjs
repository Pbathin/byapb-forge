// Accessible dependency visualization: selectable source nodes, direction and counts.
import {el,button,badge,text,empty} from './studio-components.mjs';
export function architectureMap(graph,onSelect){
  const graphBox=el('div',{class:'cortex-graph'}),detail=el('div',{class:'cortex-node-detail','aria-live':'polite'});
  let selected=graph.nodes[0]?.path;
  const controls=[];
  function draw(){
    for(const [path,control] of controls){
      control.classList.toggle('active',path===selected);
      control.setAttribute('aria-pressed',String(path===selected));
    }
    const node=graph.nodes.find(x=>x.path===selected);
    if(!node){detail.replaceChildren(empty('No source files in the collection.'));return;}
    const deps=[...new Set(graph.edges.filter(e=>e.from===selected).map(e=>e.to))],consumers=[...new Set(graph.edges.filter(e=>e.to===selected).map(e=>e.from))];
    const group=(title,items)=>el('div',{class:'cortex-edge-group'},el('strong',{},title),items.length?items.map(p=>button(p,()=>choose(p),'source-select')):text('None resolved'));
    detail.replaceChildren(el('h3',{},node.path),el('div',{class:'actions'},badge(node.symbols+' symbols'),badge(node.imports+' imports'),badge(node.consumers+' consumers')),el('div',{class:'cortex-edges'},group('Imported by ←',consumers),group('Imports →',deps)),button('Load for change analysis',()=>onSelect(node.path),'button primary'));
  }
  function choose(path){selected=path;draw();}
  for(const node of graph.nodes){
    const control=button('',()=>choose(node.path),'cortex-node',{'aria-label':'Inspect '+node.path});
    control.append(el('span',{class:'cortex-node-icon','aria-hidden':'true'},'⌬'),el('strong',{},node.path),el('small',{},node.imports+' imports · '+node.consumers+' consumers'));
    controls.push([node.path,control]);graphBox.append(control);
  }
  draw();
  return el('div',{class:'cortex-map'},graphBox,detail);
}
