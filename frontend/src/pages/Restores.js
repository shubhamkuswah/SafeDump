import React, { useState, useEffect } from 'react';
import { getRestores } from '../api';

function Restores() {
  const [restores, setRestores] = useState([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');

  const fetchRestores = async () => {
    try {
      const response = await getRestores();
      setRestores(response.data);
      setError('');
    } catch (err) {
      setError(err.response?.data?.detail || 'Failed to fetch restores');
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    fetchRestores();
    // Auto-refresh every 5 seconds to show progress
    const interval = setInterval(fetchRestores, 5000);
    return () => clearInterval(interval);
  }, []);

  const getStatusBadge = (status) => {
    const statusColors = {
      PENDING: '#fbbf24',
      IN_PROGRESS: '#3b82f6',
      COMPLETED: '#10b981',
      FAILED: '#ef4444'
    };
    return (
      <span style={{
        padding: '4px 8px',
        borderRadius: '4px',
        backgroundColor: statusColors[status] || '#6b7280',
        color: 'white',
        fontSize: '12px',
        fontWeight: 'bold'
      }}>
        {status}
      </span>
    );
  };

  const formatDate = (dateString) => {
    if (!dateString) return 'N/A';
    return new Date(dateString).toLocaleString();
  };

  if (loading) {
    return <div className="container">Loading restores...</div>;
  }

  return (
    <div className="container">
      <div className="header">
        <h1>Restore History</h1>
      </div>

      {error && <div className="alert alert-error">{error}</div>}

      {restores.length === 0 ? (
        <div className="card">
          <p>No restore operations found. Start a restore from the Backups page.</p>
        </div>
      ) : (
        <div className="card">
          <table className="table">
            <thead>
              <tr>
                <th>ID</th>
                <th>Backup ID</th>
                <th>Target Host</th>
                <th>Target Database</th>
                <th>Status</th>
                <th>Created</th>
                <th>Completed</th>
                <th>Error</th>
              </tr>
            </thead>
            <tbody>
              {restores.map((restore) => (
                <tr key={restore.id}>
                  <td>{restore.id}</td>
                  <td>{restore.backup_id}</td>
                  <td>{restore.target_host}:{restore.target_port}</td>
                  <td>{restore.target_database}</td>
                  <td>{getStatusBadge(restore.status)}</td>
                  <td>{formatDate(restore.created_at)}</td>
                  <td>{formatDate(restore.completed_at)}</td>
                  <td style={{ color: restore.error_message ? '#ef4444' : 'inherit' }}>
                    {restore.error_message || '-'}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}

      <div style={{ marginTop: '20px', color: '#6b7280', fontSize: '14px' }}>
        Auto-refreshing every 5 seconds...
      </div>
    </div>
  );
}

export default Restores;
