// Small, explicit component primitives. All dynamic text is assigned via textContent.
export function el(tag, attrs={}, ...children) {
  const item=document.createElement(tag);
  for(const [key,value] of Object.entries(attrs)) {
    if(value===undefined || value===null || value===false) continue;
    if(key==='class') item.className=value;
    else if(key.startsWith('on') && typeof value==='function') item.addEventListener(key.slice(2).toLowerCase(),value);
    else if(key==='value') item.value=value;
    else if(key==='checked' || key==='disabled') item[key]=Boolean(value);
    else item.setAttribute(key,value===true?'':String(value));
  }
  function append(child) {
    if(Array.isArray(child)) child.forEach(append);
    else if(child instanceof Node) item.append(child);
    else if(child!==null && child!==undefined && child!==false) item.append(document.createTextNode(String(child)));
  }
  children.forEach(append); return item;
}
export const text=(s,cls='muted')=>el('p',{class:cls},s);
export const button=(label,fn,cls='button',extra={})=>el('button',{type:'button',class:cls,onClick:fn,...extra},label);
export const badge=(label,tone='')=>el('span',{class:'badge '+tone},label);
export function panel(title, description, ...body) {
  return el('section',{class:'panel'},el('header',{class:'panel-head'},el('h2',{},title),description?text(description):null),...body);
}
export function field(label,control,help='') {
  if(!control.hasAttribute('aria-label')) control.setAttribute('aria-label',label);
  return el('label',{class:'field'},el('span',{class:'label'},label),control,help?el('small',{},help):null);
}
export function select(options,value) {
  const control=el('select',{},options.map(([v,label])=>el('option',{value:v},label)));
  control.value=value;return control;
}
export const input=(attrs={})=>el('input',{type:'text',...attrs});
export const textarea=(attrs={})=>el('textarea',attrs);
export const metric=(label,value,detail='')=>el('div',{class:'metric'},el('span',{},label),el('strong',{},value),detail?el('small',{},detail):null);
export const empty=(message)=>el('div',{class:'empty'},el('span',{class:'empty-mark','aria-hidden':'true'},'✳'),text(message));
export function alert(message,tone='error') {return el('div',{class:'alert '+tone,role:tone==='error'?'alert':'status'},message);}
export function evidenceCard(row,i) {
  return el('details',{class:'evidence',open:i===0},el('summary',{},el('span',{class:'rank'},String(i+1).padStart(2,'0')),el('span',{class:'evidence-title'},row.title,el('small',{},row.id)),row.score===undefined?null:el('span',{class:'score'},row.score.toFixed(4))),el('pre',{},row.text));
}
export function table(headers,rows){return el('div',{class:'table-wrap'},el('table',{},el('thead',{},el('tr',{},headers.map(h=>el('th',{scope:'col'},h)))),el('tbody',{},rows.map(r=>el('tr',{},r.map(v=>el('td',{},v)))))));}
export async function api(path,payload) {
  const response=await fetch('/api/'+path,payload===undefined?{}:{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(payload)});
  const result=await response.json(); if(!response.ok) throw Error(result.error||'Local service unavailable.');return result;
}
export async function action(control,status,fn) {
  if(control.disabled)return;
  control.disabled=true;control.setAttribute('aria-busy','true');status.replaceChildren(alert('Working locally…','info'));
  try {await fn();} catch(error) {status.replaceChildren(alert(error.message));}
  finally {control.disabled=false;control.removeAttribute('aria-busy');}
}
