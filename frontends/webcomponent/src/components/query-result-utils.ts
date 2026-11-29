/** CSV export uses the full result set, independently of table pagination. */
export function buildResultCsv(rows: Record<string, unknown>[], columns: string[]): string {
  const cell = (value: unknown): string => {
    const text = value == null ? '' : String(value);
    return /[",\r\n]/.test(text) ? `"${text.replace(/"/g, '""')}"` : text;
  };
  return '\uFEFF' + [
    columns.map(cell).join(','),
    ...rows.map(row => columns.map(column => cell(row[column])).join(',')),
  ].join('\r\n');
}

export function formatQueryDuration(value: unknown): string {
  if (typeof value !== 'number' || !Number.isFinite(value) || value < 0) return '—';
  return value < 1000 ? `${value.toFixed(1)} ms` : `${(value / 1000).toFixed(2)} s`;
}
