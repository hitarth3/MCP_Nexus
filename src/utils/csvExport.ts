export function exportToCsv<T extends object>(
  rows: T[],
  filename: string,
  columns?: Array<{ key: keyof T; header: string }>,
): void {
  if (rows.length === 0) return;

  const cols =
    columns ??
    (Object.keys(rows[0]) as Array<keyof T>).map((k) => ({
      key: k,
      header: String(k),
    }));

  const escapeCell = (val: unknown): string => {
    const raw = typeof val === 'object' && val !== null ? JSON.stringify(val) : String(val ?? '');
    if (/[",\n\r]/.test(raw)) {
      return `"${raw.replace(/"/g, '""')}"`;
    }
    return raw;
  };

  const headerLine = cols.map((c) => escapeCell(c.header)).join(',');
  const dataLines = rows.map((row) => cols.map((c) => escapeCell(row[c.key])).join(','));
  const csv = [headerLine, ...dataLines].join('\n');

  const blob = new Blob([csv], { type: 'text/csv;charset=utf-8;' });
  const url = URL.createObjectURL(blob);
  const anchor = document.createElement('a');
  anchor.href = url;
  anchor.download = filename;
  document.body.appendChild(anchor);
  anchor.click();
  document.body.removeChild(anchor);
  URL.revokeObjectURL(url);
}
