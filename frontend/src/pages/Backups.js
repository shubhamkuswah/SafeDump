import React, { useState, useEffect } from 'react';
import { getProfiles, getBackups, createBackup, deleteBackup, createRestore } from '../api';

function Backups() {
  const [profiles, setProfiles] = useState([]);
  const [backups, setBackups] = useState([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');
  const [success, setSuccess] = useState('');
  const [showRestoreForm, setShowRestoreForm] = useState(false);
  const [selectedBackup, setSelectedBackup] = useState(null);
  
  const [restoreData, setRestoreData] = useState({
    target_host: '',
    target_port: 5432,
    target_database: '',
    target_username: '',
    target_password: '',
  });

  useEffect(() => {
    loadData();
    const interval = setInterval(loadData, 5000); // Refresh every 5 seconds
    return () => clearInterval(interval);
  }, []);

  const loadData = async () => {
    try {
      const [profilesRes, backupsRes] = await Promise.all([
        getProfiles(),
        getBackups()
      ]);
      setProfiles(profilesRes.data);
      setBackups(backupsRes.data);
    } catch (err) {
      setError('Failed to load data');
    } finally {
      setLoading(false);
    }
  };

  const handleCreateBackup = async (profileId) => {
    setError('');
    setSuccess('');

    try {
      await createBackup(profileId);
      setSuccess('Backup started successfully');
      loadData();
    } catch (err) {
      setError(err.response?.data?.detail || 'Failed to start backup');
    }
  };

  const handleDeleteBackup = async (id) => {
    if (!window.confirm('Are you sure you want to delete this backup?')) return;

    try {
      await deleteBackup(id);
      setSuccess('Backup deleted successfully');
      loadData();
    } catch (err) {
      setError('Failed to delete backup');
    }
  };

  const handleRestore = async (e) => {
    e.preventDefault();
    setError('');
    setSuccess('');

    try {
      await createRestore({
        backup_id: selectedBackup.id,
        ...restoreData
      });
      setSuccess('Restore started successfully');
      setShowRestoreForm(false);
      setSelectedBackup(null);
      setRestoreData({
        target_host: '',
        target_port: 5432,
        target_database: '',
        target_username: '',
        target_password: '',
      });
    } catch (err) {
      setError(err.response?.data?.detail || 'Failed to start restore');
    }
  };

  if (loading) {
    return <div className="container"><div className="loading">Loading...</div></div>;
  }

  return (
    <div className="container">
      <h1>Backups</h1>

      {error && <div className="error">{error}</div>}
      {success && <div className="success">{success}</div>}

      {showRestoreForm && selectedBackup && (
        <div className="card">
          <h2>Restore Backup #{selectedBackup.id}</h2>
          <form onSubmit={handleRestore}>
            <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: '16px' }}>
              <div className="form-group">
                <label>Target Host</label>
                <input
                  type="text"
                  value={restoreData.target_host}
                  onChange={(e) => setRestoreData({ ...restoreData, target_host: e.target.value })}
                  required
                />
              </div>

              <div className="form-group">
                <label>Target Port</label>
                <input
                  type="number"
                  value={restoreData.target_port}
                  onChange={(e) => setRestoreData({ ...restoreData, target_port: parseInt(e.target.value) })}
                  required
                />
              </div>
            </div>

            <div className="form-group">
              <label>Target Database</label>
              <input
                type="text"
                value={restoreData.target_database}
                onChange={(e) => setRestoreData({ ...restoreData, target_database: e.target.value })}
                required
              />
            </div>

            <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: '16px' }}>
              <div className="form-group">
                <label>Target Username</label>
                <input
                  type="text"
                  value={restoreData.target_username}
                  onChange={(e) => setRestoreData({ ...restoreData, target_username: e.target.value })}
                  required
                />
              </div>

              <div className="form-group">
                <label>Target Password</label>
                <input
                  type="password"
                  value={restoreData.target_password}
                  onChange={(e) => setRestoreData({ ...restoreData, target_password: e.target.value })}
                  required
                />
              </div>
            </div>

            <div style={{ display: 'flex', gap: '10px' }}>
              <button type="submit" className="btn btn-success">Start Restore</button>
              <button
                type="button"
                className="btn btn-secondary"
                onClick={() => {
                  setShowRestoreForm(false);
                  setSelectedBackup(null);
                }}
              >
                Cancel
              </button>
            </div>
          </form>
        </div>
      )}

      {profiles.map(profile => {
        const profileBackups = backups.filter(b => b.profile_id === profile.id);
        
        return (
          <div key={profile.id} className="card">
            <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: '16px' }}>
              <h2>{profile.name}</h2>
              <button
                className="btn btn-primary"
                onClick={() => handleCreateBackup(profile.id)}
              >
                + Create Backup
              </button>
            </div>

            {profileBackups.length === 0 ? (
              <div className="empty-state">
                <p>No backups yet for this profile</p>
              </div>
            ) : (
              <table className="table">
                <thead>
                  <tr>
                    <th>ID</th>
                    <th>Status</th>
                    <th>Size</th>
                    <th>Created</th>
                    <th>Completed</th>
                    <th>Error</th>
                    <th>Actions</th>
                  </tr>
                </thead>
                <tbody>
                  {profileBackups.map(backup => (
                    <tr key={backup.id}>
                      <td>{backup.id}</td>
                      <td>
                        <span className={`badge badge-${
                          backup.status === 'completed' ? 'success' :
                          backup.status === 'failed' ? 'danger' :
                          backup.status === 'in_progress' ? 'warning' : 'info'
                        }`}>
                          {backup.status}
                        </span>
                      </td>
                      <td>{backup.file_size ? `${(backup.file_size / 1024 / 1024).toFixed(2)} MB` : '-'}</td>
                      <td>{new Date(backup.created_at).toLocaleString()}</td>
                      <td>{backup.completed_at ? new Date(backup.completed_at).toLocaleString() : '-'}</td>
                      <td style={{ maxWidth: '300px', fontSize: '12px', color: '#dc3545' }}>
                        {backup.error_message || '-'}
                      </td>
                      <td>
                        <div style={{ display: 'flex', gap: '8px' }}>
                          {backup.status === 'completed' && (
                            <button
                              className="btn btn-success"
                              onClick={() => {
                                setSelectedBackup(backup);
                                setShowRestoreForm(true);
                              }}
                              style={{ padding: '6px 12px' }}
                            >
                              Restore
                            </button>
                          )}
                          <button
                            className="btn btn-danger"
                            onClick={() => handleDeleteBackup(backup.id)}
                            style={{ padding: '6px 12px' }}
                          >
                            Delete
                          </button>
                        </div>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            )}
          </div>
        );
      })}

      {profiles.length === 0 && (
        <div className="card">
          <div className="empty-state">
            <h3>No profiles yet</h3>
            <p>Create a backup profile first to start creating backups</p>
          </div>
        </div>
      )}
    </div>
  );
}

export default Backups;
