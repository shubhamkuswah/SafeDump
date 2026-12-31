import React, { useState, useEffect, useMemo } from 'react';
import { Link } from 'react-router-dom';
import { toast } from 'react-toastify';
import {
  Database,
  HardDrive,
  TrendingUp,
  Clock,
  Bell,
  AlertTriangle,
  ArrowRight,
  Send,
  CheckCircle2,
  Lock,
  FlaskConical,
  Plus,
  Loader2,
} from 'lucide-react';
import { getDashboardStats, getBackups, getProfiles, getAlertStatus, sendTestAlert } from '../api';
import SystemHealth from '../components/SystemHealth';
import { StatusBadge } from '../components/StatusBadge';
import { formatBytes, formatCountdown, formatDateTime, formatRelativeTime } from '../utils';

function toLocalDayKey(date) {
  const y = date.getFullYear();
  const m = String(date.getMonth() + 1).padStart(2, '0');
  const d = String(date.getDate()).padStart(2, '0');
  return `${y}-${m}-${d}`;
}

function build30DayActivity(backups) {
  const days = [];
  const today = new Date();
  today.setHours(0, 0, 0, 0);

  for (let i = 29; i >= 0; i -= 1) {
    const dayStart = new Date(today);
    dayStart.setDate(today.getDate() - i);
    const key = toLocalDayKey(dayStart);
    days.push({ key, label: dayStart.toLocaleDateString(undefined, { month: 'short', day: 'numeric' }), ok: 0, fail: 0 });
  }

  const byKey = new Map(days.map((d) => [d.key, d]));
  for (const b of backups) {
    if (!b.created_at) continue;
    const key = toLocalDayKey(new Date(b.created_at));
    const bucket = byKey.get(key);
    if (!bucket) continue;
    if (b.status === 'completed') bucket.ok += 1;
    else if (b.status === 'failed') bucket.fail += 1;
  }

  return days.map((d) => {
    let state = 'empty';
    if (d.fail > 0 && d.ok > 0) state = 'warn';
    else if (d.fail > 0) state = 'fail';
    else if (d.ok > 0) state = 'ok';
    return { ...d, state };
  });
}

function Dashboard() {
  const [stats, setStats] = useState(null);
  const [backups, setBackups] = useState([]);
  const [profiles, setProfiles] = useState([]);
  const [alertStatus, setAlertStatus] = useState(null);
  const [testingAlert, setTestingAlert] = useState(false);
  const [loading, setLoading] = useState(true);

  const loadData = async () => {
    try {
      const [statsRes, backupsRes, profilesRes, alertsRes] = await Promise.all([
        getDashboardStats(),
        getBackups({ limit: 100, offset: 0 }),
        getProfiles(),
        getAlertStatus(),
      ]);
      setStats(statsRes.data);
      setBackups(backupsRes.data.items || []);
      setProfiles(profilesRes.data || []);
      setAlertStatus(alertsRes.data);
    } catch {
      toast.error('Failed to load dashboard data');
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    loadData();
    const interval = setInterval(loadData, 10000);
    return () => clearInterval(interval);
  }, []);

  const profileMap = useMemo(() => new Map(profiles.map((p) => [p.id, p.name])), [profiles]);
  const activityDays = useMemo(() => build30DayActivity(backups), [backups]);
  const recentBackups = backups.slice(0, 6);
  const nextJob = stats?.next_scheduled_backups?.[0] || null;

  const hasProfile = profiles.length > 0;
  const hasVerifiedBackup = backups.some((b) => b.verified_at || b.dry_run_status === 'passed');
  const hasAlerts = Boolean(alertStatus?.webhook_configured || alertStatus?.email_configured);
  const showOnboarding = !hasProfile || !hasVerifiedBackup;

  const handleTestAlert = async () => {
    setTestingAlert(true);
    try {
      const res = await sendTestAlert();
      if (!res.data.configured) toast.info(res.data.message);
      else if (res.data.message.includes('successfully')) toast.success(res.data.message);
      else toast.warning(res.data.message);
    } catch (err) {
      toast.error(err.response?.data?.detail || 'Failed to send test alert');
    } finally {
      setTestingAlert(false);
    }
  };

  if (loading) {
    return (
      <div style={{ display: 'flex', alignItems: 'center', gap: 10, color: 'var(--text-muted)', padding: '32px 0' }}>
        <Loader2 size={16} className="spinner" aria-hidden="true" />
        <span>Loading overview…</span>
      </div>
    );
  }

  return (
    <div>
      <div className="page-header">
        <div>
          <h1 className="page-title">Overview</h1>
          <p className="page-subtitle">Real-time health, backup reliability, and upcoming schedules.</p>
        </div>
        <div className="page-header-actions">
          <Link to="/profiles" className="btn btn-primary">
            <Plus size={15} aria-hidden="true" />
            New Profile
          </Link>
        </div>
      </div>

      <SystemHealth />

      {/* KPI Cards */}
      <div className="kpi-grid">
        <div className="kpi-card">
          <div className="kpi-top">
            <span>Backup Profiles</span>
            <Database size={15} aria-hidden="true" />
          </div>
          <div className="kpi-value">{stats?.total_profiles ?? 0}</div>
          <div className="kpi-sub">
            <span className="tabular">
              {profiles.filter((p) => p.schedule_cron && !p.is_paused).length} scheduled
            </span>
            <span>·</span>
            <span className="tabular">{profiles.filter((p) => p.encryption).length} encrypted</span>
          </div>
        </div>

        <div className="kpi-card">
          <div className="kpi-top">
            <span>Protected Storage</span>
            <HardDrive size={15} aria-hidden="true" />
          </div>
          <div className="kpi-value">{formatBytes(stats?.total_storage_bytes || 0)}</div>
          <div className="kpi-sub tabular">
            {stats?.completed_backups ?? 0} of {stats?.total_backups ?? 0} completed
          </div>
        </div>

        <div className="kpi-card">
          <div className="kpi-top">
            <span>30-Day Success Rate</span>
            <TrendingUp size={15} aria-hidden="true" />
          </div>
          <div className="kpi-value">{stats?.success_rate ?? 0}%</div>
          <div className="kpi-sub tabular">
            {stats?.failed_backups ?? 0} failed in last 7 days
          </div>
        </div>

        <div className="kpi-card">
          <div className="kpi-top">
            <span>Next Scheduled Run</span>
            <Clock size={15} aria-hidden="true" />
          </div>
          <div className="kpi-value">{nextJob ? formatCountdown(nextJob.next_run) : '—'}</div>
          <div className="kpi-sub truncate">
            {nextJob ? nextJob.profile_name : 'No active schedules'}
          </div>
        </div>
      </div>

      {/* Onboarding Checklist (shown until user has a profile + verified backup) */}
      {showOnboarding && (
        <div className="panel" style={{ marginBottom: 18 }}>
          <div className="panel-header">
            <div className="panel-title">Getting Started</div>
            <span className="panel-meta">
              {[hasProfile, hasVerifiedBackup, hasAlerts].filter(Boolean).length} of 3 complete
            </span>
          </div>
          <div className="panel-padded">
            <div className="checklist">
              <div className={`checklist-item ${hasProfile ? 'done' : ''}`}>
                <CheckCircle2
                  size={17}
                  style={{ color: hasProfile ? 'var(--accent-text)' : 'var(--text-muted)', flexShrink: 0 }}
                  aria-hidden="true"
                />
                <div style={{ flex: 1, minWidth: 0 }}>
                  <div style={{ fontWeight: 500, fontSize: 13.5 }}>Connect a database profile</div>
                  <div style={{ fontSize: 12, color: 'var(--text-muted)' }}>
                    Add PostgreSQL, MySQL, MariaDB, or MongoDB credentials and enable AES-256-GCM encryption.
                  </div>
                </div>
                {!hasProfile && (
                  <Link to="/profiles" className="btn btn-secondary btn-sm">
                    Add profile <ArrowRight size={13} aria-hidden="true" />
                  </Link>
                )}
              </div>

              <div className={`checklist-item ${hasVerifiedBackup ? 'done' : ''}`}>
                <CheckCircle2
                  size={17}
                  style={{ color: hasVerifiedBackup ? 'var(--accent-text)' : 'var(--text-muted)', flexShrink: 0 }}
                  aria-hidden="true"
                />
                <div style={{ flex: 1, minWidth: 0 }}>
                  <div style={{ fontWeight: 500, fontSize: 13.5 }}>Run &amp; verify your first backup</div>
                  <div style={{ fontSize: 12, color: 'var(--text-muted)' }}>
                    Trigger a backup, verify its SHA-256 checksum, and run a dry-run archive test.
                  </div>
                </div>
                {hasProfile && !hasVerifiedBackup && (
                  <Link to="/backups" className="btn btn-secondary btn-sm">
                    Open backups <ArrowRight size={13} aria-hidden="true" />
                  </Link>
                )}
              </div>

              <div className={`checklist-item ${hasAlerts ? 'done' : ''}`}>
                <CheckCircle2
                  size={17}
                  style={{ color: hasAlerts ? 'var(--accent-text)' : 'var(--text-muted)', flexShrink: 0 }}
                  aria-hidden="true"
                />
                <div style={{ flex: 1, minWidth: 0 }}>
                  <div style={{ fontWeight: 500, fontSize: 13.5 }}>Configure failure alerts (optional)</div>
                <div style={{ fontSize: 12, color: 'var(--text-muted)' }}>
                  Configure a Slack, Discord, or custom webhook URL (or email) in Settings.
                </div>
              </div>
              {!hasAlerts && (
                <Link to="/settings" className="btn btn-secondary btn-sm">
                  Configure <ArrowRight size={13} aria-hidden="true" />
                </Link>
              )}
              </div>
            </div>
          </div>
        </div>
      )}

      {/* 30-Day Activity Strip + Failure Alerts */}
      <div className="dashboard-split">
        <div className="panel panel-padded">
          <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: 10 }}>
            <div className="panel-title">30-Day Backup Activity</div>
            <span className="panel-meta tabular">{backups.length} recent runs</span>
          </div>
          <div className="activity-strip" role="img" aria-label="30-day backup success and failure timeline">
            {activityDays.map((day) => (
              <div
                key={day.key}
                className={`activity-bar ${day.state === 'empty' ? '' : day.state}`}
                title={`${day.label}: ${day.ok} completed, ${day.fail} failed`}
              />
            ))}
          </div>
          <div className="activity-legend">
            <span>30 days ago</span>
            <div style={{ display: 'flex', gap: 12, alignItems: 'center' }}>
              <span style={{ display: 'inline-flex', alignItems: 'center', gap: 5 }}>
                <span style={{ width: 8, height: 8, borderRadius: 2, background: 'var(--accent)' }} /> Passed
              </span>
              <span style={{ display: 'inline-flex', alignItems: 'center', gap: 5 }}>
                <span style={{ width: 8, height: 8, borderRadius: 2, background: 'var(--warning)' }} /> Mixed
              </span>
              <span style={{ display: 'inline-flex', alignItems: 'center', gap: 5 }}>
                <span style={{ width: 8, height: 8, borderRadius: 2, background: 'var(--danger)' }} /> Failed
              </span>
            </div>
            <span>Today</span>
          </div>
        </div>

        <div className="panel panel-padded" style={{ display: 'flex', flexDirection: 'column', justifyContent: 'space-between', gap: 14 }}>
          <div>
            <div className="panel-title" style={{ marginBottom: 8 }}>
              <Bell size={15} aria-hidden="true" />
              Failure Alerts
            </div>
            <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap', marginBottom: 8 }}>
              <span className={`badge ${alertStatus?.webhook_configured ? 'badge-success' : 'badge-neutral'}`}>
                {alertStatus?.webhook_configured ? alertStatus.webhook_type : 'Webhook off'}
              </span>
              <span className={`badge ${alertStatus?.email_configured ? 'badge-success' : 'badge-neutral'}`}>
                {alertStatus?.email_configured
                  ? `Email (${alertStatus.email_recipient_count})`
                  : 'SMTP email off'}
              </span>
            </div>
            <p style={{ fontSize: 12.5, color: 'var(--text-muted)' }}>
              {hasAlerts
                ? 'Notifications fire on backup, restore, verify, and dry-run failures.'
                : 'Set ALERT_WEBHOOK_URL (Slack/Discord) or SMTP_* in .env to get notified on failures.'}
            </p>
          </div>
          <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap' }}>
            <button
              type="button"
              className="btn btn-secondary btn-sm"
              onClick={handleTestAlert}
              disabled={testingAlert}
            >
              {testingAlert ? <Loader2 size={13} className="spinner" aria-hidden="true" /> : <Send size={13} aria-hidden="true" />}
              Send test alert
            </button>
            <Link to="/settings" className="btn btn-ghost btn-sm">
              Configure
            </Link>
          </div>
        </div>
      </div>

      {/* Recent Failures Callout */}
      {stats?.recent_failures && stats.recent_failures.length > 0 && (
        <div className="callout callout-error" style={{ marginBottom: 18, flexDirection: 'column', gap: 6 }}>
          <div style={{ display: 'flex', alignItems: 'center', gap: 8, fontWeight: 600 }}>
            <AlertTriangle size={15} aria-hidden="true" />
            Recent failures ({stats.recent_failures.length})
          </div>
          <ul style={{ paddingLeft: 20, display: 'flex', flexDirection: 'column', gap: 4 }}>
            {stats.recent_failures.slice(0, 3).map((failure) => (
              <li key={failure.id} style={{ fontSize: 12.5 }}>
                <strong>{failure.profile_name || `Profile ${failure.profile_id}`}</strong> — {failure.error}{' '}
                <span style={{ opacity: 0.75 }}>({formatRelativeTime(failure.created_at)})</span>
              </li>
            ))}
          </ul>
        </div>
      )}

      {/* Recent Backups Table */}
      <div className="panel">
        <div className="panel-header">
          <div className="panel-title">Recent Backups</div>
          <Link to="/backups" className="btn btn-ghost btn-sm">
            View all <ArrowRight size={13} aria-hidden="true" />
          </Link>
        </div>

        {recentBackups.length === 0 ? (
          <div className="empty-state">
            <div className="empty-icon">
              <Database size={20} aria-hidden="true" />
            </div>
            <div className="empty-title">No backups yet</div>
            <p className="empty-desc">Create a database profile and trigger your first verified backup.</p>
            <Link to="/profiles" className="btn btn-primary btn-sm" style={{ marginTop: 4 }}>
              <Plus size={14} aria-hidden="true" />
              Create profile
            </Link>
          </div>
        ) : (
          <div className="table-wrap">
            <table className="data-table">
              <thead>
                <tr>
                  <th>Backup</th>
                  <th>Profile</th>
                  <th>Status</th>
                  <th>Protection</th>
                  <th>Size</th>
                  <th className="align-right">Created</th>
                </tr>
              </thead>
              <tbody>
                {recentBackups.map((backup) => (
                  <tr key={backup.id}>
                    <td className="mono tabular" style={{ fontWeight: 500 }}>
                      #{backup.id}
                    </td>
                    <td>{profileMap.get(backup.profile_id) || `Profile #${backup.profile_id}`}</td>
                    <td>
                      <StatusBadge status={backup.status} />
                    </td>
                    <td>
                      <div style={{ display: 'flex', gap: 6, flexWrap: 'wrap' }}>
                        {backup.file_path?.endsWith('.enc') && (
                          <span className="badge badge-info">
                            <Lock size={11} aria-hidden="true" />
                            AES-256
                          </span>
                        )}
                        {backup.dry_run_status === 'passed' && (
                          <span className="badge badge-success">
                            <FlaskConical size={11} aria-hidden="true" />
                            Tested
                          </span>
                        )}
                        {backup.dry_run_status !== 'passed' && backup.verified_at && (
                          <span className="badge badge-success">
                            <CheckCircle2 size={11} aria-hidden="true" />
                            Verified
                          </span>
                        )}
                        {!backup.file_path?.endsWith('.enc') && !backup.dry_run_status && !backup.verified_at && (
                          <span style={{ color: 'var(--text-muted)' }}>—</span>
                        )}
                      </div>
                    </td>
                    <td className="tabular">{backup.file_size ? formatBytes(backup.file_size) : '—'}</td>
                    <td className="align-right" style={{ color: 'var(--text-muted)' }} title={formatDateTime(backup.created_at)}>
                      {formatRelativeTime(backup.created_at)}
                    </td>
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
