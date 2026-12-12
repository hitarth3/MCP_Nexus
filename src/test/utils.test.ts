import { describe, expect, it } from 'vitest';
import { buildDefaultValuesFromSchema, isComplexSchema, validatePayloadAgainstSchema } from '@/utils/schemaForm';
import { supportsLifecycleInitialize } from '@/utils/jsonRpc';
import { hasPermission } from '@/utils/rbac';
import { serverFormSchema } from '@/schemas/serverSchema';

describe('Schema & Protocol Utilities', () => {
  it('builds default values and validates required JSON Schema fields', () => {
    const schema = {
      type: 'object' as const,
      properties: {
        sql: { type: 'string', default: 'SELECT 1;' },
        limit: { type: 'integer', default: 25 },
        explain: { type: 'boolean' },
      },
      required: ['sql'],
    };

    const defaults = buildDefaultValuesFromSchema(schema);
    expect(defaults).toEqual({ sql: 'SELECT 1;', limit: 25, explain: false });
    expect(validatePayloadAgainstSchema(defaults, schema)).toEqual([]);
    expect(validatePayloadAgainstSchema({ sql: '' }, schema)).toHaveLength(1);
    expect(isComplexSchema(schema)).toBe(false);
  });

  it('detects lifecycle initialize support only for applicable protocol versions', () => {
    expect(supportsLifecycleInitialize('2025-06-18')).toBe(true);
    expect(supportsLifecycleInitialize('2025-03-26')).toBe(true);
    expect(supportsLifecycleInitialize('2024-11-05')).toBe(true);
    expect(supportsLifecycleInitialize('2024-10-07')).toBe(false);
  });

  it('enforces UX-only RBAC permission map accurately', () => {
    expect(hasPermission('administrator', 'servers:delete')).toBe(true);
    expect(hasPermission('developer', 'tools:execute_write')).toBe(true);
    expect(hasPermission('viewer', 'tools:execute_write')).toBe(false);
    expect(hasPermission('viewer', 'servers:read')).toBe(true);
  });

  it('validates STDIO and Streamable HTTP server forms', () => {
    const stdioResult = serverFormSchema.safeParse({
      name: 'Test Server',
      namespace: 'test-srv',
      description: 'Mock test server',
      transport: 'stdio',
      protocolVersion: '2025-03-26',
      ownerTeam: 'Platform',
      command: '',
    });
    expect(stdioResult.success).toBe(false);

    const httpResult = serverFormSchema.safeParse({
      name: 'HTTP Server',
      namespace: 'http-srv',
      description: 'Streamable HTTP server',
      transport: 'streamable_http',
      protocolVersion: '2025-06-18',
      ownerTeam: 'Platform',
      endpointUrl: 'https://mcp.internal/v1',
      authType: 'bearer',
      credentialRef: 'vault://mcp/token',
      timeoutMs: 10000,
    });
    expect(httpResult.success).toBe(true);
  });
});
