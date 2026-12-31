import React, { useState, useEffect, useCallback } from 'react';
import { Link } from 'react-router-dom';
import { toast } from 'react-toastify';
import { RotateCcw, ChevronLeft, ChevronRight, Loader2, AlertCircle, X } from 'lucide-react';
import { getRestores } from '../api';
import { StatusBadge } from '../components/StatusBadge';
import { formatDateTime, formatRelativeTime } from '../utils';

function Restores() {
  const [restores, setRestores] = useState([]);
  const [loading, setLoading] = useState(true);
  const [currentPage, setCurrentPage] = useState(1);
  const [pageSize, setPageSize] = useState(25);
  const [totalRestores, setTotalRestores] = useState(0);
  const [errorModal, setErrorModal] = useState(null);

  const fetchRestores = useCallback(async () => {
    try {
      const offset = (currentPage - 1) * pageSize;
      const response = await getRestores(pageSize, offset);
      setRestores(response.data.items || []);
      setTotalRestores(response.data.total || 0);
    } catch (err) {
      toast.error(err.response?.data?.detail || 'Failed to fetch restores');
    } finally {
      setLoading(false);
    }
  }, [currentPage, pageSize]);

  useEffect(() => {
    fetchRestores();
    const interval = setInterval(fetchRestores, 5000);
    return () => clearInterval(interval);
  }, [fetchRestores]);

  const totalPages = Math.max(1, Math.ceil(totalRestores / pageSize));

  if (loading) {
    return (
      <div style={{ display: 'flex', alignItems: 'center', gap: 10, color: 'var(--text-muted)', padding: '32px 0' }}>
        <Loader2 size={16} className="spinner" aria-hidden="true" />
        <span>Loading restore history…</span>
      </div>
    );
  }

  return (
    <div>
      <div className="page-header">
        <div>
          <h1 className="page-title">Restore History</h1>
          <p className="page-subtitle">Track every restore job, target database, and completion log.</p>
        </div>
        <div className="page-header-actions">
          <span className="panel-meta">Auto-refreshes every 5s</span>
        </div>
      </div>

      <div className="panel">
        {restores.length === 0 ? (
          <div className="empty-state">
            <div className="empty-icon">
              <RotateCcw size={20} aria-hidden="true" />
            </div>
            <div className="empty-title">No restore operations yet</div>
            <p className="empty-desc">
              Pick any completed backup from the Backups page to restore it to the same or a new database.
            </p>
            <Link to="/backups" className="btn btn-primary btn-sm" style={{ marginTop: 4 }}>
              Open backups
            </Link>
          </div>
        ) : (
          <div className="table-wrap">
            <table className="data-table">
              <thead>
                <tr>
                  <th>ID</th>
                  <th>Source Backup</th>
                  <th>Target</th>
                  <th>Status</th>
                  <th>Started</th>
                  <th>Completed</th>
                  <th className="align-right">Details</th>
                </tr>
              </thead>
              <tbody>
                {restores.map((restore) => (
                  <tr key={restore.id}>
                    <td className="mono tabular" style={{ fontWeight: 500 }}>
                      #{restore.id}
                    </td>
                    <td>
                      <Link to={`/backups?q=${restore.backup_id}`} className="mono">
                        Backup #{restore.backup_id}
                      </Link>
                    </td>
                    <td className="mono" style={{ fontSize: 12.5 }}>
                      {restore.target_host}:{restore.target_port}/{restore.target_database}
                    </td>
                    <td>
                      <StatusBadge status={restore.status} />
                    </td>
                    <td style={{ color: 'var(--text-muted)' }} title={formatDateTime(restore.created_at)}>
                      {formatRelativeTime(restore.created_at)}
                    </td>
                    <td style={{ color: 'var(--text-muted)' }} title={formatDateTime(restore.completed_at)}>
                      {restore.completed_at ? formatRelativeTime(restore.completed_at) : '—'}
                    </td>
                    <td className="align-right">
                      {restore.error_message ? (
                        <button
                          type="button"
                          className="btn btn-danger-ghost btn-sm"
                          onClick={() => setErrorModal(restore)}
                        >
                          <AlertCircle size={13} aria-hidden="true" />
                          View error
                        </button>
                      ) : (
                        <span style={{ color: 'var(--text-muted)' }}>—</span>
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}

        {totalRestores > 0 && (
          <div className="pagination">
            <div style={{ display: 'flex', alignItems: 'center', gap: 12 }}>
              <span className="tabular">
                {(currentPage - 1) * pageSize + 1}–{Math.min(currentPage * pageSize, totalRestores)} of {totalRestores}
              </span>
              <select
                className="select"
                aria-label="Rows per page"
                style={{ width: 'auto', padding: '4px 8px', fontSize: 12.5 }}
                value={pageSize}
                onChange={(e) => {
                  setPageSize(parseInt(e.target.value, 10));
                  setCurrentPage(1);
                }}
              >
                <option value={10}>10 / page</option>
                <option value={25}>25 / page</option>
                <option value={50}>50 / page</option>
                <option value={100}>100 / page</option>
              </select>
            </div>
            <div className="pagination-controls">
              <button
                type="button"
                className="btn btn-secondary btn-sm"
                disabled={currentPage <= 1}
                onClick={() => setCurrentPage((p) => p - 1)}
              >
                <ChevronLeft size={14} aria-hidden="true" />
                Prev
              </button>
              <span className="tabular" style={{ padding: '0 8px' }}>
                {currentPage} / {totalPages}
              </span>
              <button
                type="button"
                className="btn btn-secondary btn-sm"
                disabled={currentPage >= totalPages}
                onClick={() => setCurrentPage((p) => p + 1)}
              >
                Next
                <ChevronRight size={14} aria-hidden="true" />
              </button>
            </div>
          </div>
        )}
      </div>

      {errorModal && (
        <div
          className="overlay-backdrop centered"
          role="dialog"
          aria-modal="true"
          onClick={() => setErrorModal(null)}
        >
          <div className="modal" onClick={(e) => e.stopPropagation()}>
            <div className="modal-header">
              <h2 className="modal-title">Restore #{errorModal.id} Error Log</h2>
              <button
                type="button"
                className="btn btn-ghost btn-icon"
                onClick={() => setErrorModal(null)}
                aria-label="Close modal"
              >
                <X size={16} aria-hidden="true" />
              </button>
            </div>
            <div className="modal-body">
              <pre className="code-block">{errorModal.error_message}</pre>
            </div>
            <div className="modal-footer">
              <button type="button" className="btn btn-secondary" onClick={() => setErrorModal(null)}>
                Close
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}

export default Restores;
