import { useCallback, useEffect, useState } from 'react';
import {
  BarChart, Bar, XAxis, YAxis, Tooltip, ResponsiveContainer, Cell,
} from 'recharts';
import { useAuth } from '../context/AuthContext.jsx';
import API from '../api/client.js';
import LoadingSpinner from '../components/LoadingSpinner.jsx';
import Alert from '../components/Alert.jsx';

export default function ProfilingPage() {
  const { token, tenantId } = useAuth();
  const [loanType, setLoanType] = useState('RETAIL');
  const [tab, setTab] = useState('loans');
  const [data, setData] = useState(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState('');

  const load = useCallback(async () => {
    setLoading(true);
    setError('');
    try {
      const resp = await API.getProfiling(token, tenantId, loanType);
      setData(resp);
    } catch (err) {
      setError(err.message || 'No profiling data');
      setData(null);
    } finally {
      setLoading(false);
    }
  }, [token, tenantId, loanType]);

  useEffect(() => { load(); }, [load]);

  const fields = data ? Object.entries(data[tab] ?? {}) : [];

  return (
    <div className="p-8">
      <div className="mb-6">
        <h1 className="text-2xl font-bold text-slate-900">Profiling</h1>
        <p className="text-slate-500 mt-1 text-sm">Statistical analysis of the latest warehouse snapshot.</p>
      </div>

      {/* Controls */}
      <div className="flex items-center gap-3 mb-5">
        <select
          value={loanType}
          onChange={e => setLoanType(e.target.value)}
          className="border border-slate-200 rounded-lg px-3 py-2 text-sm focus:outline-none focus:ring-2 focus:ring-indigo-500 bg-white"
        >
          <option value="RETAIL">Retail</option>
          <option value="COMMERCIAL">Commercial</option>
        </select>
      </div>

      {loading && <div className="flex justify-center py-16"><LoadingSpinner size="lg" /></div>}
      {error && !loading && <Alert type="info">{error}</Alert>}

      {data && !loading && (
        <>
          {/* Summary cards */}
          <div className="grid grid-cols-4 gap-4 mb-6">
            <SummaryCard label="Synced at"   value={data.synced_at ? new Date(data.synced_at).toLocaleString() : '—'} />
            <SummaryCard label="Loans"       value={data.loan_count?.toLocaleString() ?? '—'} />
            <SummaryCard label="Payments"    value={data.payment_count?.toLocaleString() ?? '—'} />
            <SummaryCard label="Warnings"    value={data.warning_count ?? 0} warn={data.warning_count > 0} />
          </div>

          {/* Tabs */}
          <div className="flex gap-1 mb-5 bg-slate-100 p-1 rounded-lg w-fit">
            {['loans', 'payments'].map(t => (
              <button
                key={t}
                onClick={() => setTab(t)}
                className={`px-4 py-1.5 rounded-md text-sm font-medium capitalize transition-colors ${
                  tab === t ? 'bg-white shadow-sm text-slate-900' : 'text-slate-500 hover:text-slate-700'
                }`}
              >
                {t} fields
              </button>
            ))}
          </div>

          {fields.length === 0 ? (
            <Alert type="info">No profiling stats available for {tab}. Run a sync first.</Alert>
          ) : (
            <div className="grid grid-cols-1 md:grid-cols-2 xl:grid-cols-3 gap-4">
              {fields.map(([name, stats]) => (
                <FieldCard key={name} name={name} stats={stats} />
              ))}
            </div>
          )}
        </>
      )}
    </div>
  );
}

function SummaryCard({ label, value, warn }) {
  return (
    <div className="bg-white rounded-xl border border-slate-200 p-4">
      <p className="text-xs text-slate-500 uppercase tracking-wide mb-1">{label}</p>
      <p className={`text-lg font-bold ${warn ? 'text-amber-600' : 'text-slate-900'}`}>{value}</p>
    </div>
  );
}

function NullBar({ ratio }) {
  const pct = ((ratio ?? 0) * 100).toFixed(1);
  const color = ratio > 0.2 ? 'bg-red-400' : ratio > 0.05 ? 'bg-amber-400' : 'bg-emerald-400';
  return (
    <div className="mb-3">
      <div className="flex justify-between text-xs text-slate-400 mb-1">
        <span>Null ratio</span>
        <span>{pct}%</span>
      </div>
      <div className="h-1.5 bg-slate-100 rounded-full overflow-hidden">
        <div className={`h-full ${color} rounded-full`} style={{ width: `${pct}%` }} />
      </div>
    </div>
  );
}

function FieldCard({ name, stats }) {
  const badge =
    stats.type === 'numeric'
      ? 'bg-blue-100 text-blue-700'
      : 'bg-violet-100 text-violet-700';

  return (
    <div className="bg-white rounded-xl border border-slate-200 p-4 flex flex-col">
      <div className="flex items-start justify-between mb-2 gap-2">
        <h3 className="text-sm font-semibold text-slate-800 break-all leading-tight">{name}</h3>
        <span className={`shrink-0 text-xs px-1.5 py-0.5 rounded font-medium ${badge}`}>
          {stats.type}
        </span>
      </div>

      <NullBar ratio={stats.null_ratio} />

      {stats.type === 'numeric' ? (
        <NumericBody stats={stats} />
      ) : (
        <CategoricalBody stats={stats} />
      )}
    </div>
  );
}

function NumericBody({ stats }) {
  function fmt(v) {
    if (v == null) return '—';
    const n = parseFloat(v);
    return isNaN(n) ? v : n.toLocaleString(undefined, { maximumFractionDigits: 4 });
  }
  return (
    <div className="grid grid-cols-2 gap-2 text-xs mt-auto">
      {[
        ['Min', fmt(stats.min)],
        ['Max', fmt(stats.max)],
        ['Avg', fmt(stats.avg)],
        ['Std dev', fmt(stats.stddev)],
      ].map(([label, val]) => (
        <div key={label} className="bg-slate-50 rounded-lg p-2">
          <p className="text-slate-400 mb-0.5">{label}</p>
          <p className="font-mono font-semibold text-slate-700 truncate">{val}</p>
        </div>
      ))}
      <div className="col-span-2 bg-slate-50 rounded-lg p-2">
        <p className="text-slate-400 mb-0.5">Count (non-null)</p>
        <p className="font-mono font-semibold text-slate-700">{stats.count?.toLocaleString()}</p>
      </div>
    </div>
  );
}

function CategoricalBody({ stats }) {
  const topValues = (stats.top_values ?? []).slice(0, 5);
  const maxCount = topValues[0]?.count ?? 1;

  return (
    <div className="mt-auto">
      <p className="text-xs text-slate-400 mb-2">
        {stats.unique_count?.toLocaleString()} unique values
      </p>

      {topValues.length > 0 ? (
        <ResponsiveContainer width="100%" height={topValues.length * 24 + 12}>
          <BarChart
            data={topValues}
            layout="vertical"
            margin={{ top: 0, right: 8, bottom: 0, left: 0 }}
          >
            <XAxis type="number" hide domain={[0, maxCount]} />
            <YAxis
              type="category"
              dataKey="value"
              tick={{ fontSize: 11, fill: '#64748b' }}
              width={80}
              tickLine={false}
              axisLine={false}
            />
            <Tooltip
              formatter={(v) => [v.toLocaleString(), 'count']}
              contentStyle={{ fontSize: 12, borderRadius: 8 }}
            />
            <Bar dataKey="count" radius={[0, 4, 4, 0]} maxBarSize={18}>
              {topValues.map((_, i) => (
                <Cell key={i} fill={i === 0 ? '#6366f1' : '#c7d2fe'} />
              ))}
            </Bar>
          </BarChart>
        </ResponsiveContainer>
      ) : (
        <p className="text-xs text-slate-400 italic">No values</p>
      )}

      {stats.most_frequent && (
        <p className="text-xs text-slate-500 mt-2">
          Most frequent: <span className="font-semibold text-slate-700">{stats.most_frequent}</span>
        </p>
      )}
    </div>
  );
}
