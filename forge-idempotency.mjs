import { createHash } from 'node:crypto';
const valid = (x, max = 128) => typeof x === 'string' && x.length > 0 && x.length <= max;
export class IdempotencyConflict extends Error {}
export class CapacityExceeded extends Error {}

/**
 * Single-process demonstration of scoped request coalescing. Hash the exact request
 * bytes, cache only successful results, and expire entries from completion time.
 * A distributed service needs a durable atomic store and reconciliation.
 */
export class IdempotencyStore {
  #entries = new Map();
  #ttl; #limit; #clock;
  constructor({ ttlMs = 60_000, maxEntries = 256, clock = Date.now } = {}) {
    if (!Number.isSafeInteger(ttlMs) || ttlMs < 1 || !Number.isInteger(maxEntries) ||
        maxEntries < 1 || maxEntries > 10_000 || typeof clock !== 'function') throw new TypeError('Invalid store options');
    this.#ttl = ttlMs; this.#limit = maxEntries; this.#clock = clock;
  }
  #prune() {
    const now = this.#clock();
    for (const [key, entry] of this.#entries) if (!entry.pending && entry.expiresAt <= now) this.#entries.delete(key);
  }
  async run({ tenantId, actorId, operationId, key, requestBytes }, operation) {
    if (![tenantId, actorId, operationId, key].every(x => valid(x)) ||
        !(typeof requestBytes === 'string' || requestBytes instanceof Uint8Array) ||
        typeof operation !== 'function' || Buffer.byteLength(requestBytes) > 1_048_576) {
      throw new TypeError('Invalid idempotency context');
    }
    const scoped = JSON.stringify([tenantId, actorId, operationId, key]);
    const fingerprint = createHash('sha256').update(requestBytes).digest('hex');
    this.#prune();
    const existing = this.#entries.get(scoped);
    if (existing) {
      if (existing.fingerprint !== fingerprint) throw new IdempotencyConflict('Key reused for different request bytes');
      return structuredClone(await existing.promise);
    }
    if (this.#entries.size >= this.#limit) throw new CapacityExceeded('Store capacity reached');
    const entry = { fingerprint, pending: true, expiresAt: Infinity, promise: null };
    // Start in the microtask queue so the entry is visible before the operation.
    entry.promise = Promise.resolve().then(operation).then(
      result => structuredClone(result)
    ).then(result => {
      entry.pending = false; entry.expiresAt = this.#clock() + this.#ttl; return result;
    }).catch(error => {
      this.#entries.delete(scoped);
      throw error;
    });
    this.#entries.set(scoped, entry);
    return structuredClone(await entry.promise);
  }
}
