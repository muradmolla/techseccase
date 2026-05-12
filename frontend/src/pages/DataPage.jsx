import { useCallback, useEffect, useState } from 'react';
import { ChevronLeftIcon, ChevronRightIcon } from '@heroicons/react/24/outline';
import { useAuth } from '../context/AuthContext.jsx';
import API from '../api/client.js';
import LoadingSpinner from '../components/LoadingSpinner.jsx';
import Alert from '../components/Alert.jsx';

const PRIORITY_COLS = {
  RETAIL_loans:       ['loan_account_number', 'loan_status_code', 'days_past_due', 'outstanding_principal_balance', 'nominal_interest_rate', 'final_maturity_date', 'loan_start_date'],
  COMMERCIAL_loans:   ['loan_account_number', 'loan_status_code', 'days_past_due', 'outstanding_principal_balance', 'nominal_interest_rate', 'sector_code', 'final_maturity_date'],
  RETAIL_payments:    ['loan_account_number', 'installment_number', 'installment_status', 'installment_amount', 'principal_component', 'scheduled_payment_date', 'actual_payment_date'],
  COMMERCIAL_payments:['loan_account_number', 'installment_number', 'installment_status', 'installment_amount', 'principal_component', 'scheduled_payment_date', 'actual_payment_date'],
};

export default function DataPage() {
  const { token, tenantId } = useAuth();
  const [loanType, setLoanType] = useState('RETAIL');
  const [recordType, setRecordType] = useState('loans');
  const [data, setData] = useState(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState('');
  const [page, setPage] = useState(1);

  const load = useCallback(async (p = 1) => {
    setLoading(true);
    setError('');
    try {
      const resp = await API.getData(token, tenantId, loanType, recordType, p);
      setData(resp);
      setPage(p);
    } catch (err) {
      setError(err.message || 'Failed to load data');
      setData(null);
    } finally {
      setLoading(false);
    }
  }, [token, tenantId, loanType, recordType]);

  useEffect(() => { load(1); }, [load]);

  const colKey = `${loanType}_${recordType}`;
  const rows = data?.results ?? [];
  const colNames = PRIORITY_COLS[colKey] ?? (rows[0] ? Object.keys(rows[0].data).slice(0, 8) : []);

  function fmt(val) {
    if (val === null || val === undefined || val === '') return <span className="text-slate-300">—</span>;
    return <span className="font-mono">{String(val)}</span>;
  }

  return (
    <div className="p-8">
      <div className="mb-6">
        <h1 className="text-2xl font-bold text-slate-900">Data</h1>
        <p className="text-slate-500 mt-1 text-sm">Browse warehouse records for <span className="font-semibold">{tenantId}</span>.</p>
      </div>

      {/* Controls */}
      <div className="flex items-center gap-3 mb-5">
        <select
          value={loanType}
          onChange={e => { setLoanType(e.target.value); setPage(1); }}
          className="border border-slate-200 rounded-lg px-3 py-2 text-sm focus:outline-none focus:ring-2 focus:ring-indigo-500 bg-white"
        >
          <option value="RETAIL">Retail</option>
          <option value="COMMERCIAL">Commercial</option>
        </select>
        <div className="flex rounded-lg border border-slate-200 overflow-hidden">
          {['loans', 'payments'].map(t => (
            <button
              key={t}
              onClick={() => setRecordType(t)}
              className={`px-4 py-2 text-sm font-medium capitalize transition-colors ${
                recordType === t ? 'bg-indigo-600 text-white' : 'bg-white text-slate-600 hover:bg-slate-50'
              }`}
            >
              {t}
            </button>
          ))}
        </div>
        {data && (
          <span className="text-sm text-slate-500 ml-auto">
            {data.count?.toLocaleString()} total records
          </span>
        )}
      </div>

      {error && <Alert type="error" className="mb-4">{error}</Alert>}

      {/* Table */}
      <div className="bg-white rounded-xl border border-slate-200 overflow-hidden">
        {loading ? (
          <div className="flex justify-center py-16"><LoadingSpinner size="lg" /></div>
        ) : rows.length === 0 ? (
          <div className="text-center py-16 text-slate-400">
            <p className="text-sm">No records found. Upload data and run a sync first.</p>
          </div>
        ) : (
          <>
            <div className="overflow-x-auto">
              <table className="w-full text-xs">
                <thead>
                  <tr className="bg-slate-50 border-b border-slate-200">
                    {colNames.map(col => (
                      <th key={col} className="px-3 py-3 text-left font-semibold text-slate-500 uppercase tracking-wide whitespace-nowrap">
                        {col.replace(/_/g, ' ')}
                      </th>
                    ))}
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-100">
                  {rows.map(row => (
                    <tr key={row.id} className="hover:bg-slate-50 transition-colors">
                      {colNames.map(col => (
                        <td key={col} className="px-3 py-2.5 text-slate-700 whitespace-nowrap max-w-xs truncate">
                          {fmt(row.data?.[col])}
                        </td>
                      ))}
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>

            {/* Pagination */}
            <div className="flex items-center justify-between px-4 py-3 border-t border-slate-100 bg-slate-50">
              <p className="text-xs text-slate-500">
                Page {page} of {Math.ceil((data?.count ?? 0) / 100)}
              </p>
              <div className="flex gap-1">
                <button
                  disabled={!data?.previous}
                  onClick={() => load(page - 1)}
                  className="p-1.5 rounded border border-slate-200 disabled:opacity-40 hover:bg-white transition-colors"
                >
                  <ChevronLeftIcon className="w-4 h-4 text-slate-600" />
                </button>
                <button
                  disabled={!data?.next}
                  onClick={() => load(page + 1)}
                  className="p-1.5 rounded border border-slate-200 disabled:opacity-40 hover:bg-white transition-colors"
                >
                  <ChevronRightIcon className="w-4 h-4 text-slate-600" />
                </button>
              </div>
            </div>
          </>
        )}
      </div>
    </div>
  );
}
