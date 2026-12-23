const inr = new Intl.NumberFormat('en-IN', { style: 'currency', currency: 'INR', maximumFractionDigits: 0 });
const compact = new Intl.NumberFormat('en-IN', { notation: 'compact', maximumFractionDigits: 1 });

export const formatINR = value => value == null ? '—' : inr.format(value);
export const formatCompactINR = value => value == null ? '—' : '₹' + compact.format(value);
export const formatPercent = value => value == null ? '—' : `${value}%`;

export function downloadText(name, content, type = 'text/csv;charset=utf-8') {
  const url = URL.createObjectURL(new Blob([content], { type }));
  const link = document.createElement('a');
  link.href = url;
  link.download = name;
  link.click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}

export const templateCsv = (name, rows) => downloadText(name, rows.map(row => row.join(',')).join('\r\n') + '\r\n');

export const SPREADSHEET_ACCEPT = '.csv,.xlsx,text/csv,application/vnd.openxmlformats-officedocument.spreadsheetml.sheet';
