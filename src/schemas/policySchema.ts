import { z } from 'zod';

export const accessPolicySchema = z.object({
  name: z.string().min(3, 'Policy name must be at least 3 characters'),
  description: z.string().min(5, 'Description is required'),
  effect: z.enum(['allow', 'deny', 'require_approval']),
  priority: z.coerce.number().min(1).max(999),
  serverPattern: z.string().min(1, 'Server pattern is required'),
  toolPattern: z.string().min(1, 'Tool pattern is required'),
  roles: z.array(z.enum(['administrator', 'developer', 'operator', 'viewer'])).min(1, 'Select at least one role'),
  operationTypes: z.array(z.enum(['read', 'write', 'destructive'])).min(1, 'Select at least one operation type'),
  riskLevels: z.array(z.enum(['low', 'medium', 'high', 'critical'])).min(1, 'Select at least one risk level'),
});

export type AccessPolicyFormValues = z.infer<typeof accessPolicySchema>;
