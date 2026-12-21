/**
 * Genus CPMS API Client
 * FastAPI integration for auth, roles, modules, KPIs, and field operations.
 */

const BASE_URL = import.meta.env.VITE_API_URL || '';

function authHeaders(extra = {}) {
  const token = localStorage.getItem('genus_token');
  return {
    ...extra,
    ...(token ? { Authorization: `Bearer ${token}` } : {}),
  };
}

export const SESSION_EXPIRED_EVENT = 'genus:session-expired';
export const INBOX_EVENT = 'genus:inbox-changed';

// Viewing a task / messages marks bell items read on the server; tell the bell to refresh.
const pingInbox = (data) => { window.dispatchEvent(new Event(INBOX_EVENT)); return data; };

function expireSession() {
  localStorage.removeItem('genus_token');
  localStorage.removeItem('genus_refresh');
  localStorage.removeItem('genus_user');
  window.dispatchEvent(new Event(SESSION_EXPIRED_EVENT));
}

// Access tokens last 5 hours; the refresh token (one use, replaced each time) gets a new pair. Several requests that
// hit an expired token at once share one refresh call.
let refreshing = null;
async function refreshSession() {
  const rt = localStorage.getItem('genus_refresh');
  if (!rt) return false;
  if (!refreshing) {
    refreshing = (async () => {
      try {
        const res = await fetch(`${BASE_URL}/api/v1/auth/refresh`, {
          method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ refresh_token: rt }),
        });
        if (res.status === 401) return false; // refresh token expired / revoked: the session really is over
        if (!res.ok) return null; // server busy or down: keep the session, try again later
        const data = await res.json();
        localStorage.setItem('genus_token', data.access_token);
        if (data.refresh_token) localStorage.setItem('genus_refresh', data.refresh_token);
        return true;
      } catch {
        return null;
      } finally {
        setTimeout(() => { refreshing = null; }, 0);
      }
    })();
  }
  return refreshing;
}

// fetch() for the API: on a 401 to a signed-in request, renew the token once and send the request again.
async function authFetch(url, opts = {}) {
  const signed = Boolean(opts.headers && opts.headers.Authorization);
  const res = await fetch(url, opts);
  if (res.status !== 401 || !signed) return res;
  const ok = await refreshSession();
  if (!ok) return res;
  return fetch(url, { ...opts, headers: { ...opts.headers, Authorization: `Bearer ${localStorage.getItem('genus_token')}` } });
}

function tokenExpiryMs(token) {
  try {
    const payload = JSON.parse(atob(token.split('.')[1].replace(/-/g, '+').replace(/_/g, '/')));
    return payload.exp ? payload.exp * 1000 : null;
  } catch {
    return null;
  }
}

async function handleResponse(res, fallbackMsg, { authenticated = true } = {}) {
  if (!res.ok) {
    if (authenticated && (res.status === 401 || res.status === 403) && localStorage.getItem('genus_token')) {
      const err = await res.clone().json().catch(() => ({}));
      const detail = String(err.detail || '').toLowerCase();
      if (res.status === 401 || detail.includes('token') || detail.includes('credentials') || detail.includes('not authenticated')) {
        expireSession();
        throw new Error('Session expired. Please sign in again.');
      }
    }
    const err = await res.json().catch(() => ({}));
    const detail = err.detail;
    const e = new Error(typeof detail === 'string' ? detail : detail?.message || fallbackMsg);
    e.status = res.status;
    e.errors = Array.isArray(detail?.errors) ? detail.errors : [];
    throw e;
  }
  if (res.status === 204) return null;
  return await res.json();
}

async function downloadFile(path, fallbackName) {
  const res = await authFetch(`${BASE_URL}${path}`, { headers: authHeaders() });
  if (!res.ok) await handleResponse(res, 'Download failed');
  const blob = await res.blob();
  const cd = res.headers.get('Content-Disposition') || '';
  const name = (cd.match(/filename="?([^"]+)"?/) || [])[1] || fallbackName;
  const url = URL.createObjectURL(blob);
  const a = Object.assign(document.createElement('a'), { href: url, download: name });
  document.body.appendChild(a);
  a.click();
  a.remove();
  URL.revokeObjectURL(url);
}

export const api = {
  /** Generic JSON request against /api/v1. */
  req: async (method, path, body, fallback = 'Request failed') => handleResponse(await authFetch(`${BASE_URL}/api/v1${path}`, {
    method,
    headers: authHeaders(body !== undefined ? { 'Content-Type': 'application/json' } : {}),
    body: body !== undefined ? JSON.stringify(body) : undefined,
  }), fallback),
  download: (path, name) => downloadFile(`/api/v1${path}`, name),
  // Raw binary body (one chunk of a chunked upload).
  putBytes: async (path, blob) => handleResponse(await authFetch(`${BASE_URL}/api/v1${path}`, {
    method: 'PUT', headers: authHeaders({ 'Content-Type': 'application/octet-stream' }), body: blob,
  }), 'Upload failed'),
  uploadFile: async (path, file) => {
    const fd = new FormData();
    fd.append('file', file);
    return handleResponse(await authFetch(`${BASE_URL}/api/v1${path}`, { method: 'POST', headers: authHeaders(), body: fd }), 'Upload failed');
  },
  getToken: () => localStorage.getItem('genus_token'),
  tokenExpiryMs,
  setToken: (token) => localStorage.setItem('genus_token', token),
  clearToken: () => { localStorage.removeItem('genus_token'); localStorage.removeItem('genus_refresh'); },
  getRefreshToken: () => localStorage.getItem('genus_refresh'),
  refreshSession,
  // Revoke the refresh token on the server (best effort), then forget both tokens.
  logout: async () => {
    const rt = localStorage.getItem('genus_refresh');
    if (rt) {
      await fetch(`${BASE_URL}/api/v1/auth/logout`, {
        method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ refresh_token: rt }),
      }).catch(() => {});
    }
    localStorage.removeItem('genus_token');
    localStorage.removeItem('genus_refresh');
  },

  getStoredUser: () => {
    try {
      const u = localStorage.getItem('genus_user');
      return u ? JSON.parse(u) : null;
    } catch {
      return null;
    }
  },
  setStoredUser: (user) => localStorage.setItem('genus_user', JSON.stringify(user)),
  clearStoredUser: () => localStorage.removeItem('genus_user'),

  // 1. Health check
  checkHealth: async () => {
    try {
      const res = await authFetch(`${BASE_URL}/health`, { method: 'GET' });
      return res.ok;
    } catch {
      return false;
    }
  },

  // 2. Employee Directory (GET /api/v1/auth/directory)
  getDirectory: async () => {
    const res = await authFetch(`${BASE_URL}/api/v1/auth/directory`, { method: 'GET' });
    return handleResponse(res, 'Failed to load employee directory');
  },

  // 3. Login (POST /api/v1/auth/login)
  login: async (username, password) => {
    const res = await authFetch(`${BASE_URL}/api/v1/auth/login`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ username, password }),
    });
    const data = await handleResponse(res, 'Login failed. Invalid credentials.', { authenticated: false });
    if (data.access_token) api.setToken(data.access_token);
    if (data.refresh_token) localStorage.setItem('genus_refresh', data.refresh_token);
    if (data.user) api.setStoredUser(data.user);
    return data;
  },

  // 4. Current User Profile (GET /api/v1/auth/me)
  getMe: async () => {
    const token = api.getToken();
    if (!token) return null;
    const res = await authFetch(`${BASE_URL}/api/v1/auth/me`, {
      method: 'GET',
      headers: authHeaders(),
    });
    // Only a rejected token (after a refresh attempt) ends the session; a busy or failing server keeps it.
    if (res.status === 401 || res.status === 403) {
      api.clearToken();
      api.clearStoredUser();
      return null;
    }
    if (!res.ok) throw new Error(`Profile check failed (${res.status})`);
    return await res.json();
  },

  // 5. Roles, Modules & KPIs Matrix (GET /api/v1/roles)
  getRoles: async () => {
    const res = await authFetch(`${BASE_URL}/api/v1/roles`, {
      method: 'GET',
      headers: authHeaders(),
    });
    return handleResponse(res, 'Failed to fetch roles');
  },

  // 6. Logged-in user's modules (GET /api/v1/roles/modules/me)
  getMyModules: async () => {
    const res = await authFetch(`${BASE_URL}/api/v1/roles/modules/me`, {
      method: 'GET',
      headers: authHeaders(),
    });
    return handleResponse(res, 'Failed to fetch user modules');
  },

  // 7. All KPIs with Role Mappings (GET /api/v1/kpis)
  getAllKpis: async () => {
    const res = await authFetch(`${BASE_URL}/api/v1/kpis`, {
      method: 'GET',
      headers: authHeaders(),
    });
    return handleResponse(res, 'Failed to fetch KPI master');
  },

  // 8. KPIs by Designation (GET /api/v1/kpis/designations/{code})
  getKpisByDesignation: async (designationCode) => {
    const res = await authFetch(`${BASE_URL}/api/v1/kpis/designations/${designationCode}`, {
      method: 'GET',
      headers: authHeaders(),
    });
    return handleResponse(res, 'Failed to fetch designation KPIs');
  },

  // Designations with dashboards & KPIs (GET /api/v1/roles/designations)
  getDesignations: async () => {
    const res = await authFetch(`${BASE_URL}/api/v1/roles/designations`, { headers: authHeaders() });
    return handleResponse(res, 'Failed to fetch designations');
  },

  // 9. KPI Dashboard for Employee (GET /api/v1/kpis/dashboard/{employee_id})
  getKpiDashboard: async (employeeId) => {
    const res = await authFetch(`${BASE_URL}/api/v1/kpis/dashboard/${employeeId}`, {
      method: 'GET',
      headers: authHeaders(),
    });
    return handleResponse(res, 'Failed to fetch KPI dashboard');
  },

  // 10. Role-scoped Hierarchy & KPI Tree (GET /api/v1/kpis/hierarchy)
  getHierarchyKpis: async () => {
    const res = await authFetch(`${BASE_URL}/api/v1/kpis/hierarchy`, {
      method: 'GET',
      headers: authHeaders(),
    });
    return handleResponse(res, 'Failed to fetch hierarchy KPIs');
  },

  // 11. Record KPI Achievement (POST /api/v1/kpis/achievements)
  recordAchievement: async ({ targetId, actualValue, remarks, source = 'UI_UPDATE' }) => {
    const today = new Date().toISOString().split('T')[0];
    const res = await authFetch(`${BASE_URL}/api/v1/kpis/achievements`, {
      method: 'POST',
      headers: authHeaders({ 'Content-Type': 'application/json' }),
      body: JSON.stringify({
        target_id: targetId,
        achievement_date: today,
        actual_value: actualValue,
        source,
        remarks: remarks || 'Recorded from Genus CPMS UI',
      }),
    });
    return handleResponse(res, 'Failed to record achievement');
  },

  // 12. Operations Overview (GET /api/v1/operations/overview)
  getOperationsOverview: async () => {
    const res = await authFetch(`${BASE_URL}/api/v1/operations/overview`, {
      method: 'GET',
      headers: authHeaders(),
    });
    return handleResponse(res, 'Failed to fetch operations overview');
  },

  // 13. Create Work Order + increment MI KPI (POST /api/v1/operations/work-orders)
  createWorkOrder: async (payload) => {
    const res = await authFetch(`${BASE_URL}/api/v1/operations/work-orders`, {
      method: 'POST',
      headers: authHeaders({ 'Content-Type': 'application/json' }),
      body: JSON.stringify(payload),
    });
    return handleResponse(res, 'Failed to create work order');
  },

  // 14. Analytics (GET /api/v1/analytics/*)
  getAnalyticsCatalog: async () => {
    const res = await authFetch(`${BASE_URL}/api/v1/analytics/catalog`, { headers: authHeaders() });
    return handleResponse(res, 'Failed to fetch analytics catalog');
  },
  getAnalyticsOverview: async ({ granularity, scope, start, end }) => {
    const q = new URLSearchParams({ granularity, scope });
    if (start) q.set('start', start);
    if (end) q.set('end', end);
    const res = await authFetch(`${BASE_URL}/api/v1/analytics/overview?${q}`, { headers: authHeaders() });
    return handleResponse(res, 'Failed to fetch analytics');
  },

  getScorecard: async (month) => {
    const q = month ? `?month=${month}` : '';
    const res = await authFetch(`${BASE_URL}/api/v1/analytics/scorecard${q}`, { headers: authHeaders() });
    return handleResponse(res, 'Failed to fetch scorecard');
  },

  getKpiMonthly: async (targetId) => {
    const res = await authFetch(`${BASE_URL}/api/v1/analytics/kpi-monthly/${targetId}`, { headers: authHeaders() });
    return handleResponse(res, 'Failed to fetch month-wise performance');
  },

  // 15. Resolve Red Item (PATCH /api/v1/operations/red-items/{id}/resolve)
  resolveRedItem: async (redItemId, actionNote) => {
    const res = await authFetch(`${BASE_URL}/api/v1/operations/red-items/${redItemId}/resolve`, {
      method: 'PATCH',
      headers: authHeaders({ 'Content-Type': 'application/json' }),
      body: JSON.stringify({ action_note: actionNote }),
    });
    return handleResponse(res, 'Failed to resolve red item');
  },

  // 16. Employee Master (Administration)
  employees: {
    lookups: async () => handleResponse(
      await authFetch(`${BASE_URL}/api/v1/employees/lookups`, { headers: authHeaders() }), 'Failed to load master data'),
    list: async (params = {}) => {
      const q = new URLSearchParams(Object.entries(params).filter(([, v]) => v !== '' && v != null));
      return handleResponse(await authFetch(`${BASE_URL}/api/v1/employees?${q}`, { headers: authHeaders() }), 'Failed to load employees');
    },
    get: async (id) => handleResponse(
      await authFetch(`${BASE_URL}/api/v1/employees/${id}`, { headers: authHeaders() }), 'Failed to load employee'),
    create: async (body) => handleResponse(await authFetch(`${BASE_URL}/api/v1/employees`, {
      method: 'POST', headers: authHeaders({ 'Content-Type': 'application/json' }), body: JSON.stringify(body),
    }), 'Failed to create employee'),
    update: async (id, body) => handleResponse(await authFetch(`${BASE_URL}/api/v1/employees/${id}`, {
      method: 'PUT', headers: authHeaders({ 'Content-Type': 'application/json' }), body: JSON.stringify(body),
    }), 'Failed to update employee'),
    setStatus: async (id, isActive) => handleResponse(await authFetch(`${BASE_URL}/api/v1/employees/${id}/status`, {
      method: 'PATCH', headers: authHeaders({ 'Content-Type': 'application/json' }), body: JSON.stringify({ is_active: isActive }),
    }), 'Failed to change status'),
    remove: async (id) => handleResponse(await authFetch(`${BASE_URL}/api/v1/employees/${id}`, {
      method: 'DELETE', headers: authHeaders(),
    }), 'Failed to delete employee'),
    importFile: async (file, { mode = 'upsert', commit = false } = {}) => {
      const fd = new FormData();
      fd.append('file', file);
      fd.append('mode', mode);
      fd.append('commit', commit ? 'true' : 'false');
      return handleResponse(await authFetch(`${BASE_URL}/api/v1/employees/import`, {
        method: 'POST', headers: authHeaders(), body: fd,
      }), 'Import failed');
    },
    importHistory: async () => handleResponse(
      await authFetch(`${BASE_URL}/api/v1/employees/imports`, { headers: authHeaders() }), 'Failed to load import history'),
    downloadTemplate: () => downloadFile('/api/v1/employees/template', 'Employee_Master_Template.xlsx'),
    exportExcel: (status = 'all') => downloadFile(`/api/v1/employees/export?status=${status}`, 'Employee_Master.xlsx'),
  },

  // 17. Action Tracker
  actions: {
    lookups: async () => handleResponse(
      await authFetch(`${BASE_URL}/api/v1/action-tracker/lookups`, { headers: authHeaders() }), 'Failed to load Action Tracker settings'),
    list: async (params = {}) => {
      const q = new URLSearchParams(Object.entries(params).filter(([, v]) => v !== '' && v != null && v !== false));
      return handleResponse(await authFetch(`${BASE_URL}/api/v1/action-tracker/tasks?${q}`, { headers: authHeaders() }), 'Failed to load tasks');
    },
    report: async () => handleResponse(
      await authFetch(`${BASE_URL}/api/v1/action-tracker/report`, { headers: authHeaders() }), 'Failed to load report'),
    get: async (id) => pingInbox(await handleResponse(
      await authFetch(`${BASE_URL}/api/v1/action-tracker/tasks/${id}`, { headers: authHeaders() }), 'Failed to load task')),
    create: async (body) => handleResponse(await authFetch(`${BASE_URL}/api/v1/action-tracker/tasks`, {
      method: 'POST', headers: authHeaders({ 'Content-Type': 'application/json' }), body: JSON.stringify(body),
    }), 'Task could not be created. Please try again.'),
    update: async (id, body) => handleResponse(await authFetch(`${BASE_URL}/api/v1/action-tracker/tasks/${id}`, {
      method: 'PUT', headers: authHeaders({ 'Content-Type': 'application/json' }), body: JSON.stringify(body),
    }), 'Task could not be updated. Please try again.'),
    setStatus: async (id, status, note) => handleResponse(await authFetch(`${BASE_URL}/api/v1/action-tracker/tasks/${id}/status`, {
      method: 'PATCH', headers: authHeaders({ 'Content-Type': 'application/json' }), body: JSON.stringify({ status, note }),
    }), 'Status could not be changed'),
    archive: async (id, archived = true) => handleResponse(await authFetch(
      `${BASE_URL}/api/v1/action-tracker/tasks/${id}/${archived ? 'archive' : 'restore'}`, { method: 'POST', headers: authHeaders() },
    ), 'Action failed'),
    messages: async (id, channel) => pingInbox(await handleResponse(await authFetch(
      `${BASE_URL}/api/v1/action-tracker/tasks/${id}/messages?channel=${channel}`, { headers: authHeaders() }), 'Failed to load messages')),
    postMessage: async (id, channel, body) => handleResponse(await authFetch(
      `${BASE_URL}/api/v1/action-tracker/tasks/${id}/messages?channel=${channel}`, {
        method: 'POST', headers: authHeaders({ 'Content-Type': 'application/json' }), body: JSON.stringify({ body }),
      }), 'Message could not be sent'),
    removeAttachment: async (id) => handleResponse(await authFetch(`${BASE_URL}/api/v1/action-tracker/attachments/${id}`, {
      method: 'DELETE', headers: authHeaders(),
    }), 'Attachment could not be removed'),
    downloadAttachment: (id, name) => downloadFile(`/api/v1/action-tracker/attachments/${id}/download`, name),
    // XHR so the UI can show upload progress.
    upload: (file, onProgress) => new Promise((resolve, reject) => {
      const xhr = new XMLHttpRequest();
      xhr.open('POST', `${BASE_URL}/api/v1/action-tracker/attachments`);
      const token = localStorage.getItem('genus_token');
      if (token) xhr.setRequestHeader('Authorization', `Bearer ${token}`);
      xhr.upload.onprogress = (e) => { if (e.lengthComputable && onProgress) onProgress(Math.round((e.loaded / e.total) * 100)); };
      xhr.onload = () => {
        let data = {};
        try { data = JSON.parse(xhr.responseText || '{}'); } catch { /* non-JSON error body */ }
        if (xhr.status >= 200 && xhr.status < 300) resolve(data);
        else reject(new Error(typeof data.detail === 'string' ? data.detail : 'Upload failed'));
      };
      xhr.onerror = () => reject(new Error('Upload failed. Check your connection.'));
      const fd = new FormData();
      fd.append('file', file);
      xhr.send(fd);
    }),
  },

  // 18. Check-in Management
  checkins: {
    lookups: async () => handleResponse(
      await authFetch(`${BASE_URL}/api/v1/check-ins/lookups`, { headers: authHeaders() }), 'Failed to load Check-in settings'),
    list: async (params = {}) => {
      const q = new URLSearchParams(Object.entries(params).filter(([, v]) => v !== '' && v != null));
      return handleResponse(await authFetch(`${BASE_URL}/api/v1/check-ins?${q}`, { headers: authHeaders() }), 'Failed to load check-ins');
    },
    get: async (id) => handleResponse(
      await authFetch(`${BASE_URL}/api/v1/check-ins/${id}`, { headers: authHeaders() }), 'Failed to load check-in'),
    create: async (body) => handleResponse(await authFetch(`${BASE_URL}/api/v1/check-ins`, {
      method: 'POST', headers: authHeaders({ 'Content-Type': 'application/json' }), body: JSON.stringify(body),
    }), 'Check-in could not be created. Please try again.'),
    update: async (id, body) => handleResponse(await authFetch(`${BASE_URL}/api/v1/check-ins/${id}`, {
      method: 'PUT', headers: authHeaders({ 'Content-Type': 'application/json' }), body: JSON.stringify(body),
    }), 'Check-in could not be updated. Please try again.'),
    setAccepting: async (id, accepting) => handleResponse(await authFetch(`${BASE_URL}/api/v1/check-ins/${id}/accepting`, {
      method: 'PATCH', headers: authHeaders({ 'Content-Type': 'application/json' }), body: JSON.stringify({ accepting }),
    }), 'Could not change Accepting Responses'),
    remove: async (id) => handleResponse(await authFetch(`${BASE_URL}/api/v1/check-ins/${id}`, {
      method: 'DELETE', headers: authHeaders(),
    }), 'Check-in could not be deleted'),
    retryNotifications: async (id) => handleResponse(await authFetch(`${BASE_URL}/api/v1/check-ins/${id}/notifications/retry`, {
      method: 'POST', headers: authHeaders(),
    }), 'Retry failed'),
    response: async (id, empId) => handleResponse(
      await authFetch(`${BASE_URL}/api/v1/check-ins/${id}/responses/${empId}`, { headers: authHeaders() }), 'Failed to load response'),
    addCard: async (id, empId, body) => handleResponse(await authFetch(`${BASE_URL}/api/v1/check-ins/${id}/responses/${empId}/cards`, {
      method: 'POST', headers: authHeaders({ 'Content-Type': 'application/json' }), body: JSON.stringify(body),
    }), 'Card could not be added'),
    updateCard: async (cardId, body) => handleResponse(await authFetch(`${BASE_URL}/api/v1/check-ins/cards/${cardId}`, {
      method: 'PUT', headers: authHeaders({ 'Content-Type': 'application/json' }), body: JSON.stringify(body),
    }), 'Card could not be saved'),
    deleteCard: async (cardId) => handleResponse(await authFetch(`${BASE_URL}/api/v1/check-ins/cards/${cardId}`, {
      method: 'DELETE', headers: authHeaders(),
    }), 'Card could not be deleted'),
    setKpi: async (id, empId, kpiId, actual_value) => handleResponse(await authFetch(
      `${BASE_URL}/api/v1/check-ins/${id}/responses/${empId}/kpis/${kpiId}`, {
        method: 'PUT', headers: authHeaders({ 'Content-Type': 'application/json' }), body: JSON.stringify({ actual_value }),
      }), 'Actual value could not be saved'),
    submit: async (id, empId) => handleResponse(await authFetch(`${BASE_URL}/api/v1/check-ins/${id}/responses/${empId}/submit`, {
      method: 'POST', headers: authHeaders(),
    }), 'Response could not be submitted'),
    withdraw: async (id, empId) => handleResponse(await authFetch(`${BASE_URL}/api/v1/check-ins/${id}/responses/${empId}/withdraw`, {
      method: 'POST', headers: authHeaders(),
    }), 'Response could not be withdrawn'),
  },

  // 19. In-app notifications
  inbox: {
    list: async () => handleResponse(await authFetch(`${BASE_URL}/api/v1/inbox`, { headers: authHeaders() }), 'Failed to load notifications'),
    read: async (id) => handleResponse(await authFetch(`${BASE_URL}/api/v1/inbox/${id}/read`, {
      method: 'POST', headers: authHeaders(),
    }), 'Failed to update notification'),
    readAll: async () => handleResponse(await authFetch(`${BASE_URL}/api/v1/inbox/read-all`, {
      method: 'POST', headers: authHeaders(),
    }), 'Failed to update notifications'),
  },
};
