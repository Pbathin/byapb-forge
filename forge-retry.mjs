import { setTimeout as wait } from 'node:timers/promises';

/**
 * Retry a caller-declared idempotent operation with bounded exponential full jitter.
 * The operation must honor its AbortSignal; this utility cannot stop non-cooperative IO.
 * No retries unless the caller explicitly approves the error as retryable.
 */
export async function retry(operation, {
  idempotent = false, attempts = 3, baseDelayMs = 100, maxDelayMs = 2000,
  signal, shouldRetry = () => false, random = Math.random,
  sleep = (ms, signal) => wait(ms, undefined, { signal }),
} = {}) {
  if (typeof operation !== 'function' || typeof shouldRetry !== 'function' ||
      typeof random !== 'function' || typeof sleep !== 'function' ||
      !Number.isInteger(attempts) || attempts < 1 || attempts > 10 ||
      !Number.isInteger(baseDelayMs) || baseDelayMs < 0 ||
      !Number.isInteger(maxDelayMs) || maxDelayMs < baseDelayMs || maxDelayMs > 60_000) {
    throw new TypeError('Invalid retry options');
  }
  if (attempts > 1 && idempotent !== true) throw new TypeError('Retry requires explicit idempotency');
  for (let attempt = 1; attempt <= attempts; attempt++) {
    signal?.throwIfAborted();
    try {
      const result = await operation({ attempt, signal });
      signal?.throwIfAborted();
      return result;
    } catch (error) {
      signal?.throwIfAborted();
      if (attempt === attempts || !shouldRetry(error, attempt)) throw error;
      const fraction = random();
      if (!Number.isFinite(fraction) || fraction < 0 || fraction >= 1) throw new RangeError('Random must return [0, 1)');
      const cap = Math.min(maxDelayMs, baseDelayMs * 2 ** (attempt - 1));
      await sleep(Math.floor(fraction * (cap + 1)), signal);
    }
  }
  throw new Error('Unreachable');
}
