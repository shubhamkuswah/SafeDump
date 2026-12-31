import React, { useState, useEffect } from 'react';
import { Database, HardDrive, Package, Cpu, ChevronDown, ChevronUp, RefreshCw } from 'lucide-react';
import { getSystemHealth } from '../api';
import { StatusBadge } from './StatusBadge';

function SystemHealth() {
  const [health, setHealth] = useState(null);
  const [expanded, setExpanded] = useState(false);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');

  const fetchHealth = async () => {
    try {
      const response = await getSystemHealth();
      setHealth(response.data);
      setError('');
    } catch {
      setError('Health check unavailable');
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    fetchHealth();
    const interval = setInterval(fetchHealth, 15000);
    return () => clearInterval(interval);
  }, []);

  if (loading) {
    return (
      <div className="health-strip">
        <div className="health-items">
          <span className="status-dot neutral" />
          <span style={{ fontSize: 12.5, color: 'var(--text-muted)' }}>Checking system health…</span>
        </div>
      </div>
    );
  }

  if (error || !health) {
    return (
      <div className="callout callout-error" style={{ marginBottom: 18 }}>
        <span>{error || 'No health data available'}</span>
      </div>
    );
  }

  return (
    <div className="panel" style={{ marginBottom: 18 }}>
      <div
        className="health-strip"
        style={{ border: 'none', borderRadius: 0, marginBottom: 0 }}
      >
        <div className="health-items">
          <StatusBadge status={health.overall} />
          <span className="health-item">
            <span className={`status-dot ${health.database.status}`} />
            <Database size={13} aria-hidden="true" />
            <span>Database</span>
            <strong className="tabular">{health.database.details?.size_mb ?? '—'} MB</strong>
          </span>
          <span className="health-item">
            <span className={`status-dot ${health.minio.status}`} />
            <Package size={13} aria-hidden="true" />
            <span>Storage</span>
            <strong className="tabular">{health.minio.details?.object_count ?? 0} obj</strong>
          </span>
          <span className="health-item">
            <span className={`status-dot ${health.disk.status}`} />
            <HardDrive size={13} aria-hidden="true" />
            <span>Disk</span>
            <strong className="tabular">{health.disk.details?.used_percent ?? 0}% used</strong>
          </span>
          {health.worker && (
            <span className="health-item">
              <span className={`status-dot ${health.worker.status}`} />
              <Cpu size={13} aria-hidden="true" />
              <span>Queue</span>
              <strong className="tabular">
                {health.worker.details?.pending_jobs ?? 0} pending · {health.worker.details?.running_jobs ?? 0} active
              </strong>
            </span>
          )}
        </div>

        <div style={{ display: 'flex', alignItems: 'center', gap: 6 }}>
          <button
            type="button"
            className="btn btn-ghost btn-icon"
            onClick={fetchHealth}
            aria-label="Refresh system health"
            title="Refresh health"
          >
            <RefreshCw size={14} aria-hidden="true" />
          </button>
          <button
            type="button"
            className="btn btn-ghost btn-sm"
            onClick={() => setExpanded((prev) => !prev)}
            aria-expanded={expanded}
          >
            {expanded ? 'Hide details' : 'Details'}
            {expanded ? <ChevronUp size={14} aria-hidden="true" /> : <ChevronDown size={14} aria-hidden="true" />}
          </button>
        </div>
      </div>

      {expanded && (
        <div
          style={{
            display: 'grid',
            gridTemplateColumns: 'repeat(auto-fit, minmax(220px, 1fr))',
            gap: 12,
            padding: '14px 18px',
            borderTop: '1px solid var(--border-subtle)',
            background: 'var(--bg-app)',
          }}
        >
          <div>
            <div style={{ fontSize: 12, color: 'var(--text-muted)', marginBottom: 4 }}>Metadata Database</div>
            <div style={{ fontSize: 13, fontWeight: 500 }}>{health.database.message}</div>
            <div className="tabular" style={{ fontSize: 12, color: 'var(--text-muted)', marginTop: 4 }}>
              Size: {health.database.details?.size_mb ?? 0} MB · Active conns:{' '}
              {health.database.details?.active_connections ?? 0}
              {health.database.details?.pg_clients?.length > 0 && (
                <> · PG clients: {health.database.details.pg_clients.join(', ')}</>
              )}
            </div>
          </div>

          <div>
            <div style={{ fontSize: 12, color: 'var(--text-muted)', marginBottom: 4 }}>Object Storage</div>
            <div style={{ fontSize: 13, fontWeight: 500 }}>{health.minio.message}</div>
            <div className="tabular" style={{ fontSize: 12, color: 'var(--text-muted)', marginTop: 4 }}>
              Bucket: <span className="mono">{health.minio.details?.bucket || '—'}</span> ·{' '}
              {health.minio.details?.total_size_mb ?? 0} MB
            </div>
          </div>

          <div>
            <div style={{ fontSize: 12, color: 'var(--text-muted)', marginBottom: 4 }}>Staging Disk (/tmp)</div>
            <div style={{ fontSize: 13, fontWeight: 500 }}>{health.disk.message}</div>
            <div className="tabular" style={{ fontSize: 12, color: 'var(--text-muted)', marginTop: 4 }}>
              {health.disk.details?.used_gb ?? 0} / {health.disk.details?.total_gb ?? 0} GB (
              {health.disk.details?.free_gb ?? 0} GB free)
            </div>
            <div
              style={{
                height: 5,
                marginTop: 8,
                background: 'var(--border)',
                borderRadius: 999,
                overflow: 'hidden',
              }}
            >
              <div
                style={{
                  width: `${health.disk.details?.used_percent ?? 0}%`,
                  height: '100%',
                  background:
                    health.disk.status === 'unhealthy'
                      ? 'var(--danger)'
                      : health.disk.status === 'warning'
                      ? 'var(--warning)'
                      : 'var(--accent)',
                }}
              />
            </div>
          </div>
        </div>
      )}
    </div>
  );
}

export default SystemHealth;
