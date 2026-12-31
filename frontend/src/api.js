import axios from 'axios';

const API_URL = import.meta.env.VITE_API_URL || 'http://localhost:8000';

const api = axios.create({
  baseURL: API_URL,
});

// Attach JWT token to outgoing requests
api.interceptors.request.use((config) => {
  const token = localStorage.getItem('token');
  if (token) {
    config.headers.Authorization = `Bearer ${token}`;
  }
  return config;
});

// Clear expired/invalid tokens on 401 and redirect to login
api.interceptors.response.use(
  (response) => response,
  (error) => {
    if (error.response?.status === 401) {
      const path = window.location.pathname;
      if (path !== '/login' && path !== '/register') {
        localStorage.removeItem('token');
        window.location.href = '/login';
      }
    }
    return Promise.reject(error);
  }
);

// Auth
export const register = (data) => api.post('/api/auth/register', data);
export const login = (username, password) => {
  const formData = new FormData();
  formData.append('username', username);
  formData.append('password', password);
  return api.post('/api/auth/login', formData);
};

// Profiles
export const getProfiles = () => api.get('/api/profiles');
export const createProfile = (data) => api.post('/api/profiles', data);
export const updateProfile = (id, data) => api.put(`/api/profiles/${id}`, data);
export const deleteProfile = (id) => api.delete(`/api/profiles/${id}`);
export const testConnection = (data) => api.post('/api/profiles/test-connection', data);
export const cloneProfile = (id) => api.post(`/api/profiles/${id}/clone`);
export const pauseSchedule = (id) => api.post(`/api/profiles/${id}/pause`);
export const resumeSchedule = (id) => api.post(`/api/profiles/${id}/resume`);
export const getProfileRetentionPreview = (id) => api.get(`/api/profiles/${id}/retention-preview`);

// Backups
export const getBackups = ({ profileId, status, search, limit = 25, offset = 0 } = {}) => {
  const params = { limit, offset };
  if (profileId && profileId !== 'all') params.profile_id = profileId;
  if (status && status !== 'all') params.status = status;
  if (search && search.trim()) params.search = search.trim();
  return api.get('/api/backups', { params });
};
export const createBackup = (profileId) => api.post('/api/backups', { profile_id: profileId });
export const deleteBackup = (id) => api.delete(`/api/backups/${id}`);
export const downloadBackup = (id, raw = false) =>
  api.get(`/api/backups/${id}/download`, {
    params: raw ? { raw: true } : undefined,
    responseType: 'blob',
  });
export const verifyBackup = (id) => api.post(`/api/backups/${id}/verify`);
export const dryRunRestore = (id, target = null) =>
  target ? api.post(`/api/backups/${id}/dry-run`, target) : api.post(`/api/backups/${id}/dry-run`);
export const updateBackupNotes = (id, notes) =>
  api.patch(`/api/backups/${id}/notes`, { notes });
export const getRetentionPreview = (profileId = null) =>
  api.get('/api/backups/retention-preview', {
    params: profileId && profileId !== 'all' ? { profile_id: profileId } : undefined,
  });
export const runRetentionCleanup = (profileId = null) =>
  api.post('/api/backups/retention-cleanup', null, {
    params: profileId && profileId !== 'all' ? { profile_id: profileId } : undefined,
  });

// Restores
export const getRestores = (limit = 25, offset = 0) =>
  api.get('/api/restores', { params: { limit, offset } });
export const createRestore = (data) => api.post('/api/restores', data);

// Dashboard, Alerts & Health
export const getDashboardStats = () => api.get('/api/dashboard/stats');
export const getAlertStatus = () => api.get('/api/alerts/status');
export const getAlertSettings = () => api.get('/api/alerts/settings');
export const updateAlertSettings = (data) => api.put('/api/alerts/settings', data);
export const sendTestAlert = () => api.post('/api/alerts/test');
export const getSystemHealth = () => api.get('/api/health');
export const getAuditLogs = ({ action, resourceType, search, limit = 25, offset = 0 } = {}) => {
  const params = { limit, offset };
  if (action && action !== 'all') params.action = action;
  if (resourceType && resourceType !== 'all') params.resource_type = resourceType;
  if (search && search.trim()) params.search = search.trim();
  return api.get('/api/audit', { params });
};
export const exportAuditLogs = ({ format = 'csv', action, resourceType, search } = {}) => {
  const params = { format };
  if (action && action !== 'all') params.action = action;
  if (resourceType && resourceType !== 'all') params.resource_type = resourceType;
  if (search && search.trim()) params.search = search.trim();
  return api.get('/api/audit/export', { params, responseType: 'blob' });
};

// API Tokens
export const getApiTokens = () => api.get('/api/tokens');
export const createApiToken = (data) => api.post('/api/tokens', data);
export const revokeApiToken = (id) => api.delete(`/api/tokens/${id}`);

// Storage Destinations & Encryption Keyring
export const getDestinations = () => api.get('/api/destinations');
export const createDestination = (data) => api.post('/api/destinations', data);
export const updateDestination = (id, data) => api.put(`/api/destinations/${id}`, data);
export const deleteDestination = (id) => api.delete(`/api/destinations/${id}`);
export const testDestination = (id) => api.post(`/api/destinations/${id}/test`);
export const getKeyringStatus = () => api.get('/api/security/keyring');
export const reencryptCredentials = () => api.post('/api/security/reencrypt-credentials');

export default api;
