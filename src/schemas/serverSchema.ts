import { z } from 'zod';

export const serverFormSchema = z
  .object({
    name: z.string().min(2, 'Server name must be at least 2 characters').max(64),
    namespace: z
      .string()
      .min(2, 'Namespace is required')
      .regex(/^[a-z0-9-]+$/, 'Lowercase letters, numbers, and hyphens only'),
    description: z.string().min(4, 'Provide a brief description').max(240),
    transport: z.enum(['stdio', 'streamable_http']),
    protocolVersion: z.string().min(1, 'Protocol version is required'),
    ownerTeam: z.string().min(2, 'Owner team is required'),
    tagsInput: z.string().optional(),
    // STDIO fields
    command: z.string().optional(),
    argsInput: z.string().optional(),
    envRefsInput: z.string().optional(),
    cwd: z.string().optional(),
    // Streamable HTTP fields
    endpointUrl: z.string().optional(),
    authType: z.enum(['none', 'bearer', 'api_key', 'oauth2_client', 'mtls']).optional(),
    credentialRef: z.string().optional(),
    timeoutMs: z.coerce.number().min(500).max(120000).optional(),
    // Per-user OAuth fields
    authMode: z.enum(['server_credentials', 'per_user_oauth']).optional(),
    authProvider: z.enum(['google', 'atlassian']).optional(),
    oauthScopesInput: z.string().optional(),
  })
  .superRefine((data, ctx) => {
    if (data.transport === 'stdio') {
      if (!data.command || data.command.trim().length === 0) {
        ctx.addIssue({
          code: z.ZodIssueCode.custom,
          message: 'Executable command is required for STDIO transport',
          path: ['command'],
        });
      }
    } else {
      if (!data.endpointUrl || !/^https?:\/\/.+/.test(data.endpointUrl.trim())) {
        ctx.addIssue({
          code: z.ZodIssueCode.custom,
          message: 'Valid http(s) endpoint URL is required for Streamable HTTP transport',
          path: ['endpointUrl'],
        });
      }
      if (data.authType && data.authType !== 'none' && (!data.credentialRef || !data.credentialRef.trim())) {
        ctx.addIssue({
          code: z.ZodIssueCode.custom,
          message: 'Credential reference (e.g. vault://... or env:...) is required for authenticated HTTP',
          path: ['credentialRef'],
        });
      }
    }
  });

export type ServerFormValues = z.infer<typeof serverFormSchema>;
