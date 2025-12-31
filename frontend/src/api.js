import axios from 'axios';

const API_URL = process.env.REACT_APP_API_URL || 'http://localhost:8000';

const api = axios.create({
  baseURL: API_URL,
});

// Add token to requests
api.interceptors.request.use((config) => {
  const token = localStorage.getItem('token');
  if (token) {
    config.headers.Authorization = `Bearer ${token}`;
  }
  return config;
});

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
export const deleteProfile = (id) => api.delete(`/api/profiles/${id}`);
export const testConnection = (data) => api.post('/api/profiles/test-connection', data);
export const cloneProfile = (id) => api.post(`/api/profiles/${id}/clone`);
export const pauseSchedule = (id) => api.post(`/api/profiles/${id}/pause`);
export const resumeSchedule = (id) => api.post(`/api/profiles/${id}/resume`);

// Backups
export const getBackups = (profileId, limit = 25, offset = 0) => {
  const params = { limit, offset };
  if (profileId) params.profile_id = profileId;
  return api.get('/api/backups', { params });
};
export const createBackup = (profileId) => api.post('/api/backups', { profile_id: profileId });
export const deleteBackup = (id) => api.delete(`/api/backups/${id}`);
export const downloadBackup = (id) => api.get(`/api/backups/${id}/download`, {
  responseType: 'blob'  // Important for binary file download
});
export const updateBackupNotes = (id, notes) => api.patch(`/api/backups/${id}/notes`, notes, {
  headers: { 'Content-Type': 'application/json' },
  params: { notes }
});

// Restores
export const getRestores = (limit = 25, offset = 0) => api.get('/api/restores', {
  params: { limit, offset }
});
export const createRestore = (data) => api.post('/api/restores', data);

// Dashboard
export const getDashboardStats = () => api.get('/api/dashboard/stats');

export default api;
