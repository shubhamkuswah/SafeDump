import React, { useState, useEffect } from 'react';
import { toast } from 'react-toastify';
import { getDashboardStats, getBackups, getAlertStatus, sendTestAlert } from '../api';
import SystemHealth from '../components/SystemHealth';

function Dashboard() {
  const [stats, setStats] = useState(null);
  const [recentBackups, setRecentBackups] = useState([]);
  const [alertStatus, setAlertStatus] = useState(null);
  const [testingAlert, setTestingAlert] = useState(false);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    loadData();
    const interval = setInterval(loadData, 10000); // Refresh every 10 seconds
    return () => clearInterval(interval);
  }, []);

  const loadData = async () => {
    try {
      const [statsRes, backupsRes, alertsRes] = await Promise.all([
        getDashboardStats(),
        getBackups({ limit: 5, offset: 0 }),
        getAlertStatus(),
      ]);
      setStats(statsRes.data);
      setRecentBackups(backupsRes.data.items || []);
      setAlertStatus(alertsRes.data);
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

  const handleTestAlert = async () => {
    setTestingAlert(true);
    try {
      const res = await sendTestAlert();
      if (!res.data.configured) {
        toast.info(res.data.message);
      } else if (res.data.message.includes('successfully')) {
        toast.success(`🔔 ${res.data.message}`);
      } else {
        toast.warning(`⚠️ ${res.data.message}`);
      }
    } catch (err) {
      toast.error(`❌ ${err.response?.data?.detail || 'Failed to send test alert'}`);
    } finally {
      setTestingAlert(false);
    }
  };

  if (loading) {
    return <div className="container"><div className="loading">Loading...</div></div>;
  }

  return (
    <div className="container">
      <h1>📊 Dashboard</h1>
      
      {/* System Health */}
      <div style={{ marginBottom: '32px' }}>
        <SystemHealth />
      </div>

      {/* Stats Cards */}
      <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(260px, 1fr))', gap: '24px', marginBottom: '32px' }}>
        <div className="card stat-card">
          <div style={{ fontSize: '2.5rem', marginBottom: '0.5rem' }}>💼</div>
          <h3>Backup Profiles</h3>
          <div className="stat-value">
            {stats?.total_profiles || 0}
          </div>
        </div>
        
        <div className="card stat-card">
          <div style={{ fontSize: '2.5rem', marginBottom: '0.5rem' }}>📦</div>
          <h3>Total Backups</h3>
          <div className="stat-value">
            {stats?.total_backups || 0}
          </div>
          <small style={{ color: 'var(--success-color)', fontWeight: 600, fontSize: '0.9rem' }}>
            ✓ {stats?.completed_backups || 0} completed
          </small>
        </div>
        
        <div className="card stat-card">
          <div style={{ fontSize: '2.5rem', marginBottom: '0.5rem' }}>💾</div>
          <h3>Storage Used</h3>
          <div className="stat-value" style={{ fontSize: '2rem' }}>
            {formatBytes(stats?.total_storage_bytes || 0)}
          </div>
        </div>
        
        <div className="card stat-card">
          <div style={{ fontSize: '2.5rem', marginBottom: '0.5rem' }}>📈</div>
          <h3>Success Rate</h3>
          <div className="stat-value">
            {stats?.success_rate || 0}%
          </div>
          <small style={{ color: 'var(--text-secondary)', fontWeight: 600, fontSize: '0.9rem' }}>
            Last 30 days
          </small>
        </div>
      </div>

      {/* Failure Alerts Status */}
      {alertStatus && (
        <div className="card" style={{ marginBottom: '2rem' }}>
          <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: '16px' }}>
            <div>
              <h2 style={{ marginBottom: '0.5rem' }}>🔔 Failure Alerts</h2>
              <div style={{ display: 'flex', gap: '12px', flexWrap: 'wrap', alignItems: 'center' }}>
                <span className={`badge badge-${alertStatus.webhook_configured ? 'success' : 'warning'}`}>
                  {alertStatus.webhook_configured ? `✓ ${alertStatus.webhook_type}` : 'Webhook not set'}
                </span>
                <span className={`badge badge-${alertStatus.email_configured ? 'success' : 'warning'}`}>
                  {alertStatus.email_configured
                    ? `✓ Email (${alertStatus.email_recipient_count} recipient${alertStatus.email_recipient_count === 1 ? '' : 's'})`
                    : 'SMTP email not set'}
                </span>
              </div>
            </div>
            <button
              className="btn btn-secondary"
              onClick={handleTestAlert}
              disabled={testingAlert}
            >
              {testingAlert ? '⏳ Sending...' : '📣 Send Test Alert'}
            </button>
          </div>
        </div>
      )}

      {/* Recent Failures Alert */}
      {stats?.recent_failures && stats.recent_failures.length > 0 && (
        <div style={{ 
          background: 'linear-gradient(135deg, #ffe6e6 0%, #ffcccc 100%)',
          border: '2px solid #ef4444',
          borderRadius: '16px',
          padding: '1.5rem',
          marginBottom: '2rem',
          color: '#c41e3a',
          boxShadow: 'var(--shadow-md)'
        }}>
          <h3 style={{ marginTop: 0, fontSize: '1.25rem', display: 'flex', alignItems: 'center', gap: '0.5rem' }}>
            ⚠️ Recent Failures ({stats.recent_failures.length})
          </h3>
          <ul style={{ marginBottom: 0, paddingLeft: '1.5rem' }}>
            {stats.recent_failures.slice(0, 3).map(failure => (
              <li key={failure.id} style={{ marginBottom: '0.5rem', fontSize: '0.95rem' }}>
                <strong>{failure.profile_name || `Profile ${failure.profile_id}`}</strong> - {failure.error} 
                <span style={{ color: '#999', fontSize: '0.85rem', marginLeft: '0.5rem' }}>
                  ({new Date(failure.created_at).toLocaleString()})
                </span>
              </li>
            ))}
          </ul>
        </div>
      )}

      {/* Next Scheduled Backups */}
      {stats?.next_scheduled_backups && stats.next_scheduled_backups.length > 0 && (
        <div className="card" style={{ marginBottom: '2rem' }}>
          <h2 style={{ display: 'flex', alignItems: 'center', gap: '0.5rem' }}>
            ⏰ Next Scheduled Backups
          </h2>
          <div style={{ overflowX: 'auto' }}>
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
                      <span className="badge badge-info" style={{ 
                        fontSize: '0.9rem',
                        padding: '0.5rem 1rem'
                      }}>
                        ⏱️ {formatNextRun(job.next_run)}
                      </span>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}

      <div className="card">
        <h2 style={{ display: 'flex', alignItems: 'center', gap: '0.5rem' }}>
          📋 Recent Backups
        </h2>
        {recentBackups.length === 0 ? (
          <div className="empty-state">
            <div style={{ fontSize: '4rem', marginBottom: '1rem' }}>📦</div>
            <h3>No backups yet</h3>
            <p>Create a backup profile and run your first backup</p>
          </div>
        ) : (
          <div style={{ overflowX: 'auto' }}>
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
                    <td><strong>#{backup.id}</strong></td>
                    <td>Profile {backup.profile_id}</td>
                    <td>
                      <span className={`badge badge-${
                        backup.status === 'completed' ? 'success' :
                        backup.status === 'failed' ? 'danger' :
                        backup.status === 'in_progress' ? 'warning' : 'info'
                      }`}>
                        {backup.status === 'completed' ? '✓' : backup.status === 'failed' ? '✗' : '⏳'} {backup.status}
                      </span>
                    </td>
                    <td><strong>{backup.file_size ? `${(backup.file_size / 1024 / 1024).toFixed(2)} MB` : '-'}</strong></td>
                    <td style={{ color: 'var(--text-secondary)' }}>{new Date(backup.created_at).toLocaleString()}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>
    </div>
  );
}

export default Dashboard;
