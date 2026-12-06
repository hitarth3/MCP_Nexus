import { z } from 'zod';

export const profileSettingsSchema = z.object({
  name: z.string().min(2),
  email: z.string().email(),
  department: z.string().min(2),
  timezone: z.string().min(2),
});

export const organizationSettingsSchema = z.object({
  organizationName: z.string().min(2),
  workspaceName: z.string().min(2),
  defaultProtocolVersion: z.string().min(1),
  enforceApprovalForWrites: z.boolean(),
  auditRetentionDays: z.coerce.number().min(7).max(3650),
});

export type ProfileSettingsValues = z.infer<typeof profileSettingsSchema>;
export type OrganizationSettingsValues = z.infer<typeof organizationSettingsSchema>;
