import React, { useState, useEffect } from 'react';
import { getProfiles, getBackups } from '../api';

function Dashboard() {
  const [profiles, setProfiles] = useState([]);
  const [backups, setBackups] = useState([]);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    loadData();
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
      console.error('Failed to load dashboard data', err);
    } finally {
      setLoading(false);
    }
  };

  if (loading) {
    return <div className="container"><div className="loading">Loading...</div></div>;
  }

  const recentBackups = backups.slice(0, 5);
  const completedBackups = backups.filter(b => b.status === 'completed').length;
  const failedBackups = backups.filter(b => b.status === 'failed').length;

  return (
    <div className="container">
      <h1>Dashboard</h1>
      
      <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(250px, 1fr))', gap: '20px', marginBottom: '30px' }}>
        <div className="card">
          <h3>Backup Profiles</h3>
          <div style={{ fontSize: '32px', fontWeight: 'bold', color: '#007bff' }}>{profiles.length}</div>
        </div>
        
        <div className="card">
          <h3>Total Backups</h3>
          <div style={{ fontSize: '32px', fontWeight: 'bold', color: '#28a745' }}>{backups.length}</div>
        </div>
        
        <div className="card">
          <h3>Completed</h3>
          <div style={{ fontSize: '32px', fontWeight: 'bold', color: '#28a745' }}>{completedBackups}</div>
        </div>
        
        <div className="card">
          <h3>Failed</h3>
          <div style={{ fontSize: '32px', fontWeight: 'bold', color: '#dc3545' }}>{failedBackups}</div>
        </div>
      </div>

      <div className="card">
        <h2>Recent Backups</h2>
        {recentBackups.length === 0 ? (
          <div className="empty-state">
            <h3>No backups yet</h3>
            <p>Create a backup profile and run your first backup</p>
          </div>
        ) : (
          <table className="table">
            <thead>
              <tr>
                <th>ID</th>
                <th>Profile ID</th>
                <th>Status</th>
                <th>Size</th>
                <th>Created</th>
              </tr>
            </thead>
            <tbody>
              {recentBackups.map(backup => (
                <tr key={backup.id}>
                  <td>{backup.id}</td>
                  <td>{backup.profile_id}</td>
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
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </div>
    </div>
  );
}

export default Dashboard;
