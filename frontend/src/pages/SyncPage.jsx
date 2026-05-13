import { useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import { ArrowPathIcon, ClockIcon, XMarkIcon } from '@heroicons/react/24/outline';
import { useAuth } from '../context/AuthContext.jsx';
import API from '../api/client.js';
import Alert from '../components/Alert.jsx';
import LoadingSpinner from '../components/LoadingSpinner.jsx';
import SeverityBadge from '../components/SeverityBadge.jsx';

export default function SyncPage() {
  const { token, tenantId } = useAuth();
  const [loanType, setLoanType] = useState('RETAIL');
  const [syncing, setSyncing] = useState(false);
  const [syncResult, setSyncResult] = useState(null);
  const [syncError, setSyncError] = useState('');
  const [history, setHistory] = useState([]);
  const [loadingHistory, setLoadingHistory] = useState(true);
  const [timingJob, setTimingJob] = useState(null);

  useEffect(() => {
    loadHistory();
  }, []);

  async function loadHistory() {
    setLoadingHistory(true);
    try {
      const data = await API.getAudit(token, tenantId);
      setHistory(data);
    } catch {
      // non-fatal
    } finally {
      setLoadingHistory(false);
    }
  }

  async function handleSync(e) {
    e.preventDefault();
    setSyncing(true);
    setSyncResult(null);
    setSyncError('');
    try {
      const data = await API.sync(token, tenantId, loanType);
      setSyncResult(data);
      loadHistory();
    } catch (err) {
      setSyncError(err.message || 'Sync failed');
    } finally {
      setSyncing(false);
    }
  }

  function fmtDate(iso) {
    if (!iso) return '—';
    return new Date(iso).toLocaleString();
  }

  return (
    <div className="p-8 max-w-4xl">
      <div className="mb-6">
        <h1 className="text-2xl font-bold text-slate-900">Sync</h1>
        <p className="text-slate-500 mt-1 text-sm">Pull latest data from your bank and update the warehouse.</p>
      </div>

      {/* Trigger form */}
      <div className="bg-white rounded-xl border border-slate-200 p-6 mb-6">
        <h2 className="text-base font-semibold text-slate-900 mb-4">Trigger sync</h2>
        <form onSubmit={handleSync} className="flex items-end gap-4">
          <div>
            <label className="block text-sm font-medium text-slate-700 mb-1.5">Tenant</label>
            <div className="border border-slate-200 rounded-lg px-3 py-2.5 text-sm bg-slate-50 font-mono text-slate-600">
              {tenantId}
            </div>
          </div>
          <div>
            <label className="block text-sm font-medium text-slate-700 mb-1.5">Loan type</label>
            <select
              value={loanType}
              onChange={e => setLoanType(e.target.value)}
              className="border border-slate-200 rounded-lg px-3 py-2.5 text-sm focus:outline-none focus:ring-2 focus:ring-indigo-500"
            >
              <option value="RETAIL">Retail</option>
              <option value="COMMERCIAL">Commercial</option>
            </select>
          </div>
          <button
            type="submit"
            disabled={syncing}
            className="bg-indigo-600 hover:bg-indigo-700 disabled:opacity-50 text-white px-5 py-2.5 rounded-lg text-sm font-medium flex items-center gap-2 transition-colors"
          >
            {syncing
              ? <><LoadingSpinner size="sm" /> Syncing…</>
              : <><ArrowPathIcon className="w-4 h-4" /> Sync Now</>
            }
          </button>
        </form>
      </div>

      {/* Sync result */}
      {syncError && (
        <Alert type="error" title="Sync failed" className="mb-6">{syncError}</Alert>
      )}

      {syncResult && !syncError && (() => {
        const s = syncResult.status;
        if (s === 'no_changes') {
          return <Alert type="info" title="Already up to date" className="mb-6">snapshot_id unchanged — no new data.</Alert>;
        }
        if (s === 'ok') {
          return (
            <div className="bg-emerald-50 border border-emerald-200 rounded-xl p-5 mb-6">
              <p className="text-emerald-800 font-semibold mb-3">Sync complete</p>
              <div className="grid grid-cols-3 gap-4 text-sm">
                <Stat label="Loans ingested" value={syncResult.loan_count?.toLocaleString() ?? '—'} />
                <Stat label="Payments ingested" value={syncResult.payment_count?.toLocaleString() ?? '—'} />
                <Stat label="Warnings" value={syncResult.warning_count ?? 0} warn={syncResult.warning_count > 0} />
              </div>
              {syncResult.warning_count > 0 && (
                <p className="mt-3 text-xs text-emerald-700">
                  <Link to="/validation" className="underline font-medium">View validation events →</Link>
                </p>
              )}
              <p className="mt-3 text-xs font-mono text-emerald-600">
                snapshot_id: {syncResult.snapshot_id}
              </p>
            </div>
          );
        }
        return <Alert type="warning" title="Sync ended" className="mb-6">Status: {s}</Alert>;
      })()}

      {/* History table */}
      <div className="bg-white rounded-xl border border-slate-200">
        <div className="px-6 py-4 border-b border-slate-100 flex items-center justify-between">
          <h2 className="text-base font-semibold text-slate-900">Sync history</h2>
          <button
            onClick={loadHistory}
            className="text-xs text-slate-500 hover:text-slate-700 flex items-center gap-1"
          >
            <ArrowPathIcon className="w-3.5 h-3.5" /> Refresh
          </button>
        </div>

        {loadingHistory ? (
          <div className="flex justify-center py-12"><LoadingSpinner /></div>
        ) : history.length === 0 ? (
          <p className="text-center py-12 text-slate-400 text-sm">No syncs yet.</p>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-sm">
              <thead>
                <tr className="bg-slate-50 text-left">
                  {['Type', 'Status', 'Loans', 'Payments', 'Warnings', 'Time', ''].map(h => (
                    <th key={h} className="px-4 py-3 text-xs font-semibold text-slate-500 uppercase tracking-wide">{h}</th>
                  ))}
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {history.map(row => (
                  <tr key={row.job_id} className="hover:bg-slate-50 transition-colors">
                    <td className="px-4 py-3 font-mono text-xs">{row.loan_type}</td>
                    <td className="px-4 py-3"><SeverityBadge value={row.status} /></td>
                    <td className="px-4 py-3 tabular-nums">{row.loan_count?.toLocaleString() ?? '—'}</td>
                    <td className="px-4 py-3 tabular-nums">{row.payment_count?.toLocaleString() ?? '—'}</td>
                    <td className="px-4 py-3 tabular-nums">
                      {row.warning_count > 0
                        ? <span className="text-amber-600 font-medium">{row.warning_count}</span>
                        : <span className="text-slate-400">0</span>
                      }
                    </td>
                    <td className="px-4 py-3 text-slate-500 text-xs">{fmtDate(row.created_at)}</td>
                    <td className="px-4 py-3 flex items-center gap-3">
                      {row.warning_count > 0 && (
                        <Link to="/validation" className="text-xs text-indigo-600 hover:underline">
                          View events
                        </Link>
                      )}
                      {row.sync_timing && Object.keys(row.sync_timing).length > 0 && (
                        <button
                          onClick={() => setTimingJob(row)}
                          className="flex items-center gap-1 text-xs text-slate-500 hover:text-indigo-600 transition-colors"
                          title="View timing"
                        >
                          <ClockIcon className="w-3.5 h-3.5" />
                          {row.sync_timing.total_ms != null ? `${row.sync_timing.total_ms} ms` : 'Timing'}
                        </button>
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>

      {/* Timing modal */}
      {timingJob && (
        <TimingModal job={timingJob} onClose={() => setTimingJob(null)} />
      )}
    </div>
  );
}

function Stat({ label, value, warn }) {
  return (
    <div>
      <p className="text-xs text-emerald-600">{label}</p>
      <p className={`text-xl font-bold mt-0.5 ${warn ? 'text-amber-600' : 'text-emerald-900'}`}>{value}</p>
    </div>
  );
}

const TIMING_LABELS = {
  metadata_ms:         'Bank metadata fetch',
  loans_delete_ms:     'Delete old loans',
  loans_process_ms:    'Loans stream + Rust + insert',
  payments_delete_ms:  'Delete old payments',
  payments_process_ms: 'Payments stream + Rust + insert',
  counts_ms:           'Final row counts',
};

function TimingModal({ job, onClose }) {
  const t = job.sync_timing ?? {};
  const phases = Object.entries(TIMING_LABELS)
    .map(([key, label]) => ({ key, label, ms: t[key] ?? 0 }));
  const maxMs = Math.max(...phases.map(p => p.ms), 1);

  return (
    <div
      className="fixed inset-0 bg-black/40 flex items-center justify-center z-50"
      onClick={onClose}
    >
      <div
        className="bg-white rounded-2xl shadow-xl w-full max-w-lg mx-4 p-6"
        onClick={e => e.stopPropagation()}
      >
        {/* Header */}
        <div className="flex items-center justify-between mb-5">
          <div>
            <h3 className="text-base font-semibold text-slate-900 flex items-center gap-2">
              <ClockIcon className="w-4 h-4 text-indigo-500" />
              Sync timing
            </h3>
            <p className="text-xs text-slate-400 mt-0.5 font-mono">{job.loan_type} · {job.job_id}</p>
          </div>
          <button onClick={onClose} className="text-slate-400 hover:text-slate-600">
            <XMarkIcon className="w-5 h-5" />
          </button>
        </div>

        {/* Total */}
        <div className="bg-indigo-50 rounded-xl px-4 py-3 mb-5 flex items-center justify-between">
          <span className="text-sm font-medium text-indigo-800">Total</span>
          <span className="text-lg font-bold text-indigo-700 tabular-nums">
            {t.total_ms != null ? `${t.total_ms} ms` : '—'}
          </span>
        </div>

        {/* Phase breakdown */}
        <div className="space-y-3">
          {phases.map(({ key, label, ms }) => {
            const pct = (ms / maxMs) * 100;
            const isHeavy = ms === Math.max(...phases.map(p => p.ms));
            return (
              <div key={key}>
                <div className="flex justify-between text-xs mb-1">
                  <span className={`font-medium ${isHeavy ? 'text-slate-800' : 'text-slate-600'}`}>{label}</span>
                  <span className={`tabular-nums ${isHeavy ? 'text-indigo-700 font-bold' : 'text-slate-500'}`}>
                    {ms} ms
                  </span>
                </div>
                <div className="h-2 bg-slate-100 rounded-full overflow-hidden">
                  <div
                    className={`h-full rounded-full transition-all ${isHeavy ? 'bg-indigo-500' : 'bg-indigo-200'}`}
                    style={{ width: `${pct}%` }}
                  />
                </div>
              </div>
            );
          })}
        </div>
      </div>
    </div>
  );
}
