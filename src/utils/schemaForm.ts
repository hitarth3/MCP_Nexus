import { JsonSchema, JsonSchemaProperty } from '@/types';

export function buildDefaultValuesFromSchema(schema?: JsonSchema): Record<string, unknown> {
  if (!schema || !schema.properties) return {};
  const result: Record<string, unknown> = {};

  for (const [key, prop] of Object.entries(schema.properties)) {
    if (prop.default !== undefined) {
      result[key] = prop.default;
      continue;
    }
    if (prop.enum && prop.enum.length > 0) {
      result[key] = prop.enum[0];
      continue;
    }
    switch (prop.type) {
      case 'boolean':
        result[key] = false;
        break;
      case 'number':
      case 'integer':
        result[key] = prop.minimum ?? 0;
        break;
      case 'array':
        result[key] = [];
        break;
      case 'object':
        result[key] = {};
        break;
      default:
        result[key] = '';
    }
  }
  return result;
}

export function isComplexSchema(schema?: JsonSchema): boolean {
  if (!schema || !schema.properties) return false;
  const entries = Object.values(schema.properties);
  if (entries.length > 8) return true;
  return entries.some((prop: JsonSchemaProperty) => prop.type === 'object' || (prop.type === 'array' && prop.items?.type === 'object'));
}

export function validatePayloadAgainstSchema(
  payload: Record<string, unknown>,
  schema?: JsonSchema,
): string[] {
  if (!schema) return [];
  const errors: string[] = [];
  const required = schema.required ?? [];

  for (const field of required) {
    const val = payload[field];
    if (val === undefined || val === null || val === '') {
      errors.push(`Missing required parameter: "${field}"`);
    }
  }

  for (const [key, prop] of Object.entries(schema.properties ?? {})) {
    const val = payload[key];
    if (val === undefined || val === null || val === '') continue;
    if ((prop.type === 'number' || prop.type === 'integer') && typeof val !== 'number') {
      errors.push(`"${key}" must be a number`);
    }
    if (prop.type === 'boolean' && typeof val !== 'boolean') {
      errors.push(`"${key}" must be a boolean`);
    }
    if (prop.enum && !prop.enum.includes(String(val))) {
      errors.push(`"${key}" must be one of: ${prop.enum.join(', ')}`);
    }
  }

  return errors;
}
