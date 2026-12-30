import React, { useState, useEffect } from 'react';
import { toast } from 'react-toastify';
import {
  getProfiles,
  createProfile,
  updateProfile,
  deleteProfile,
  testConnection,
  cloneProfile,
  pauseSchedule,
  resumeSchedule,
} from '../api';

function Profiles() {
  const [profiles, setProfiles] = useState([]);
  const [loading, setLoading] = useState(true);
  const [showForm, setShowForm] = useState(false);
  const [editingProfile, setEditingProfile] = useState(null);
  const [error, setError] = useState('');
  const [success, setSuccess] = useState('');
  const [scheduleType, setScheduleType] = useState('manual');
  const [testingConnection, setTestingConnection] = useState(false);
  const [connectionTestResult, setConnectionTestResult] = useState(null);
  
  const [formData, setFormData] = useState({
    name: '',
    database_type: 'postgresql',
    host: '',
    port: 5432,
    database_name: '',
    username: '',
    password: '',
    schedule_cron: '',
    retention_days: 30,
    compression: true,
    encryption: false,
  });

  const schedulePresets = {
    'manual': { label: 'Manual Only', cron: '' },
    'hourly': { label: 'Hourly', cron: '0 * * * *' },
    'every_6h': { label: 'Every 6 Hours', cron: '0 */6 * * *' },
    'every_12h': { label: 'Every 12 Hours', cron: '0 */12 * * *' },
    'daily_2am': { label: 'Daily at 2 AM', cron: '0 2 * * *' },
    'daily_midnight': { label: 'Daily at Midnight', cron: '0 0 * * *' },
    'weekly': { label: 'Weekly (Sunday 2 AM)', cron: '0 2 * * 0' },
    'monthly': { label: 'Monthly (1st day, 2 AM)', cron: '0 2 1 * *' },
    'custom': { label: 'Custom Expression', cron: null }
  };

  useEffect(() => {
    loadProfiles();
  }, []);

  const detectScheduleType = (cronExpression) => {
    if (!cronExpression) return 'manual';
    for (const [key, preset] of Object.entries(schedulePresets)) {
      if (preset.cron === cronExpression) return key;
    }
    return 'custom';
  };

  const handleScheduleTypeChange = (type) => {
    setScheduleType(type);
    if (type !== 'custom') {
      setFormData({ ...formData, schedule_cron: schedulePresets[type].cron });
    }
  };

  const loadProfiles = async () => {
    try {
      const response = await getProfiles();
      setProfiles(response.data);
    } catch (err) {
      const errorMsg = 'Failed to load profiles';
      setError(errorMsg);
      toast.error(`❌ ${errorMsg}`);
    } finally {
      setLoading(false);
    }
  };

  const handleTestConnection = async () => {
    setTestingConnection(true);
    setConnectionTestResult(null);
    
    try {
      const payload = editingProfile
        ? { ...formData, profile_id: editingProfile.id }
        : formData;
      const response = await testConnection(payload);
      setConnectionTestResult(response.data);
      if (response.data.success) {
        toast.success('✅ Connection successful!');
      } else {
        toast.error(`❌ ${response.data.message}`);
      }
    } catch (err) {
      const errorMsg = err.response?.data?.detail || 'Connection test failed';
      setConnectionTestResult({
        success: false,
        message: errorMsg
      });
      toast.error(`❌ ${errorMsg}`);
    } finally {
      setTestingConnection(false);
    }
  };

  const handleSubmit = async (e) => {
    e.preventDefault();
    setError('');
    setSuccess('');

    try {
      if (editingProfile) {
        await updateProfile(editingProfile.id, formData);
        const successMsg = 'Profile updated successfully';
        setSuccess(successMsg);
        toast.success(`✅ ${successMsg}`);
      } else {
        await createProfile(formData);
        const successMsg = 'Profile created successfully';
        setSuccess(successMsg);
        toast.success(`✨ ${successMsg}`);
      }
      setShowForm(false);
      setEditingProfile(null);
      setScheduleType('manual');
      setConnectionTestResult(null);
      loadProfiles();
      setFormData({
        name: '',
        database_type: 'postgresql',
        host: '',
        port: 5432,
        database_name: '',
        username: '',
        password: '',
        schedule_cron: '',
        retention_days: 30,
        compression: true,
        encryption: false,
      });
    } catch (err) {
      const errorMsg = err.response?.data?.detail || `Failed to ${editingProfile ? 'update' : 'create'} profile`;
      setError(errorMsg);
      toast.error(`❌ ${errorMsg}`);
    }
  };

  const handleEdit = (profile) => {
    setEditingProfile(profile);
    const detectedType = detectScheduleType(profile.schedule_cron);
    setScheduleType(detectedType);
    setFormData({
      name: profile.name,
      database_type: profile.database_type,
      host: profile.host,
      port: profile.port,
      database_name: profile.database_name,
      username: profile.username,
      password: '', // Don't populate password for security
      schedule_cron: profile.schedule_cron || '',
      retention_days: profile.retention_days,
      compression: profile.compression ?? true,
      encryption: profile.encryption ?? false,
    });
    setShowForm(true);
  };

  const handleCancelEdit = () => {
    setShowForm(false);
    setEditingProfile(null);
    setScheduleType('manual');
    setConnectionTestResult(null);
    setFormData({
      name: '',
      database_type: 'postgresql',
      host: '',
      port: 5432,
      database_name: '',
      username: '',
      password: '',
      schedule_cron: '',
      retention_days: 30,
      compression: true,
      encryption: false,
    });
  };

  const handleDelete = async (id) => {
    if (!window.confirm('Are you sure you want to delete this profile?')) return;

    try {
      await deleteProfile(id);
      const successMsg = 'Profile deleted successfully';
      setSuccess(successMsg);
      toast.success(`🗑️ ${successMsg}`);
      loadProfiles();
    } catch (err) {
      const errorMsg = 'Failed to delete profile';
      setError(errorMsg);
      toast.error(`❌ ${errorMsg}`);
    }
  };

  const handleClone = async (id) => {
    try {
      await cloneProfile(id);
      const successMsg = 'Profile cloned successfully';
      setSuccess(successMsg);
      toast.success(`📋 ${successMsg}`);
      loadProfiles();
    } catch (err) {
      const errorMsg = 'Failed to clone profile';
      setError(errorMsg);
      toast.error(`❌ ${errorMsg}`);
    }
  };

  const handlePauseResume = async (id, isPaused) => {
    try {
      if (isPaused) {
        await resumeSchedule(id);
        const successMsg = 'Schedule resumed successfully';
        setSuccess(successMsg);
        toast.success(`▶️ ${successMsg}`);
      } else {
        await pauseSchedule(id);
        const successMsg = 'Schedule paused successfully';
        setSuccess(successMsg);
        toast.info(`⏸️ ${successMsg}`);
      }
      loadProfiles();
    } catch (err) {
      const errorMsg = `Failed to ${isPaused ? 'resume' : 'pause'} schedule`;
      setError(errorMsg);
      toast.error(`❌ ${errorMsg}`);
    }
  };

  if (loading) {
    return <div className="container"><div className="loading">Loading...</div></div>;
  }

  return (
    <div className="container">
      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: '24px' }}>
        <h1>💼 Backup Profiles</h1>
        <button className="btn btn-primary" onClick={() => showForm ? handleCancelEdit() : setShowForm(true)}>
          {showForm ? '✖ Cancel' : '➕ New Profile'}
        </button>
      </div>

      {/* Stats Cards */}
      <div style={{ 
        display: 'grid', 
        gridTemplateColumns: 'repeat(auto-fit, minmax(200px, 1fr))', 
        gap: '20px', 
        marginBottom: '24px' 
      }}>
        <div className="stat-card">
          <div className="stat-label">Total Profiles</div>
          <div className="stat-value">{profiles.length}</div>
        </div>
        <div className="stat-card">
          <div className="stat-label">Active Schedules</div>
          <div className="stat-value">
            {profiles.filter(p => p.schedule_cron && !p.is_paused).length}
          </div>
        </div>
        <div className="stat-card">
          <div className="stat-label">Paused Schedules</div>
          <div className="stat-value">
            {profiles.filter(p => p.is_paused).length}
          </div>
        </div>
        <div className="stat-card">
          <div className="stat-label">Manual Only</div>
          <div className="stat-value">
            {profiles.filter(p => !p.schedule_cron).length}
          </div>
        </div>
      </div>

      {error && <div className="error">{error}</div>}
      {success && <div className="success">{success}</div>}

      {showForm && (
        <div className="card">
          <h2>{editingProfile ? '✏️ Edit Backup Profile' : '➕ Create Backup Profile'}</h2>
          <form onSubmit={handleSubmit}>
            <div className="form-group">
              <label>Profile Name</label>
              <input
                type="text"
                value={formData.name}
                onChange={(e) => setFormData({ ...formData, name: e.target.value })}
                required
              />
            </div>

            <div className="form-group">
              <label>Database Type</label>
              <select
                value={formData.database_type}
                onChange={(e) => setFormData({ ...formData, database_type: e.target.value })}
              >
                <option value="postgresql">PostgreSQL</option>
                <option value="mysql">MySQL</option>
                <option value="mariadb">MariaDB</option>
              </select>
            </div>

            <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: '16px' }}>
              <div className="form-group">
                <label>Host</label>
                <input
                  type="text"
                  value={formData.host}
                  onChange={(e) => setFormData({ ...formData, host: e.target.value })}
                  placeholder="host.docker.internal or database hostname/IP"
                  required
                />
                <small style={{ color: '#666', fontSize: '12px' }}>
                  Use <code>host.docker.internal</code> for databases running on your host machine
                </small>
              </div>

              <div className="form-group">
                <label>Port</label>
                <input
                  type="number"
                  value={formData.port}
                  onChange={(e) => setFormData({ ...formData, port: parseInt(e.target.value) })}
                  required
                />
              </div>
            </div>

            <div className="form-group">
              <label>Database Name</label>
              <input
                type="text"
                value={formData.database_name}
                onChange={(e) => setFormData({ ...formData, database_name: e.target.value })}
                required
              />
            </div>

            <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: '16px' }}>
              <div className="form-group">
                <label>Username</label>
                <input
                  type="text"
                  value={formData.username}
                  onChange={(e) => setFormData({ ...formData, username: e.target.value })}
                  required
                />
              </div>

              <div className="form-group">
                <label>Password</label>
                <input
                  type="password"
                  value={formData.password}
                  onChange={(e) => setFormData({ ...formData, password: e.target.value })}
                  required={!editingProfile}
                  placeholder={editingProfile ? "Leave blank to keep current password" : ""}
                />
              </div>
            </div>

            {/* Test Connection Section */}
            <div style={{ 
              backgroundColor: 'rgba(102, 126, 234, 0.05)', 
              padding: '20px', 
              borderRadius: '12px', 
              marginBottom: '24px',
              border: '1px solid rgba(102, 126, 234, 0.1)'
            }}>
              <div style={{ display: 'flex', alignItems: 'center', gap: '15px' }}>
                <button
                  type="button"
                  className="btn btn-secondary"
                  onClick={handleTestConnection}
                  disabled={testingConnection || !formData.host || !formData.username || (!formData.password && !editingProfile)}
                  style={{ flex: 0, whiteSpace: 'nowrap' }}
                >
                  {testingConnection ? '⏳ Testing...' : '🔌 Test Connection'}
                </button>
                
                {connectionTestResult && (
                  <div style={{
                    padding: '10px 16px',
                    borderRadius: '8px',
                    backgroundColor: connectionTestResult.success ? 'rgba(16, 185, 129, 0.1)' : 'rgba(239, 68, 68, 0.1)',
                    border: `1px solid ${connectionTestResult.success ? 'rgba(16, 185, 129, 0.3)' : 'rgba(239, 68, 68, 0.3)'}`,
                    color: connectionTestResult.success ? '#059669' : '#dc2626',
                    flex: 1,
                    fontSize: '14px',
                    fontWeight: '500'
                  }}>
                    {connectionTestResult.success ? '✓' : '✗'} {connectionTestResult.message}
                  </div>
                )}
              </div>
              <small style={{ color: 'rgba(0,0,0,0.5)', marginTop: '10px', display: 'block' }}>
                💡 Test the connection before saving to ensure credentials are correct
              </small>
            </div>

            <div className="form-group">
              <label>Backup Schedule</label>
              <select
                value={scheduleType}
                onChange={(e) => handleScheduleTypeChange(e.target.value)}
              >
                {Object.entries(schedulePresets).map(([key, preset]) => (
                  <option key={key} value={key}>{preset.label}</option>
                ))}
              </select>
              
              {scheduleType === 'custom' && (
                <div style={{ marginTop: '8px' }}>
                  <input
                    type="text"
                    value={formData.schedule_cron}
                    onChange={(e) => setFormData({ ...formData, schedule_cron: e.target.value })}
                    placeholder="Enter cron expression (e.g., 0 2 * * *)"
                    style={{ width: '100%' }}
                  />
                  <small style={{ color: '#6b7280', fontSize: '12px', marginTop: '4px', display: 'block' }}>
                    Format: <code>minute hour day month weekday</code> - 
                    Example: <code>0 2 * * *</code> = daily at 2 AM
                  </small>
                </div>
              )}
              
              {scheduleType !== 'manual' && scheduleType !== 'custom' && (
                <small style={{ color: '#6b7280', fontSize: '12px', marginTop: '4px', display: 'block' }}>
                  Cron: <code>{schedulePresets[scheduleType].cron}</code>
                </small>
              )}
            </div>

            <div className="form-group">
              <label>Retention Policy</label>
              <select
                value={formData.retention_days}
                onChange={(e) => setFormData({ ...formData, retention_days: parseInt(e.target.value) })}
                required
              >
                <option value="0">Keep Forever</option>
                <option value="7">7 Days (1 Week)</option>
                <option value="30">30 Days (1 Month)</option>
                <option value="90">90 Days (3 Months)</option>
                <option value="180">180 Days (6 Months)</option>
                <option value="365">365 Days (1 Year)</option>
              </select>
            </div>

            <div style={{ display: 'flex', gap: '24px', flexWrap: 'wrap', marginBottom: '24px' }}>
              <label style={{ display: 'flex', alignItems: 'center', gap: '8px', cursor: 'pointer', fontWeight: 600 }}>
                <input
                  type="checkbox"
                  checked={formData.compression}
                  onChange={(e) => setFormData({ ...formData, compression: e.target.checked })}
                  style={{ width: 'auto' }}
                />
                📦 Compress backups (gzip)
              </label>

              <label style={{ display: 'flex', alignItems: 'center', gap: '8px', cursor: 'pointer', fontWeight: 600 }}>
                <input
                  type="checkbox"
                  checked={formData.encryption}
                  onChange={(e) => setFormData({ ...formData, encryption: e.target.checked })}
                  style={{ width: 'auto' }}
                />
                🔒 Encrypt backups at rest (AES-256-GCM)
              </label>
            </div>

            <button type="submit" className="btn btn-primary">
              {editingProfile ? '💾 Update Profile' : '✨ Create Profile'}
            </button>
          </form>
        </div>
      )}

      <div className="card">
        {profiles.length === 0 ? (
          <div className="empty-state">
            <div style={{ fontSize: '48px', marginBottom: '16px' }}>💼</div>
            <h3>No profiles yet</h3>
            <p>Create your first backup profile to get started</p>
          </div>
        ) : (
          <table className="table">
            <thead>
              <tr>
                <th>Name</th>
                <th>Type</th>
                <th>Host</th>
                <th>Database</th>
                <th>Schedule</th>
                <th>Retention</th>
                <th>Actions</th>
              </tr>
            </thead>
            <tbody>
              {profiles.map(profile => (
                <tr key={profile.id}>
                  <td>
                    <strong>{profile.name}</strong>
                    {profile.encryption && (
                      <span
                        className="badge badge-info"
                        style={{ marginLeft: '8px', padding: '2px 8px', fontSize: '11px' }}
                        title="AES-256-GCM encryption at rest enabled"
                      >
                        🔒 Encrypted
                      </span>
                    )}
                  </td>
                  <td>{profile.database_type}</td>
                  <td>{profile.host}:{profile.port}</td>
                  <td>{profile.database_name}</td>
                  <td>
                    {(() => {
                      if (!profile.schedule_cron) {
                        return <span style={{ color: '#6b7280' }}>Manual only</span>;
                      }
                      const type = detectScheduleType(profile.schedule_cron);
                      const preset = schedulePresets[type];
                      return (
                        <div style={{ display: 'flex', alignItems: 'center', gap: '8px' }}>
                          <div>
                            <span style={{ color: profile.is_paused ? '#dc3545' : '#10b981', fontWeight: '500' }}>
                              {profile.is_paused ? '⏸️ Paused' : preset.label}
                            </span>
                            <br />
                            <span style={{ color: '#6b7280', fontFamily: 'monospace', fontSize: '11px' }}>
                              {profile.schedule_cron}
                            </span>
                          </div>
                          <button
                            className={`btn ${profile.is_paused ? 'btn-success' : 'btn-warning'}`}
                            onClick={() => handlePauseResume(profile.id, profile.is_paused)}
                            style={{ padding: '4px 8px', fontSize: '12px' }}
                            title={profile.is_paused ? 'Resume schedule' : 'Pause schedule'}
                          >
                            {profile.is_paused ? '▶️' : '⏸️'}
                          </button>
                        </div>
                      );
                    })()}
                  </td>
                  <td>
                    {profile.retention_days === 0 ? 'Keep Forever' : `${profile.retention_days} days`}
                  </td>
                  <td>
                    <div style={{ display: 'flex', gap: '8px', flexWrap: 'wrap' }}>
                      <button
                        className="btn btn-primary"
                        onClick={() => handleEdit(profile)}
                        style={{ padding: '6px 12px', fontSize: '13px' }}
                      >
                        ✏️ Edit
                      </button>
                      <button
                        className="btn btn-secondary"
                        onClick={() => handleClone(profile.id)}
                        style={{ padding: '6px 12px', fontSize: '13px' }}
                        title="Clone this profile"
                      >
                        📋 Clone
                      </button>
                      <button
                        className="btn btn-danger"
                        onClick={() => handleDelete(profile.id)}
                        style={{ padding: '6px 12px', fontSize: '13px' }}
                      >
                        🗑️ Delete
                      </button>
                    </div>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </div>
    </div>
  );
}

export default Profiles;
