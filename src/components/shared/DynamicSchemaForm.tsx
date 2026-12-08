import { useEffect, useState } from 'react';
import { Code2, SlidersHorizontal } from 'lucide-react';
import { JsonSchema } from '@/types';
import { buildDefaultValuesFromSchema, isComplexSchema } from '@/utils/schemaForm';
import { Button } from '@/components/ui/button';
import { Input } from '@/components/ui/input';
import { Label } from '@/components/ui/label';
import { Switch } from '@/components/ui/switch';
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from '@/components/ui/select';
import { Textarea } from '@/components/ui/textarea';
import { JsonEditor } from './JsonEditor';

interface DynamicSchemaFormProps {
  schema?: JsonSchema;
  value: Record<string, unknown>;
  onChange: (value: Record<string, unknown>) => void;
}

export function DynamicSchemaForm({ schema, value, onChange }: DynamicSchemaFormProps) {
  const complex = isComplexSchema(schema);
  const [useRawJson, setUseRawJson] = useState(complex);
  const [jsonText, setJsonText] = useState(() => JSON.stringify(value, null, 2));
  const [jsonError, setJsonError] = useState<string | null>(null);

  useEffect(() => {
    setUseRawJson(isComplexSchema(schema));
  }, [schema]);

  useEffect(() => {
    setJsonText(JSON.stringify(value, null, 2));
    setJsonError(null);
  }, [value]);

  const properties = schema?.properties ?? {};
  const required = schema?.required ?? [];

  const handleFieldChange = (key: string, nextVal: unknown) => {
    const updated = { ...value, [key]: nextVal };
    onChange(updated);
  };

  const handleJsonChange = (raw: string) => {
    setJsonText(raw);
    try {
      const parsed = JSON.parse(raw) as Record<string, unknown>;
      setJsonError(null);
      onChange(parsed);
    } catch {
      setJsonError('Invalid JSON syntax');
    }
  };

  const handleResetDefaults = () => {
    const defaults = buildDefaultValuesFromSchema(schema);
    onChange(defaults);
  };

  return (
    <div className="space-y-3">
      <div className="flex items-center justify-between">
        <span className="text-[11px] font-medium uppercase tracking-wider text-muted-foreground">
          {useRawJson ? 'JSON Parameter Editor' : 'Schema Form'}
        </span>
        <div className="flex items-center gap-1.5">
          <Button type="button" variant="ghost" size="sm" onClick={handleResetDefaults}>
            Reset defaults
          </Button>
          <Button type="button" variant="outline" size="sm" onClick={() => setUseRawJson((v) => !v)}>
            {useRawJson ? (
              <>
                <SlidersHorizontal className="h-3.5 w-3.5" />
                Form View
              </>
            ) : (
              <>
                <Code2 className="h-3.5 w-3.5" />
                JSON Fallback
              </>
            )}
          </Button>
        </div>
      </div>

      {useRawJson ? (
        <div className="space-y-1.5">
          <JsonEditor value={jsonText} onChange={handleJsonChange} height={220} ariaLabel="Tool parameters JSON" />
          {jsonError && <p className="text-xs text-rose-400">{jsonError}</p>}
        </div>
      ) : Object.keys(properties).length === 0 ? (
        <p className="rounded-md border border-dashed border-border p-3 text-xs text-muted-foreground">
          This tool requires no input parameters.
        </p>
      ) : (
        <div className="space-y-3">
          {Object.entries(properties).map(([key, prop]) => {
            const isReq = required.includes(key);
            const currentVal = value[key];

            if (prop.type === 'boolean') {
              return (
                <div key={key} className="flex items-center justify-between rounded-md border border-border bg-secondary/20 px-3 py-2">
                  <div>
                    <Label htmlFor={`field-${key}`}>
                      {key} {isReq && <span className="text-rose-400">*</span>}
                    </Label>
                    {prop.description && <p className="text-[11px] text-muted-foreground">{prop.description}</p>}
                  </div>
                  <Switch
                    id={`field-${key}`}
                    checked={Boolean(currentVal)}
                    onCheckedChange={(checked) => handleFieldChange(key, checked)}
                  />
                </div>
              );
            }

            if (prop.enum && prop.enum.length > 0) {
              return (
                <div key={key} className="space-y-1">
                  <Label htmlFor={`field-${key}`}>
                    {key} {isReq && <span className="text-rose-400">*</span>}
                  </Label>
                  <Select value={String(currentVal ?? prop.enum[0])} onValueChange={(v) => handleFieldChange(key, v)}>
                    <SelectTrigger id={`field-${key}`}>
                      <SelectValue />
                    </SelectTrigger>
                    <SelectContent>
                      {prop.enum.map((opt) => (
                        <SelectItem key={opt} value={opt}>
                          {opt}
                        </SelectItem>
                      ))}
                    </SelectContent>
                  </Select>
                  {prop.description && <p className="text-[11px] text-muted-foreground">{prop.description}</p>}
                </div>
              );
            }

            if (prop.type === 'number' || prop.type === 'integer') {
              return (
                <div key={key} className="space-y-1">
                  <Label htmlFor={`field-${key}`}>
                    {key} {isReq && <span className="text-rose-400">*</span>}
                  </Label>
                  <Input
                    id={`field-${key}`}
                    type="number"
                    value={currentVal === undefined ? '' : Number(currentVal)}
                    min={prop.minimum}
                    max={prop.maximum}
                    onChange={(e) => handleFieldChange(key, e.target.value === '' ? '' : Number(e.target.value))}
                  />
                  {prop.description && <p className="text-[11px] text-muted-foreground">{prop.description}</p>}
                </div>
              );
            }

            if (prop.type === 'array') {
              return (
                <div key={key} className="space-y-1">
                  <Label htmlFor={`field-${key}`}>
                    {key} (comma-separated) {isReq && <span className="text-rose-400">*</span>}
                  </Label>
                  <Input
                    id={`field-${key}`}
                    value={Array.isArray(currentVal) ? currentVal.join(', ') : String(currentVal ?? '')}
                    onChange={(e) =>
                      handleFieldChange(
                        key,
                        e.target.value
                          .split(',')
                          .map((s) => s.trim())
                          .filter(Boolean),
                      )
                    }
                  />
                  {prop.description && <p className="text-[11px] text-muted-foreground">{prop.description}</p>}
                </div>
              );
            }

            const isLong = key.includes('sql') || key.includes('content') || key.includes('body');
            return (
              <div key={key} className="space-y-1">
                <Label htmlFor={`field-${key}`}>
                  {key} {isReq && <span className="text-rose-400">*</span>}
                </Label>
                {isLong ? (
                  <Textarea
                    id={`field-${key}`}
                    value={String(currentVal ?? '')}
                    onChange={(e) => handleFieldChange(key, e.target.value)}
                    className="font-mono"
                  />
                ) : (
                  <Input
                    id={`field-${key}`}
                    value={String(currentVal ?? '')}
                    onChange={(e) => handleFieldChange(key, e.target.value)}
                  />
                )}
                {prop.description && <p className="text-[11px] text-muted-foreground">{prop.description}</p>}
              </div>
            );
          })}
        </div>
      )}
    </div>
  );
}
