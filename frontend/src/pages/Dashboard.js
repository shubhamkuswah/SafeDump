import React, { useState, useEffect } from 'react';
import { getDashboardStats, getBackups } from '../api';

function Dashboard() {
  const [stats, setStats] = useState(null);
  const [recentBackups, setRecentBackups] = useState([]);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    loadData();
    const interval = setInterval(loadData, 10000); // Refresh every 10 seconds
    return () => clearInterval(interval);
  }, []);

  const loadData = async () => {
    try {
      const [statsRes, backupsRes] = await Promise.all([
        getDashboardStats(),
        getBackups()
      ]);
      setStats(statsRes.data);
      setRecentBackups(backupsRes.data.slice(0, 5));
    } catch (err) {
      console.error('Failed to load dashboard data', err);
    } finally {
      setLoading(false);
    }
  };

  const formatBytes = (bytes) => {
    if (!bytes) return '0 B';
    const k = 1024;
    const sizes = ['B', 'KB', 'MB', 'GB', 'TB'];
    const i = Math.floor(Math.log(bytes) / Math.log(k));
    return `${(bytes / Math.pow(k, i)).toFixed(2)} ${sizes[i]}`;
  };

  const formatNextRun = (isoString) => {
    const date = new Date(isoString);
    const now = new Date();
    const diff = date - now;
    
    if (diff < 0) return 'Overdue';
    
    const hours = Math.floor(diff / (1000 * 60 * 60));
    const minutes = Math.floor((diff % (1000 * 60 * 60)) / (1000 * 60));
    
    if (hours > 24) {
      return `in ${Math.floor(hours / 24)}d ${hours % 24}h`;
    } else if (hours > 0) {
      return `in ${hours}h ${minutes}m`;
    } else {
      return `in ${minutes}m`;
    }
  };

  if (loading) {
    return <div className="container"><div className="loading">Loading...</div></div>;
  }

  return (
    <div className="container">
      <h1>Dashboard</h1>
      
      {/* Stats Cards */}
      <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(250px, 1fr))', gap: '20px', marginBottom: '30px' }}>
        <div className="card">
          <h3>Backup Profiles</h3>
          <div style={{ fontSize: '32px', fontWeight: 'bold', color: '#007bff' }}>
            {stats?.total_profiles || 0}
          </div>
        </div>
        
        <div className="card">
          <h3>Total Backups</h3>
          <div style={{ fontSize: '32px', fontWeight: 'bold', color: '#6c757d' }}>
            {stats?.total_backups || 0}
          </div>
          <small style={{ color: '#28a745' }}>
            ✓ {stats?.completed_backups || 0} completed
          </small>
        </div>
        
        <div className="card">
          <h3>Storage Used</h3>
          <div style={{ fontSize: '32px', fontWeight: 'bold', color: '#17a2b8' }}>
            {formatBytes(stats?.total_storage_bytes || 0)}
          </div>
        </div>
        
        <div className="card">
          <h3>Success Rate</h3>
          <div style={{ fontSize: '32px', fontWeight: 'bold', color: '#28a745' }}>
            {stats?.success_rate || 0}%
          </div>
          <small style={{ color: '#6c757d' }}>Last 30 days</small>
        </div>
      </div>

      {/* Recent Failures Alert */}
      {stats?.recent_failures && stats.recent_failures.length > 0 && (
        <div style={{ 
          backgroundColor: '#f8d7da', 
          border: '1px solid #f5c6cb', 
          borderRadius: '4px', 
          padding: '15px', 
          marginBottom: '20px',
          color: '#721c24'
        }}>
          <h3 style={{ marginTop: 0, fontSize: '18px' }}>⚠️ Recent Failures ({stats.recent_failures.length})</h3>
          <ul style={{ marginBottom: 0 }}>
            {stats.recent_failures.slice(0, 3).map(failure => (
              <li key={failure.id}>
                Profile {failure.profile_id} - {failure.error} ({new Date(failure.created_at).toLocaleString()})
              </li>
            ))}
          </ul>
        </div>
      )}

      {/* Next Scheduled Backups */}
      {stats?.next_scheduled_backups && stats.next_scheduled_backups.length > 0 && (
        <div className="card" style={{ marginBottom: '20px' }}>
          <h2>Next Scheduled Backups</h2>
          <table className="table">
            <thead>
              <tr>
                <th>Profile</th>
                <th>Next Run</th>
                <th>Countdown</th>
              </tr>
            </thead>
            <tbody>
              {stats.next_scheduled_backups.map(job => (
                <tr key={job.profile_id}>
                  <td><strong>{job.profile_name}</strong></td>
                  <td>{new Date(job.next_run).toLocaleString()}</td>
                  <td>
                    <span style={{ 
                      backgroundColor: '#e7f3ff', 
                      padding: '4px 8px', 
                      borderRadius: '4px',
                      color: '#004085',
                      fontWeight: 'bold'
                    }}>
                      {formatNextRun(job.next_run)}
                    </span>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}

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
