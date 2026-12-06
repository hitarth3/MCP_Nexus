export const LIFECYCLE_INIT_PROTOCOLS = ['2024-11-05', '2025-03-26', '2025-06-18', '2025-11-25'] as const;

export function supportsLifecycleInitialize(protocolVersion: string): boolean {
  return (LIFECYCLE_INIT_PROTOCOLS as readonly string[]).includes(protocolVersion);
}

export function buildJsonRpcRequest(
  method: string,
  params: Record<string, unknown>,
  requestId: string | number,
): Record<string, unknown> {
  return {
    jsonrpc: '2.0',
    id: requestId,
    method,
    params,
  };
}
