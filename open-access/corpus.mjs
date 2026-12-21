// Original synthetic reference project. No employer or customer data.
export const sources = Object.freeze([
  {id:'S1',path:'src/auth.ts',title:'Session boundary',area:'Identity',text:'01  export function requireSession(session) {\n02    if (!session || session.expiresAt <= Date.now())\n03      throw new Error("UNAUTHENTICATED");\n04    return session;\n05  }',summary:'Expired or absent sessions are rejected before access to application services.'},
  {id:'S2',path:'src/policy.ts',title:'Tenant authorization',area:'Authorization',text:'01  export function mayRead(user, record) {\n02    return user.tenantId === record.tenantId\n03      && user.permissions.includes("record:read");\n04  }',summary:'A read requires both tenant equality and the explicit record:read permission.'},
  {id:'S3',path:'src/repository.ts',title:'Scoped data access',area:'Data',text:'01  export async function getRecord(db, tenantId, id) {\n02    return db.records.findOne({ tenantId, id });\n03  }',summary:'The data lookup includes the trusted tenant identifier as well as the record identifier.'},
  {id:'S4',path:'src/handler.ts',title:'Request orchestration',area:'API',text:'01  const user = requireSession(request.session);\n02  const record = await getRecord(db, user.tenantId, id);\n03  if (!record || !mayRead(user, record)) return notFound();\n04  return json(record);',summary:'The handler validates sessions, scopes queries to the session tenant and applies access policy before responding.'},
  {id:'S5',path:'src/events.ts',title:'Idempotent processing',area:'Reliability',text:'01  await db.transaction(async (tx) => {\n02    if (!await tx.claimUnique(event.id)) return;\n03    await tx.apply(event);\n04  });',summary:'An event ID is claimed uniquely inside the same transaction as its mutation, so repeats do not apply again.'},
  {id:'S6',path:'src/audit.ts',title:'Minimal audit record',area:'Observability',text:'01  audit.write({ action, outcome, requestId });\n02  // Never include tokens, payloads or secrets.',summary:'Audit records retain action, outcome and request correlation without raw user payloads or credentials.'}
].map(Object.freeze));
export const scenarios = Object.freeze([
 {id:'tenant',title:'Tenant isolation',question:'How does the application prevent cross-tenant record reads?',ids:['S1','S2','S3','S4'],answer:'The request validates the session [S1], queries by the session tenant and record identifier [S3, S4], then checks tenant equality and permission [S2]. All of these boundaries matter.'},
 {id:'session',title:'Session integrity',question:'What happens when a session is missing or expired?',ids:['S1','S4'],answer:'The session guard rejects missing or expired sessions [S1]. The handler invokes that guard before reading any record [S4].'},
 {id:'reliability',title:'Duplicate events',question:'How does the event handler avoid applying the same event twice?',ids:['S5'],answer:'The event ID is claimed uniquely before its mutation, with both operations in one transaction [S5]. A repeated ID exits without applying the mutation.'},
 {id:'audit',title:'Privacy-aware audit',question:'What does the example audit record include and exclude?',ids:['S6'],answer:'The audit records action, outcome and request identifier. Raw tokens, payloads and secrets are deliberately excluded [S6].'},
 {id:'impact',title:'Change impact',question:'What should be checked if tenant scoping is removed from the repository?',ids:['S2','S3','S4'],answer:'Review the repository query [S3], handler [S4] and authorization policy [S2]. A policy denial is not a substitute for data-layer scoping. Add cross-tenant negative tests before accepting the change.'}
].map(s=>Object.freeze({...s,ids:Object.freeze(s.ids)})));
export const edges = Object.freeze([['S4','S1'],['S4','S3'],['S4','S2']].map(Object.freeze));
export function getScenario(id){return scenarios.find(s=>s.id===id)}
export function evidence(id){const s=getScenario(id);return s?s.ids.map(id=>sources.find(x=>x.id===id)):[]}
export function searchSources(query){
 const terms=String(query).toLowerCase().match(/[a-z0-9]+/g)?.filter(x=>x.length>1).slice(0,24)||[];
 return sources.map(source=>({source,score:terms.reduce((n,t)=>n+(source.title+' '+source.path+' '+source.summary+' '+source.text).toLowerCase().includes(t),0)})).filter(x=>x.score>0||!terms.length).sort((a,b)=>b.score-a.score||a.source.id.localeCompare(b.source.id));
}
