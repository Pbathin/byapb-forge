// Explicit, pure tenant-aware authorization. Not an authentication system.
const rolePermissions = Object.freeze({
  viewer: Object.freeze(['read']),
  editor: Object.freeze(['read', 'write']),
  admin: Object.freeze(['read', 'write', 'delete']),
});
const knownActions = new Set(['read', 'write', 'delete']);
const validId = x => typeof x === 'string' && x.trim().length > 0 && x.length <= 128;
const validRole = x => typeof x === 'string' && Object.hasOwn(rolePermissions, x);

/**
 * @param {{id:string, tenantId:string, roles:string[]}|null} principal Authenticated server-side principal
 * @param {string} action
 * @param {{id:string, tenantId:string}} resource Resource loaded by trusted repository
 * @returns {{allowed:boolean, reason:string}}
 */
export function authorize(principal, action, resource) {
  if (!principal || !validId(principal.id) || !validId(principal.tenantId) ||
      !resource || !validId(resource.id) || !validId(resource.tenantId) ||
      !Array.isArray(principal.roles) || principal.roles.length === 0 ||
      !Array.from(principal.roles).every(validRole) || !knownActions.has(action)) {
    return { allowed: false, reason: 'invalid-context' };
  }
  if (principal.tenantId !== resource.tenantId) return { allowed: false, reason: 'tenant-mismatch' };
  if (!principal.roles.some(role => rolePermissions[role].includes(action))) {
    return { allowed: false, reason: 'permission-denied' };
  }
  return { allowed: true, reason: 'permitted' };
}

const sensitiveKey = key => /^(authorization|cookie|setcookie|password|passwd|secret|clientsecret|token|accesstoken|refreshtoken|idtoken|apikey|privatekey|sessionid|email|phone|ssn|creditcard)$/i.test(key.replace(/[^a-z0-9]/gi, ''));

/**
 * Bounded, non-mutating redaction for JSON-like metadata.
 * Use an explicit field allowlist at the call site; free text can still contain secrets.
 * Accessors are not invoked; unsupported objects are omitted.
 */
export function redact(value, { maxDepth = 8, maxItems = 100 } = {}) {
  if (!Number.isInteger(maxDepth) || maxDepth < 0 || maxDepth > 20 ||
      !Number.isInteger(maxItems) || maxItems < 1 || maxItems > 1000) throw new TypeError('Invalid redaction limits');
  const ancestors = new WeakSet();
  let remaining = maxItems;
  function visit(input, depth) {
    if (--remaining < 0) return '[TRUNCATED]';
    if (input === null || typeof input === 'boolean' || typeof input === 'string') return input;
    if (typeof input === 'number') return Number.isFinite(input) ? input : null;
    if (typeof input !== 'object') return '[OMITTED]';
    if (depth >= maxDepth) return '[TRUNCATED]';
    if (ancestors.has(input)) return '[CIRCULAR]';
    if (!Array.isArray(input) && ![Object.prototype, null].includes(Object.getPrototypeOf(input))) return '[OMITTED]';
    ancestors.add(input);
    try {
      if (Array.isArray(input)) {
        const result = [];
        for (let index = 0; index < Math.min(input.length, maxItems); index++) {
          if (remaining <= 0) { result.push('[TRUNCATED]'); break; }
          const descriptor = Object.getOwnPropertyDescriptor(input, String(index));
          result.push(descriptor && 'value' in descriptor ? visit(descriptor.value, depth + 1) : '[OMITTED]');
        }
        if (input.length > maxItems) result.push('[TRUNCATED]');
        return result;
      }
      const result = Object.create(null);
      for (const key of Object.keys(input)) {
        if (remaining <= 0) { result['[TRUNCATED]'] = true; break; }
        if (sensitiveKey(key)) { result[key] = '[REDACTED]'; remaining--; continue; }
        const descriptor = Object.getOwnPropertyDescriptor(input, key);
        result[key] = descriptor && 'value' in descriptor ? visit(descriptor.value, depth + 1) : '[OMITTED]';
      }
      return result;
    } finally { ancestors.delete(input); }
  }
  return visit(value, 0);
}
