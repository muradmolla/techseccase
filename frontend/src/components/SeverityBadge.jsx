const STYLES = {
  ERROR:      'bg-red-100    text-red-700    border-red-200',
  WARN:       'bg-amber-100  text-amber-700  border-amber-200',
  INFO:       'bg-sky-100    text-sky-700    border-sky-200',
  ok:         'bg-emerald-100 text-emerald-700 border-emerald-200',
  no_changes: 'bg-slate-100  text-slate-600  border-slate-200',
  error:      'bg-red-100    text-red-700    border-red-200',
  running:    'bg-blue-100   text-blue-700   border-blue-200',
};

export default function SeverityBadge({ value }) {
  const cls = STYLES[value] ?? 'bg-slate-100 text-slate-600 border-slate-200';
  return (
    <span className={`inline-flex items-center px-2 py-0.5 rounded border text-xs font-medium ${cls}`}>
      {value}
    </span>
  );
}
