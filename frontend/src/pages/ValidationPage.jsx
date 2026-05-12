import { useEffect, useState } from 'react';
import { ChevronDownIcon, ChevronRightIcon, ArrowPathIcon } from '@heroicons/react/24/outline';
import { useAuth } from '../context/AuthContext.jsx';
import API from '../api/client.js';
import LoadingSpinner from '../components/LoadingSpinner.jsx';
import SeverityBadge from '../components/SeverityBadge.jsx';
import Alert from '../components/Alert.jsx';

const SEV_ORDER = ['ALL', 'ERROR', 'WARN', 'INFO'];

export default function ValidationPage() {
  const { token, tenantId } = useAuth();
  const [jobs, setJobs] = useState([]);
  const [loading, setLoading] = useState(true);
  const [expanded, setExpanded] = useState(null);

  useEffect(() => { loadJobs(); }, []);

  async function loadJobs() {
    setLoading(true);
    try {
      const data = await API.getAudit(token, tenantId);
      setJobs(data);
    } catch { /* ignore */ }
    finally { setLoading(false); }
  }

  function fmtDate(iso) {
    return iso ? new Date(iso).toLocaleString() : '—';
  }

  return (
    <div className="p-8 max-w-5xl">
      <div className="mb-6">
        <h1 className="text-2xl font-bold text-slate-900">Validation</h1>
        <p className="text-slate-500 mt-1 text-sm">Drill into validation events for each sync job.</p>
      </div>

      <div className="bg-white rounded-xl border border-slate-200">
        <div className="px-6 py-4 border-b border-slate-100 flex items-center justify-between">
          <h2 className="text-base font-semibold text-slate-900">Sync jobs</h2>
          <button
            onClick={loadJobs}
            className="text-xs text-slate-500 hover:text-slate-700 flex items-center gap-1"
          >
            <ArrowPathIcon className="w-3.5 h-3.5" /> Refresh
          </button>
        </div>

        {loading ? (
          <div className="flex justify-center py-12"><LoadingSpinner /></div>
        ) : jobs.length === 0 ? (
          <p className="text-center py-12 text-slate-400 text-sm">No sync jobs yet.</p>
        ) : (
          <div className="divide-y divide-slate-100">
            {jobs.map(job => (
              <JobRow
                key={job.job_id}
                job={job}
                token={token}
                expanded={expanded === job.job_id}
                onToggle={() => setExpanded(expanded === job.job_id ? null : job.job_id)}
                fmtDate={fmtDate}
              />
            ))}
          </div>
        )}
      </div>
    </div>
  );
}

function JobRow({ job, token, expanded, onToggle, fmtDate }) {
  const [events, setEvents] = useState(null);
  const [loadingEvents, setLoadingEvents] = useState(false);
  const [filter, setFilter] = useState('ALL');

  async function handleToggle() {
    onToggle();
    if (!expanded && events === null) {
      setLoadingEvents(true);
      try {
        const data = await API.getValidationEvents(token, job.job_id);
        setEvents(data);
      } catch {
        setEvents([]);
      } finally {
        setLoadingEvents(false);
      }
    }
  }

  const canExpand = job.warning_count > 0 || job.status === 'error';
  const filtered = events
    ? (filter === 'ALL' ? events : events.filter(e => e.severity === filter))
    : [];

  return (
    <div>
      {/* Job summary row */}
      <div
        className={`flex items-center gap-4 px-6 py-4 text-sm ${canExpand ? 'cursor-pointer hover:bg-slate-50' : ''} transition-colors`}
        onClick={canExpand ? handleToggle : undefined}
      >
        {canExpand ? (
          expanded
            ? <ChevronDownIcon className="w-4 h-4 text-slate-400 shrink-0" />
            : <ChevronRightIcon className="w-4 h-4 text-slate-400 shrink-0" />
        ) : (
          <span className="w-4 h-4 shrink-0" />
        )}

        <div className="w-24 shrink-0">
          <SeverityBadge value={job.status} />
        </div>
        <div className="w-24 shrink-0 font-mono text-xs text-slate-600">{job.loan_type}</div>
        <div className="flex-1 text-slate-500 text-xs truncate">
          {job.loan_count != null && (
            <span>{job.loan_count.toLocaleString()} loans · {job.payment_count?.toLocaleString()} payments</span>
          )}
          {job.status === 'error' && (
            <span className="text-red-600">{job.error_message}</span>
          )}
        </div>
        <div className="shrink-0">
          {job.warning_count > 0 && (
            <span className="text-amber-600 font-medium text-xs">
              {job.warning_count} warning{job.warning_count > 1 ? 's' : ''}
            </span>
          )}
        </div>
        <div className="text-xs text-slate-400 shrink-0 w-36 text-right">{fmtDate(job.created_at)}</div>
      </div>

      {/* Events panel */}
      {expanded && (
        <div className="bg-slate-50 border-t border-slate-100 px-6 py-4">
          {loadingEvents ? (
            <div className="flex justify-center py-4"><LoadingSpinner /></div>
          ) : events?.length === 0 ? (
            <p className="text-sm text-slate-400">No validation events recorded for this job.</p>
          ) : (
            <>
              {/* Severity filter */}
              <div className="flex gap-1 mb-3">
                {SEV_ORDER.map(s => {
                  const count = s === 'ALL' ? events.length : events.filter(e => e.severity === s).length;
                  return (
                    <button
                      key={s}
                      onClick={() => setFilter(s)}
                      className={`px-2.5 py-1 rounded text-xs font-medium transition-colors ${
                        filter === s ? 'bg-indigo-600 text-white' : 'bg-white border border-slate-200 text-slate-600 hover:bg-slate-100'
                      }`}
                    >
                      {s} ({count})
                    </button>
                  );
                })}
              </div>

              {/* Events table */}
              <div className="bg-white rounded-lg border border-slate-200 overflow-hidden">
                <table className="w-full text-xs">
                  <thead>
                    <tr className="bg-slate-50 text-left">
                      <th className="px-3 py-2 text-slate-500 font-semibold uppercase tracking-wide">Severity</th>
                      <th className="px-3 py-2 text-slate-500 font-semibold uppercase tracking-wide">Line</th>
                      <th className="px-3 py-2 text-slate-500 font-semibold uppercase tracking-wide">Field</th>
                      <th className="px-3 py-2 text-slate-500 font-semibold uppercase tracking-wide">Message</th>
                      <th className="px-3 py-2 text-slate-500 font-semibold uppercase tracking-wide">Raw value</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-slate-100">
                    {filtered.map((ev, i) => (
                      <tr key={i} className="hover:bg-slate-50">
                        <td className="px-3 py-2"><SeverityBadge value={ev.severity} /></td>
                        <td className="px-3 py-2 tabular-nums text-slate-500">{ev.line_number ?? '—'}</td>
                        <td className="px-3 py-2 font-mono text-slate-700">{ev.field_name || '—'}</td>
                        <td className="px-3 py-2 text-slate-700 max-w-xs">{ev.message}</td>
                        <td className="px-3 py-2 font-mono text-slate-500 max-w-xs truncate">{ev.raw_value || '—'}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </>
          )}
        </div>
      )}
    </div>
  );
}
