import test from 'node:test';
import assert from 'node:assert/strict';
import { mkdtempSync, rmSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { DatabaseSync } from 'node:sqlite';
import { DurableIdempotencyStore } from './forge-durable.mjs';
import { IdempotencyConflict, CapacityExceeded } from './forge-idempotency.mjs';
import { withPolicy, policyMiddleware } from './forge-adapters.ts';

const ctx = { tenantId: 'tenant-1', actorId: 'actor-1', operationId: 'create', key: 'key-1', requestBytes: '{"item":"synthetic"}' };
const init = 'CREATE TABLE IF NOT EXISTS records (id INTEGER PRIMARY KEY, tenant TEXT NOT NULL, name TEXT NOT NULL) STRICT;';
const write = db => ({ id: Number(db.prepare('INSERT INTO records(tenant,name) VALUES (?,?)').run(ctx.tenantId,'example').lastInsertRowid) });
function fixture(t, options = {}) {
  const directory = mkdtempSync(join(tmpdir(), 'forge-'));
  const file = join(directory, 'data.sqlite');
  const store = new DurableIdempotencyStore(file, options);
  store.initialize(init);
  t.after(() => { store.close(); rmSync(directory,{recursive:true,force:true}); });
  return { store, file };
}
function count(file) {
  const db = new DatabaseSync(file);
  try { return db.prepare('SELECT count(*) AS n FROM records').get().n; }
  finally { db.close(); }
}
test('durable replay survives close and reopen', t => {
  const { store, file } = fixture(t);
  const result = store.run(ctx, write);
  store.close();
  const reopened = new DurableIdempotencyStore(file);
  try {
    assert.deepEqual(reopened.run(ctx, () => { throw Error('must not run'); }), result);
    assert.equal(count(file), 1);
  } finally { reopened.close(); }
});
test('second connection sees committed result and different bytes conflict', t => {
  const { store, file } = fixture(t);
  const second = new DurableIdempotencyStore(file);
  try {
    const first = store.run(ctx, write);
    assert.deepEqual(second.run(ctx, write), first);
    assert.throws(() => second.run({...ctx,requestBytes:'changed'},write), IdempotencyConflict);
    assert.equal(count(file),1);
  } finally {second.close();}
});
test('durable store rolls back domain changes when callback fails', t => {
  const { store, file } = fixture(t);
  assert.throws(() => store.run(ctx, db => { write(db); throw Error('synthetic failure'); }), /synthetic failure/);
  assert.equal(count(file),0);
  assert.deepEqual(store.run(ctx,write),{id:1});
  assert.equal(count(file),1);
});
test('oversized result rolls back same database effects', t => {
  const { store, file } = fixture(t);
  assert.throws(() => store.run(ctx, db => { write(db); return 'x'.repeat(65_537); }), /bounded JSON/);
  assert.equal(count(file),0);
});
test('different actor, operation and tenant do not replay each other', t => {
  const { store, file } = fixture(t);
  store.run(ctx, write);
  store.run({...ctx,tenantId:'tenant-2'},write);
  store.run({...ctx,actorId:'actor-2'},write);
  store.run({...ctx,operationId:'update'},write);
  assert.equal(count(file),4);
});
test('capacity denies new request without dropping durable replay', t => {
  const { store, file } = fixture(t,{maxEntries:1});
  const result=store.run(ctx,write);
  assert.throws(()=>store.run({...ctx,key:'new'},write),CapacityExceeded);
  assert.deepEqual(store.run(ctx,write),result);
  assert.equal(count(file),1);
});
test('async mutation rejected before execution and no database change', t => {
  const { store, file } = fixture(t);
  let called=false;
  assert.throws(()=>store.run(ctx,async db=>{called=true;return write(db);}),/synchronous/);
  assert.equal(called,false);
  assert.equal(count(file),0);
});
test('nested transaction rejected and rolled back', t => {
  const { store, file } = fixture(t);
  assert.throws(()=>store.run(ctx,db=>{write(db);return store.run({...ctx,key:'nested'},write);}),/nested transaction/);
  assert.equal(count(file),0);
});
const principal = {id:'actor-1',tenantId:'tenant-1',roles:['editor']};
const resource = {id:'record-1',tenantId:'tenant-1'};
const req = new Request('http://localhost/demo');
const dependencies = {action:'write',authenticate:async()=>principal,loadResource:async()=>resource};
test('Fetch policy adapter preserves successful response and disables caching', async () => {
  const handle=withPolicy(dependencies,async (_request,p,r)=>Response.json({id:r.id,actor:p.id},{status:201,headers:{'X-Test':'yes'}}));
  const result=await handle(req);
  assert.equal(result.status,201);
  assert.equal(result.headers.get('cache-control'),'no-store');
  assert.equal(result.headers.get('x-test'),'yes');
  assert.deepEqual(await result.json(),{id:'record-1',actor:'actor-1'});
});
test('unauthenticated adapter avoids resource load and handler', async () => {
  let calls=0;
  const handler=withPolicy({...dependencies,authenticate:async()=>null,loadResource:async()=>{calls++;return resource;}},async()=>{calls++;return Response.json({});});
  assert.equal((await handler(req)).status,401);
  assert.equal(calls,0);
});
test('cross tenant denial does not invoke protected handler', async () => {
  let calls=0;
  const handle=withPolicy({...dependencies,loadResource:async()=>({...resource,tenantId:'tenant-2'})},async()=>{calls++;return Response.json({});});
  assert.equal((await handle(req)).status,403);
  assert.equal(calls,0);
});
test('missing or forbidden resources give same generic response', async () => {
  const handler=async()=>Response.json({ok:true});
  const a=await withPolicy({...dependencies,loadResource:async()=>null},handler)(req);
  const b=await withPolicy({...dependencies,loadResource:async()=>({...resource,tenantId:'x'})},handler)(req);
  assert.equal(a.status,b.status);
  assert.deepEqual(await a.json(),await b.json());
});
test('failed authentication lookup and handler errors are sanitized', async () => {
  const secret='internal connection details';
  for (const handle of [
    withPolicy({...dependencies,authenticate:async()=>{throw Error(secret);}},async()=>Response.json({})),
    withPolicy(dependencies,async()=>{throw Error(secret);})
  ]) {
    const result=await handle(req);
    assert.equal(result.status,500);assert.equal((await result.text()).includes(secret),false);
  }
});
function responseStub() {
  return {locals:{},headers:{},code:200,body:null,
    setHeader(n,v){this.headers[n]=v;},
    status(c){this.code=c;return this;},
    json(body){this.body=body;}
  };
}
test('Express-style adapter sets only verified context and passes control', async () => {
  const res=responseStub();let called=0;
  await policyMiddleware(dependencies)(req,res,()=>called++);
  assert.equal(called,1);assert.deepEqual(res.locals.forgePrincipal,principal);
  assert.deepEqual(res.locals.forgeResource,resource);assert.equal(res.headers['Cache-Control'],'no-store');
});
test('Express-style adapter denies insufficient role without next', async () => {
  const res=responseStub();let called=0;
  await policyMiddleware({...dependencies,authenticate:async()=>({...principal,roles:['viewer']})})(req,res,()=>called++);
  assert.equal(called,0);assert.equal(res.code,403);assert.deepEqual(res.body,{error:'forbidden'});
});
