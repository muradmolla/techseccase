async function request(method, path, { body, params, token, isFormData } = {}) {
  const url = new URL(path, window.location.origin);
  if (params) {
    Object.entries(params).forEach(([k, v]) => {
      if (v !== undefined && v !== null) url.searchParams.set(k, v);
    });
  }

  const headers = {};
  if (token) headers['Authorization'] = `Bearer ${token}`;
  if (!isFormData && body) headers['Content-Type'] = 'application/json';

  const resp = await fetch(url.toString(), {
    method,
    headers,
    body: isFormData ? body : body ? JSON.stringify(body) : undefined,
  });

  let data;
  try {
    data = await resp.json();
  } catch {
    data = { error: resp.statusText };
  }

  if (!resp.ok) {
    const err = new Error(data?.error || `HTTP ${resp.status}`);
    err.status = resp.status;
    err.data = data;
    throw err;
  }

  return data;
}

const API = {
  login: (tenantId, apiKey) =>
    request('POST', '/api/auth/login', { body: { tenant_id: tenantId, api_key: apiKey } }),

  purgeBank: (bankId, dataset) =>
    request('POST', '/api/bank/purge', { params: { bank_id: bankId, dataset } }),

  uploadCSV: (bankId, dataset, file) => {
    const fd = new FormData();
    fd.append('file', file);
    return request('POST', '/api/bank/upload', {
      body: fd,
      params: { bank_id: bankId, dataset },
      isFormData: true,
    });
  },

  sync: (token, tenantId, loanType) =>
    request('POST', '/api/sync', { token, body: { tenant_id: tenantId, loan_type: loanType } }),

  getData: (token, tenantId, loanType, type = 'loans', page = 1) =>
    request('GET', '/api/data', { token, params: { tenant_id: tenantId, loan_type: loanType, type, page } }),

  getProfiling: (token, tenantId, loanType) =>
    request('GET', '/api/profiling', { token, params: { tenant_id: tenantId, loan_type: loanType } }),

  getAudit: (token, tenantId) =>
    request('GET', '/api/sync/audit', { token, params: { tenant_id: tenantId } }),

  getValidationEvents: (token, jobId) =>
    request('GET', `/api/sync/${jobId}/validation`, { token }),
};

export default API;
