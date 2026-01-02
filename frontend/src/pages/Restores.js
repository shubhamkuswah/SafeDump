import React, { useState, useEffect } from 'react';
import { toast } from 'react-toastify';
import { getRestores } from '../api';

function Restores() {
  const [restores, setRestores] = useState([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');
  
  // Pagination state
  const [currentPage, setCurrentPage] = useState(1);
  const [pageSize, setPageSize] = useState(25);
  const [totalRestores, setTotalRestores] = useState(0);

  const fetchRestores = async () => {
    try {
      const offset = (currentPage - 1) * pageSize;
      const response = await getRestores(pageSize, offset);
      setRestores(response.data.items);
      setTotalRestores(response.data.total);
      setError('');
    } catch (err) {
      const errorMsg = err.response?.data?.detail || 'Failed to fetch restores';
      setError(errorMsg);
      toast.error(`❌ ${errorMsg}`);
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    fetchRestores();
    // Auto-refresh every 5 seconds to show progress
    const interval = setInterval(fetchRestores, 5000);
    return () => clearInterval(interval);
  }, [currentPage, pageSize]); // Reload when page or page size changes

  const getStatusBadge = (status) => {
    const statusColors = {
      PENDING: '#fbbf24',
      IN_PROGRESS: '#3b82f6',
      COMPLETED: '#10b981',
      FAILED: '#ef4444'
    };
    return (
      <span className={`badge badge-${
        status === 'COMPLETED' ? 'success' :
        status === 'FAILED' ? 'danger' :
        status === 'IN_PROGRESS' ? 'warning' : 'info'
      }`}>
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
      <h1 style={{ display: 'flex', alignItems: 'center', gap: '0.5rem' }}>
        🔄 Restore History
      </h1>

      {error && <div className="error">{error}</div>}

      {restores.length === 0 ? (
        <div className="card">
          <div className="empty-state">
            <div style={{ fontSize: '4rem', marginBottom: '1rem' }}>🔄</div>
            <h3>No restore operations found</h3>
            <p>Start a restore from the Backups page</p>
          </div>
        </div>
      ) : (
        <div className="card">
          <div style={{ overflowX: 'auto' }}>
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
                  <th style={{ minWidth: '250px', maxWidth: '400px' }}>Error</th>
                </tr>
              </thead>
              <tbody>
                {restores.map((restore) => (
                  <tr key={restore.id}>
                    <td><strong>#{restore.id}</strong></td>
                    <td>Backup #{restore.backup_id}</td>
                    <td>{restore.target_host}:{restore.target_port}</td>
                    <td><strong>{restore.target_database}</strong></td>
                    <td>
                      <span className={`badge badge-${
                        restore.status === 'COMPLETED' ? 'success' :
                        restore.status === 'FAILED' ? 'danger' :
                        restore.status === 'IN_PROGRESS' ? 'warning' : 'info'
                      }`}>
                        {restore.status === 'COMPLETED' ? '✓' : restore.status === 'FAILED' ? '✗' : '⏳'} {restore.status}
                      </span>
                    </td>
                    <td style={{ color: 'var(--text-secondary)' }}>{formatDate(restore.created_at)}</td>
                    <td style={{ color: 'var(--text-secondary)' }}>{formatDate(restore.completed_at)}</td>
                    <td style={{ 
                      color: restore.error_message ? '#ef4444' : 'var(--text-secondary)',
                      maxWidth: '400px',
                      wordWrap: 'break-word',
                      whiteSpace: 'normal',
                      fontSize: '0.85rem',
                      lineHeight: '1.4'
                    }}>
                      {restore.error_message ? (
                        <details style={{ cursor: 'pointer' }}>
                          <summary style={{ fontWeight: 600, marginBottom: '0.25rem' }}>
                            ⚠️ Error Details
                          </summary>
                          <div style={{ 
                            marginTop: '0.5rem',
                            padding: '0.75rem',
                            background: 'rgba(239, 68, 68, 0.1)',
                            borderRadius: '8px',
                            border: '1px solid rgba(239, 68, 68, 0.3)'
                          }}>
                            {restore.error_message}
                          </div>
                        </details>
                      ) : (
                        <span style={{ color: 'var(--text-secondary)' }}>-</span>
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}

      {/* Pagination Controls */}
      {totalRestores > 0 && (
        <div className="card" style={{ marginTop: '20px' }}>
          <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: '16px' }}>
            {/* Page info and size selector */}
            <div style={{ display: 'flex', alignItems: 'center', gap: '16px' }}>
              <span style={{ fontSize: '14px', color: 'rgba(0,0,0,0.6)' }}>
                Showing {((currentPage - 1) * pageSize) + 1} - {Math.min(currentPage * pageSize, totalRestores)} of {totalRestores}
              </span>
              <div style={{ display: 'flex', alignItems: 'center', gap: '8px' }}>
                <label style={{ fontSize: '14px', color: 'rgba(0,0,0,0.6)' }}>Per page:</label>
                <select
                  value={pageSize}
                  onChange={(e) => {
                    setPageSize(parseInt(e.target.value));
                    setCurrentPage(1);
                  }}
                  style={{
                    padding: '6px 10px',
                    borderRadius: '6px',
                    border: '1px solid rgba(0,0,0,0.1)',
                    fontSize: '14px'
                  }}
                >
                  <option value={10}>10</option>
                  <option value={25}>25</option>
                  <option value={50}>50</option>
                  <option value={100}>100</option>
                </select>
              </div>
            </div>

            {/* Pagination buttons */}
            <div style={{ display: 'flex', gap: '8px', alignItems: 'center' }}>
              <button
                onClick={() => setCurrentPage(1)}
                disabled={currentPage === 1}
                className="btn btn-secondary"
                style={{ padding: '6px 12px', fontSize: '13px' }}
              >
                ⏮ First
              </button>
              <button
                onClick={() => setCurrentPage(currentPage - 1)}
                disabled={currentPage === 1}
                className="btn btn-secondary"
                style={{ padding: '6px 12px', fontSize: '13px' }}
              >
                ◀ Previous
              </button>
              
              {/* Page numbers */}
              <div style={{ display: 'flex', gap: '4px' }}>
                {(() => {
                  const totalPages = Math.ceil(totalRestores / pageSize);
                  const pages = [];
                  const maxVisible = 5;
                  
                  let startPage = Math.max(1, currentPage - Math.floor(maxVisible / 2));
                  let endPage = Math.min(totalPages, startPage + maxVisible - 1);
                  
                  if (endPage - startPage < maxVisible - 1) {
                    startPage = Math.max(1, endPage - maxVisible + 1);
                  }
                  
                  for (let i = startPage; i <= endPage; i++) {
                    pages.push(
                      <button
                        key={i}
                        onClick={() => setCurrentPage(i)}
                        className={`btn ${i === currentPage ? 'btn-primary' : 'btn-secondary'}`}
                        style={{
                          padding: '6px 12px',
                          fontSize: '13px',
                          minWidth: '36px',
                          fontWeight: i === currentPage ? '600' : '400'
                        }}
                      >
                        {i}
                      </button>
                    );
                  }
                  return pages;
                })()}
              </div>
              
              <button
                onClick={() => setCurrentPage(currentPage + 1)}
                disabled={currentPage >= Math.ceil(totalRestores / pageSize)}
                className="btn btn-secondary"
                style={{ padding: '6px 12px', fontSize: '13px' }}
              >
                Next ▶
              </button>
              <button
                onClick={() => setCurrentPage(Math.ceil(totalRestores / pageSize))}
                disabled={currentPage >= Math.ceil(totalRestores / pageSize)}
                className="btn btn-secondary"
                style={{ padding: '6px 12px', fontSize: '13px' }}
              >
                Last ⏭
              </button>
            </div>
          </div>
        </div>
      )}

      <div style={{ 
        marginTop: '1.5rem', 
        padding: '1rem',
        background: 'rgba(255, 255, 255, 0.9)',
        borderRadius: '12px',
        textAlign: 'center',
        color: 'var(--text-secondary)',
        fontSize: '0.9rem',
        fontWeight: 500
      }}>
        🔄 Auto-refreshing every 5 seconds...
      </div>
    </div>
  );
}

export default Restores;
