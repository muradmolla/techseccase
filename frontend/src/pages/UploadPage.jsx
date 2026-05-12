import { useRef, useState } from 'react';
import { ArrowUpTrayIcon, DocumentTextIcon } from '@heroicons/react/24/outline';
import API from '../api/client.js';
import Alert from '../components/Alert.jsx';
import LoadingSpinner from '../components/LoadingSpinner.jsx';

const BANKS = ['BANK001', 'BANK002', 'BANK003'];
const DATASETS = [
  { value: 'retail_loans',        label: 'Retail Loans' },
  { value: 'retail_payments',     label: 'Retail Payment Plan' },
  { value: 'commercial_loans',    label: 'Commercial Loans' },
  { value: 'commercial_payments', label: 'Commercial Payment Plan' },
];

export default function UploadPage() {
  const [bankId, setBankId] = useState('BANK001');
  const [dataset, setDataset] = useState('retail_loans');
  const [file, setFile] = useState(null);
  const [loading, setLoading] = useState(false);
  const [result, setResult] = useState(null);
  const [error, setError] = useState('');
  const inputRef = useRef(null);

  function handleFileDrop(e) {
    e.preventDefault();
    const f = e.dataTransfer.files[0];
    if (f) setFile(f);
  }

  async function handleUpload(e) {
    e.preventDefault();
    if (!file) return;
    setLoading(true);
    setResult(null);
    setError('');
    try {
      const data = await API.uploadCSV(bankId, dataset, file);
      setResult(data);
    } catch (err) {
      setError(err.message || 'Upload failed');
    } finally {
      setLoading(false);
    }
  }

  return (
    <div className="p-8 max-w-2xl">
      <div className="mb-6">
        <h1 className="text-2xl font-bold text-slate-900">Upload Data</h1>
        <p className="text-slate-500 mt-1 text-sm">
          Seed a bank simulator with CSV data. No authentication required.
        </p>
      </div>

      <form onSubmit={handleUpload} className="space-y-5">
        {/* Bank selector */}
        <div className="bg-white rounded-xl border border-slate-200 p-5">
          <p className="text-sm font-medium text-slate-700 mb-3">Select bank</p>
          <div className="flex gap-2">
            {BANKS.map(b => (
              <button
                key={b}
                type="button"
                onClick={() => setBankId(b)}
                className={`px-4 py-2 rounded-lg text-sm font-medium border transition-colors ${
                  bankId === b
                    ? 'bg-indigo-600 border-indigo-600 text-white'
                    : 'bg-white border-slate-200 text-slate-600 hover:border-indigo-300'
                }`}
              >
                {b}
              </button>
            ))}
          </div>
        </div>

        {/* Dataset selector */}
        <div className="bg-white rounded-xl border border-slate-200 p-5">
          <p className="text-sm font-medium text-slate-700 mb-3">Dataset type</p>
          <div className="grid grid-cols-2 gap-2">
            {DATASETS.map(d => (
              <button
                key={d.value}
                type="button"
                onClick={() => setDataset(d.value)}
                className={`px-3 py-2.5 rounded-lg text-sm font-medium border transition-colors text-left ${
                  dataset === d.value
                    ? 'bg-indigo-50 border-indigo-400 text-indigo-700'
                    : 'bg-white border-slate-200 text-slate-600 hover:border-indigo-300'
                }`}
              >
                {d.label}
              </button>
            ))}
          </div>
        </div>

        {/* File drop zone */}
        <div
          className="bg-white rounded-xl border-2 border-dashed border-slate-200 p-8 text-center cursor-pointer hover:border-indigo-300 transition-colors"
          onDrop={handleFileDrop}
          onDragOver={e => e.preventDefault()}
          onClick={() => inputRef.current?.click()}
        >
          <input
            ref={inputRef}
            type="file"
            accept=".csv,text/csv"
            className="hidden"
            onChange={e => setFile(e.target.files[0] || null)}
          />
          {file ? (
            <div className="flex items-center justify-center gap-3">
              <DocumentTextIcon className="w-8 h-8 text-indigo-500" />
              <div className="text-left">
                <p className="text-sm font-medium text-slate-900">{file.name}</p>
                <p className="text-xs text-slate-500">{(file.size / 1024 / 1024).toFixed(2)} MB</p>
              </div>
            </div>
          ) : (
            <div>
              <ArrowUpTrayIcon className="w-10 h-10 text-slate-300 mx-auto mb-2" />
              <p className="text-sm font-medium text-slate-700">Drop CSV here or click to browse</p>
              <p className="text-xs text-slate-400 mt-1">Supports files up to 200 MB</p>
            </div>
          )}
        </div>

        {/* Upload summary */}
        {file && (
          <div className="bg-slate-50 rounded-lg px-4 py-3 text-sm text-slate-600 flex items-center gap-2">
            <span className="font-medium">Target:</span>
            <code className="bg-white border border-slate-200 rounded px-1.5 py-0.5 text-xs">
              {bankId} / {dataset}
            </code>
          </div>
        )}

        {/* Error / success */}
        {error && <Alert type="error" title="Upload failed">{error}</Alert>}
        {result && (
          <Alert type="success" title="Upload successful">
            <p>{result.row_count?.toLocaleString()} rows loaded into <strong>{bankId}</strong>.</p>
            <p className="mt-1 text-xs font-mono text-emerald-700">snapshot_id: {result.snapshot_id}</p>
          </Alert>
        )}

        {/* Submit */}
        <button
          type="submit"
          disabled={!file || loading}
          className="w-full bg-indigo-600 hover:bg-indigo-700 disabled:opacity-50 text-white font-medium py-2.5 rounded-lg text-sm transition-colors flex items-center justify-center gap-2"
        >
          {loading && <LoadingSpinner size="sm" />}
          {loading ? 'Uploading…' : 'Upload CSV'}
        </button>
      </form>
    </div>
  );
}
