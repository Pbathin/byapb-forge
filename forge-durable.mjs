import { DatabaseSync } from 'node:sqlite';
import { createHash } from 'node:crypto';
import { IdempotencyConflict, CapacityExceeded } from './forge-idempotency.mjs';

const valid = x => typeof x === 'string' && x.trim().length > 0 && x.length <= 128;

/**
 * Durable, SQLite-local reference. Business writes and the idempotency record
 * must use the same connection and transaction. Callback MUST be synchronous
 * and perform only same-database work (no network, filesystem or other effects).
 * Do not expose this database handle to untrusted callers.
 */
export class DurableIdempotencyStore {
  #db; #max; #active = false; #closed = false;
  constructor(path, { maxEntries = 10_000 } = {}) {
    if (typeof path !== 'string' || !path || !Number.isSafeInteger(maxEntries) ||
        maxEntries < 1 || maxEntries > 1_000_000) throw new TypeError('Invalid database configuration');
    this.#max = maxEntries;
    this.#db = new DatabaseSync(path);
    try {
      this.#db.exec(`PRAGMA busy_timeout=3000;
        PRAGMA foreign_keys=ON;
        CREATE TABLE IF NOT EXISTS forge_idempotency (
          tenant TEXT NOT NULL, actor TEXT NOT NULL, operation TEXT NOT NULL,
          request_key TEXT NOT NULL, fingerprint TEXT NOT NULL, result_json TEXT NOT NULL,
          PRIMARY KEY (tenant, actor, operation, request_key)
        ) STRICT;`);
    } catch (error) { this.#db.close(); throw error; }
  }

  // Initialize a synthetic domain schema before invoking run. Trusted code only.
  initialize(sql) {
    if (this.#closed || this.#active) throw new Error('Store unavailable');
    this.#db.exec(sql);
  }

  run({ tenantId, actorId, operationId, key, requestBytes }, mutate) {
    if (this.#closed || this.#active) throw new Error('Store unavailable or nested transaction');
    if (![tenantId, actorId, operationId, key].every(valid) ||
        !(typeof requestBytes === 'string' || requestBytes instanceof Uint8Array) ||
        Buffer.byteLength(requestBytes) > 1_048_576 || typeof mutate !== 'function' ||
        mutate.constructor?.name === 'AsyncFunction') throw new TypeError('Invalid synchronous idempotency context');
    const args = [tenantId, actorId, operationId, key];
    const fingerprint = createHash('sha256').update(requestBytes).digest('hex');
    this.#active = true;
    let began = false;
    try {
      this.#db.exec('BEGIN IMMEDIATE');
      began = true;
      const row = this.#db.prepare('SELECT fingerprint, result_json FROM forge_idempotency WHERE tenant=? AND actor=? AND operation=? AND request_key=?').get(...args);
      if (row) {
        if (fingerprint !== row.fingerprint) throw new IdempotencyConflict('Key reused for different request bytes');
        const result = JSON.parse(row.result_json);
        this.#db.exec('COMMIT'); began = false;
        return result;
      }
      if (this.#db.prepare('SELECT count(*) AS n FROM forge_idempotency').get().n >= this.#max) {
        throw new CapacityExceeded('Durable store capacity reached; explicit retention policy required');
      }
      // Prevent accidental transaction commits/rollbacks by requiring trusted callback code.
      // External effects and arbitrary user-controlled SQL are forbidden.
      const result = mutate(this.#db);
      if (result && typeof result.then === 'function') throw new TypeError('Mutation must be synchronous');
      const json = JSON.stringify(result);
      if (json === undefined || Buffer.byteLength(json) > 65_536) throw new TypeError('Result must be bounded JSON');
      this.#db.prepare('INSERT INTO forge_idempotency VALUES (?, ?, ?, ?, ?, ?)').run(...args, fingerprint, json);
      this.#db.exec('COMMIT'); began = false;
      return JSON.parse(json);
    } catch (error) {
      if (began) this.#db.exec('ROLLBACK');
      throw error;
    } finally { this.#active = false; }
  }

  close() {
    if (this.#active) throw new Error('Transaction active');
    if (!this.#closed) { this.#db.close(); this.#closed = true; }
  }
}
