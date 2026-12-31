import React, { useState, useEffect, useCallback } from 'react';
import { toast } from 'react-toastify';
import {
  Search,
  ScrollText,
  ChevronLeft,
  ChevronRight,
  ChevronDown,
  ChevronUp,
  Download,
  Loader2,
} from 'lucide-react';
import { getAuditLogs, exportAuditLogs } from '../api';
import { formatDateTime, formatRelativeTime } from '../utils';

function actionBadgeClass(action) {
  if (action.includes('delete') || action.includes('cleanup')) return 'badge-danger';
  if (action.includes('verify') || action.includes('dry_run') || action.includes('create')) return 'badge-success';
  if (action.includes('pause') || action.includes('restore')) return 'badge-warning';
  return 'badge-info';
}

function AuditLog() {
  const [entries, setEntries] = useState([]);
  const [total, setTotal] = useState(0);
  const [loading, setLoading] = useState(true);
  const [search, setSearch] = useState('');
  const [resourceType, setResourceType] = useState('all');
  const [page, setPage] = useState(1);
  const [expandedId, setExpandedId] = useState(null);
  const [exporting, setExporting] = useState(null);
  const pageSize = 25;

  const handleExport = async (format) => {
    setExporting(format);
    try {
      const res = await exportAuditLogs({ format, resourceType, search });
      const blob = new Blob([res.data], {
        type: format === 'json' ? 'application/json' : 'text/csv;charset=utf-8;',
      });
      const url = window.URL.createObjectURL(blob);
      const link = document.createElement('a');
      link.href = url;
      link.download = `safedump-audit-log.${format}`;
      document.body.appendChild(link);
      link.click();
      document.body.removeChild(link);
      window.URL.revokeObjectURL(url);
      toast.success(`Exported audit log (${format.toUpperCase()})`);
    } catch {
      toast.error(`Failed to export ${format.toUpperCase()}`);
    } finally {
      setExporting(null);
    }
  };

  const loadLogs = useCallback(async () => {
    try {
      const res = await getAuditLogs({
        resourceType,
        search,
        limit: pageSize,
        offset: (page - 1) * pageSize,
      });
      setEntries(res.data.items || []);
      setTotal(res.data.total || 0);
    } catch {
      toast.error('Failed to load audit log');
    } finally {
      setLoading(false);
    }
  }, [resourceType, search, page]);

  useEffect(() => {
    loadLogs();
  }, [loadLogs]);

  const totalPages = Math.max(1, Math.ceil(total / pageSize));

  if (loading) {
    return (
      <div style={{ display: 'flex', alignItems: 'center', gap: 10, color: 'var(--text-muted)', padding: '32px 0' }}>
        <Loader2 size={16} className="spinner" aria-hidden="true" />
        <span>Loading audit log…</span>
      </div>
    );
  }

  return (
    <div>
      <div className="page-header">
        <div>
          <h1 className="page-title">Audit Log</h1>
          <p className="page-subtitle">
            Track profile changes, backups, restores, scheduled verifications, and retention cleanups.
          </p>
        </div>
        <div className="page-header-actions">
          <button
            type="button"
            className="btn btn-secondary btn-sm"
            disabled={exporting !== null}
            onClick={() => handleExport('csv')}
          >
            {exporting === 'csv' ? <Loader2 size={13} className="spinner" /> : <Download size={13} />}
            Export CSV
          </button>
          <button
            type="button"
            className="btn btn-secondary btn-sm"
            disabled={exporting !== null}
            onClick={() => handleExport('json')}
          >
            {exporting === 'json' ? <Loader2 size={13} className="spinner" /> : <Download size={13} />}
            Export JSON
          </button>
        </div>
      </div>

      <div className="panel">
        <div className="toolbar">
          <div className="input-with-icon toolbar-search">
            <span className="input-icon" aria-hidden="true">
              <Search size={14} />
            </span>
            <input
              type="text"
              className="input"
              aria-label="Search audit log"
              placeholder="Search action, summary, or user…"
              value={search}
              onChange={(e) => {
                setSearch(e.target.value);
                setPage(1);
              }}
            />
          </div>

          <select
            className="select toolbar-select"
            aria-label="Filter by resource"
            value={resourceType}
            onChange={(e) => {
              setResourceType(e.target.value);
              setPage(1);
            }}
          >
            <option value="all">All resources</option>
            <option value="profile">Profiles</option>
            <option value="backup">Backups</option>
            <option value="restore">Restores</option>
            <option value="retention">Retention</option>
            <option value="settings">Settings</option>
          </select>

          {(search || resourceType !== 'all') && (
            <button
              type="button"
              className="btn btn-ghost btn-sm"
              onClick={() => {
                setSearch('');
                setResourceType('all');
                setPage(1);
              }}
            >
              Reset
            </button>
          )}
        </div>

        {entries.length === 0 ? (
          <div className="empty-state">
            <div className="empty-icon">
              <ScrollText size={20} aria-hidden="true" />
            </div>
            <div className="empty-title">No audit events recorded</div>
            <p className="empty-desc">Actions like creating profiles, running backups, restores, and retention cleanups appear here.</p>
          </div>
        ) : (
          <div className="table-wrap">
            <table className="data-table">
              <thead>
                <tr>
                  <th>Action</th>
                  <th>Summary</th>
                  <th>Resource</th>
                  <th>Actor</th>
                  <th>When</th>
                  <th className="align-right">Details</th>
                </tr>
              </thead>
              <tbody>
                {entries.map((entry) => {
                  const isOpen = expandedId === entry.id;
                  let parsed = null;
                  if (entry.details) {
                    try {
                      parsed = JSON.parse(entry.details);
                    } catch {
                      parsed = null;
                    }
                  }
                  return (
                    <React.Fragment key={entry.id}>
                      <tr>
                        <td style={{ whiteSpace: 'nowrap' }}>
                          <span className={`badge ${actionBadgeClass(entry.action)} mono`}>
                            {entry.action}
                          </span>
                        </td>
                        <td>{entry.summary}</td>
                        <td style={{ color: 'var(--text-muted)', whiteSpace: 'nowrap' }}>
                          {entry.resource_type}
                          {entry.resource_id != null ? ` #${entry.resource_id}` : ''}
                        </td>
                        <td className="mono" style={{ fontSize: 12.5 }}>
                          {entry.username}
                        </td>
                        <td style={{ color: 'var(--text-muted)', whiteSpace: 'nowrap' }} title={formatDateTime(entry.created_at)}>
                          {formatRelativeTime(entry.created_at)}
                        </td>
                        <td className="align-right">
                          {parsed ? (
                            <button
                              type="button"
                              className="btn btn-ghost btn-icon"
                              onClick={() => setExpandedId(isOpen ? null : entry.id)}
                              aria-label="Toggle details"
                            >
                              {isOpen ? <ChevronUp size={14} /> : <ChevronDown size={14} />}
                            </button>
                          ) : (
                            <span style={{ color: 'var(--text-muted)' }}>—</span>
                          )}
                        </td>
                      </tr>
                      {isOpen && parsed && (
                        <tr>
                          <td colSpan={6} style={{ background: 'var(--bg-subtle)', padding: '10px 16px' }}>
                            <pre className="mono" style={{ margin: 0, fontSize: 12, whiteSpace: 'pre-wrap' }}>
                              {JSON.stringify(parsed, null, 2)}
                            </pre>
                          </td>
                        </tr>
                      )}
                    </React.Fragment>
                  );
                })}
              </tbody>
            </table>
          </div>
        )}

        {total > pageSize && (
          <div className="pagination-bar">
            <span className="pagination-info">
              Page {page} of {totalPages} · {total} events
            </span>
            <div style={{ display: 'flex', gap: 6 }}>
              <button
                type="button"
                className="btn btn-secondary btn-sm"
                disabled={page <= 1}
                onClick={() => setPage((p) => Math.max(1, p - 1))}
              >
                <ChevronLeft size={14} /> Prev
              </button>
              <button
                type="button"
                className="btn btn-secondary btn-sm"
                disabled={page >= totalPages}
                onClick={() => setPage((p) => Math.min(totalPages, p + 1))}
              >
                Next <ChevronRight size={14} />
              </button>
            </div>
          </div>
        )}
      </div>
    </div>
  );
}

export default AuditLog;
