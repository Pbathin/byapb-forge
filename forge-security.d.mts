export type Role = 'viewer' | 'editor' | 'admin';
export type Action = 'read' | 'write' | 'delete';
export interface Principal { id: string; tenantId: string; roles: Role[] }
export interface Resource { id: string; tenantId: string }
export interface Decision { allowed: boolean; reason: string }
export function authorize(principal: Principal | null, action: Action, resource: Resource): Decision;
export function redact(value: unknown, options?: { maxDepth?: number; maxItems?: number }): unknown;
