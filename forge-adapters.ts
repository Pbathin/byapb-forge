/**
 * Framework adapters using standard Fetch Request/Response and an Express-style
 * middleware signature. No framework dependencies. Trusted authentication and
 * tenant-scoped resource loading are supplied by the application.
 */
import { authorize } from './forge-security.mjs';
import type { Action, Principal, Resource } from './forge-security.mjs';

export interface PolicyDependencies<TRequest> {
  authenticate(request: TRequest): Promise<Principal | null>;
  loadResource(request: TRequest, principal: Principal): Promise<Resource | null>;
  action: Action;
}
type PolicyResult = { ok: true; principal: Principal; resource: Resource } |
  { ok: false; status: 401 | 403 | 500 };

export async function policyGate<TRequest>(request: TRequest, deps: PolicyDependencies<TRequest>): Promise<PolicyResult> {
  try {
    const principal = await deps.authenticate(request);
    if (!principal) return { ok: false, status: 401 };
    const resource = await deps.loadResource(request, principal);
    if (!resource || !authorize(principal, deps.action, resource).allowed) return { ok: false, status: 403 };
    return { ok: true, principal, resource };
  } catch {
    // Never leak internal errors, database details or resource existence.
    return { ok: false, status: 500 };
  }
}

function errorName(status: number): string {
  return status === 401 ? 'unauthenticated' : status === 403 ? 'forbidden' : 'internal_error';
}

/** Next.js App Router and other Fetch-compatible handlers. */
export function withPolicy(
  deps: PolicyDependencies<Request>,
  handle: (request: Request, principal: Principal, resource: Resource) => Promise<Response>,
): (request: Request) => Promise<Response> {
  return async request => {
    const decision = await policyGate(request, deps);
    if (!decision.ok) {
      return Response.json({ error: errorName(decision.status) }, { status: decision.status, headers: { 'Cache-Control': 'no-store' } });
    }
    try {
      const response = await handle(request, decision.principal, decision.resource);
      // Avoid caching a protected response across principals.
      const headers = new Headers(response.headers);
      headers.set('Cache-Control', 'no-store');
      return new Response(response.body, { status: response.status, statusText: response.statusText, headers });
    } catch {
      return Response.json({ error: 'internal_error' }, { status: 500, headers: { 'Cache-Control': 'no-store' } });
    }
  };
}

export interface ExpressLikeResponse {
  status(code: number): ExpressLikeResponse;
  json(body: unknown): unknown;
  setHeader(name: string, value: string): unknown;
  locals: Record<string, unknown>;
}

/** Structural Express-compatible middleware. Reuse validated context only. */
export function policyMiddleware<TRequest>(deps: PolicyDependencies<TRequest>) {
  return async (request: TRequest, response: ExpressLikeResponse, next: () => void): Promise<void> => {
    response.setHeader('Cache-Control', 'no-store');
    const decision = await policyGate(request, deps);
    if (!decision.ok) {
      response.status(decision.status).json({ error: errorName(decision.status) });
      return;
    }
    response.locals.forgePrincipal = decision.principal;
    response.locals.forgeResource = decision.resource;
    next();
  };
}
