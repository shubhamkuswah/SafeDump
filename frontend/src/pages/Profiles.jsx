import React, { useState, useEffect } from 'react';
import { toast } from 'react-toastify';
import {
  Plus,
  Play,
  Pause,
  Pencil,
  Copy,
  Trash2,
  Lock,
  Clock,
  Server,
  Calendar,
  PlugZap,
  X,
  CheckCircle2,
  XCircle,
  Loader2,
  Database,
  Archive,
} from 'lucide-react';
import {
  getProfiles,
  createProfile,
  updateProfile,
  deleteProfile,
  createBackup,
  testConnection,
  cloneProfile,
  pauseSchedule,
  resumeSchedule,
  getDestinations,
} from '../api';
import ConfirmModal from '../components/ConfirmModal';
import { dbLabel, describeCron } from '../utils';

const SCHEDULE_PRESETS = {
  manual: { label: 'Manual only', cron: '' },
  hourly: { label: 'Hourly', cron: '0 * * * *' },
  every_6h: { label: 'Every 6 hours', cron: '0 */6 * * *' },
  every_12h: { label: 'Every 12 hours', cron: '0 */12 * * *' },
  daily_2am: { label: 'Daily at 02:00 UTC', cron: '0 2 * * *' },
  daily_midnight: { label: 'Daily at 00:00 UTC', cron: '0 0 * * *' },
  weekly: { label: 'Weekly (Sun 02:00 UTC)', cron: '0 2 * * 0' },
  monthly: { label: 'Monthly (1st, 02:00 UTC)', cron: '0 2 1 * *' },
  custom: { label: 'Custom cron expression', cron: null },
};

const EMPTY_FORM = {
  name: '',
  database_type: 'postgresql',
  host: '',
  port: 5432,
  database_name: '',
  username: '',
  password: '',
  schedule_cron: '',
  retention_days: 30,
  compression: true,
  encryption: true,
  auto_verify: true,
  verify_schedule_cron: '',
  verify_target_host: '',
  verify_target_port: '',
  verify_target_database: '',
  verify_target_username: '',
  verify_target_password: '',
  clear_verify_target: false,
  heartbeat_url: '',
  clear_heartbeat: false,
  primary_destination_id: '',
  secondary_destination_id: '',
};

function detectScheduleType(cron) {
  if (!cron) return 'manual';
  for (const [key, preset] of Object.entries(SCHEDULE_PRESETS)) {
    if (preset.cron === cron) return key;
  }
  return 'custom';
}

function Profiles() {
  const [profiles, setProfiles] = useState([]);
  const [destinations, setDestinations] = useState([]);
  const [loading, setLoading] = useState(true);
  const [drawerOpen, setDrawerOpen] = useState(false);
  const [editingProfile, setEditingProfile] = useState(null);
  const [saving, setSaving] = useState(false);
  const [scheduleType, setScheduleType] = useState('manual');
  const [testingConnection, setTestingConnection] = useState(false);
  const [connectionResult, setConnectionResult] = useState(null);
  const [runningBackupId, setRunningBackupId] = useState(null);
  const [deleteTarget, setDeleteTarget] = useState(null);
  const [deleting, setDeleting] = useState(false);
  const [formData, setFormData] = useState(EMPTY_FORM);

  const loadProfiles = async () => {
    try {
      const [res, destRes] = await Promise.all([getProfiles(), getDestinations()]);
      setProfiles(res.data || []);
      setDestinations(destRes.data || []);
    } catch {
      toast.error('Failed to load profiles');
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    loadProfiles();
  }, []);

  useEffect(() => {
    if (!drawerOpen) return;
    const onKey = (e) => {
      if (e.key === 'Escape' && !saving) closeDrawer();
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [drawerOpen, saving]);

  const openCreate = () => {
    setEditingProfile(null);
    setFormData(EMPTY_FORM);
    setScheduleType('manual');
    setConnectionResult(null);
    setDrawerOpen(true);
  };

  const openEdit = (profile) => {
    setEditingProfile(profile);
    setScheduleType(detectScheduleType(profile.schedule_cron));
    setFormData({
      name: profile.name,
      database_type: profile.database_type,
      host: profile.host,
      port: profile.port,
      database_name: profile.database_name,
      username: profile.username,
      password: '',
      schedule_cron: profile.schedule_cron || '',
      retention_days: profile.retention_days,
      compression: profile.compression ?? true,
      encryption: profile.encryption ?? false,
      auto_verify: profile.auto_verify ?? true,
      verify_schedule_cron: profile.verify_schedule_cron || '',
      verify_target_host: profile.verify_target_host || '',
      verify_target_port: profile.verify_target_port ?? '',
      verify_target_database: profile.verify_target_database || '',
      verify_target_username: profile.verify_target_username || '',
      verify_target_password: '',
      clear_verify_target: false,
      heartbeat_url: '',
      clear_heartbeat: false,
      primary_destination_id: profile.primary_destination_id ?? '',
      secondary_destination_id: profile.secondary_destination_id ?? '',
    });
    setConnectionResult(null);
    setDrawerOpen(true);
  };

  const closeDrawer = () => {
    setDrawerOpen(false);
    setEditingProfile(null);
    setConnectionResult(null);
  };

  const handleDbTypeChange = (database_type) => {
    const defaultPort =
      database_type === 'postgresql'
        ? 5432
        : database_type === 'mongodb'
        ? 27017
        : database_type === 'redis'
        ? 6379
        : database_type === 'sqlite'
        ? 0
        : 3306;
    const shouldSwapPort =
      [0, 5432, 3306, 27017, 6379].includes(Number(formData.port)) || !formData.port;
    setFormData({
      ...formData,
      database_type,
      host: database_type === 'sqlite' ? 'local' : formData.host === 'local' ? '' : formData.host,
      port: shouldSwapPort ? defaultPort : formData.port,
      username:
        database_type === 'sqlite'
          ? 'sqlite'
          : formData.username === 'sqlite'
          ? ''
          : formData.username,
      database_name:
        database_type === 'redis' && !formData.database_name ? '0' : formData.database_name,
    });
  };

  const handleScheduleTypeChange = (type) => {
    setScheduleType(type);
    if (type !== 'custom') {
      setFormData({ ...formData, schedule_cron: SCHEDULE_PRESETS[type].cron });
    }
  };

  const handleTestConnection = async () => {
    setTestingConnection(true);
    setConnectionResult(null);
    try {
      const payload = editingProfile ? { ...formData, profile_id: editingProfile.id } : formData;
      const res = await testConnection(payload);
      setConnectionResult(res.data);
      if (res.data.success) toast.success('Connection verified');
      else toast.error(res.data.message);
    } catch (err) {
      const msg = err.response?.data?.detail || 'Connection test failed';
      setConnectionResult({ success: false, message: msg });
      toast.error(msg);
    } finally {
      setTestingConnection(false);
    }
  };

  const handleSubmit = async (e) => {
    e.preventDefault();
    setSaving(true);
    try {
      const payload = {
        ...formData,
        host: formData.database_type === 'sqlite' ? 'local' : formData.host,
        port: formData.database_type === 'sqlite' ? 0 : Number(formData.port || 0),
        verify_target_port:
          formData.verify_target_port === '' || formData.verify_target_port === null
            ? null
            : Number(formData.verify_target_port),
        primary_destination_id:
          formData.primary_destination_id === '' ? null : Number(formData.primary_destination_id),
        secondary_destination_id:
          formData.secondary_destination_id === '' ? null : Number(formData.secondary_destination_id),
      };
      if (editingProfile) {
        await updateProfile(editingProfile.id, payload);
        toast.success('Profile updated');
      } else {
        await createProfile(payload);
        toast.success('Profile created');
      }
      closeDrawer();
      loadProfiles();
    } catch (err) {
      toast.error(err.response?.data?.detail || `Failed to ${editingProfile ? 'update' : 'create'} profile`);
    } finally {
      setSaving(false);
    }
  };

  const handleRunBackup = async (profile) => {
    setRunningBackupId(profile.id);
    try {
      await createBackup(profile.id);
      toast.success(`Backup started for ${profile.name}`);
    } catch (err) {
      toast.error(err.response?.data?.detail || 'Failed to start backup');
    } finally {
      setRunningBackupId(null);
    }
  };

  const handleClone = async (profile) => {
    try {
      await cloneProfile(profile.id);
      toast.success(`Cloned ${profile.name} (starts paused)`);
      loadProfiles();
    } catch {
      toast.error('Failed to clone profile');
    }
  };

  const handleTogglePause = async (profile) => {
    try {
      if (profile.is_paused) {
        await resumeSchedule(profile.id);
        toast.success(`Resumed schedule for ${profile.name}`);
      } else {
        await pauseSchedule(profile.id);
        toast.info(`Paused schedule for ${profile.name}`);
      }
      loadProfiles();
    } catch {
      toast.error('Failed to update schedule state');
    }
  };

  const confirmDelete = async () => {
    if (!deleteTarget) return;
    setDeleting(true);
    try {
      await deleteProfile(deleteTarget.id);
      toast.success(`Deleted ${deleteTarget.name}`);
      setDeleteTarget(null);
      loadProfiles();
    } catch {
      toast.error('Failed to delete profile');
    } finally {
      setDeleting(false);
    }
  };

  if (loading) {
    return (
      <div style={{ display: 'flex', alignItems: 'center', gap: 10, color: 'var(--text-muted)', padding: '32px 0' }}>
        <Loader2 size={16} className="spinner" aria-hidden="true" />
        <span>Loading profiles…</span>
      </div>
    );
  }

  return (
    <div>
      <div className="page-header">
        <div>
          <h1 className="page-title">Backup Profiles</h1>
          <p className="page-subtitle">Manage database connections, encryption, schedules, and retention.</p>
        </div>
        <div className="page-header-actions">
          <button type="button" className="btn btn-primary" onClick={openCreate}>
            <Plus size={15} aria-hidden="true" />
            New Profile
          </button>
        </div>
      </div>

      {/* Compact Stats Bar */}
      <div className="kpi-grid" style={{ marginBottom: 18 }}>
        <div className="kpi-card">
          <div className="kpi-top"><span>Total Profiles</span></div>
          <div className="kpi-value">{profiles.length}</div>
        </div>
        <div className="kpi-card">
          <div className="kpi-top"><span>Active Schedules</span></div>
          <div className="kpi-value">{profiles.filter((p) => p.schedule_cron && !p.is_paused).length}</div>
        </div>
        <div className="kpi-card">
          <div className="kpi-top"><span>Paused</span></div>
          <div className="kpi-value">{profiles.filter((p) => p.is_paused).length}</div>
        </div>
        <div className="kpi-card">
          <div className="kpi-top"><span>Encrypted (AES-256)</span></div>
          <div className="kpi-value">{profiles.filter((p) => p.encryption).length}</div>
        </div>
      </div>

      {profiles.length === 0 ? (
        <div className="panel">
          <div className="empty-state">
            <div className="empty-icon">
              <Database size={20} aria-hidden="true" />
            </div>
            <div className="empty-title">No backup profiles yet</div>
            <p className="empty-desc">
              Connect a PostgreSQL, MySQL, MariaDB, MongoDB, Redis, or SQLite database to schedule automated, encrypted backups.
            </p>
            <button type="button" className="btn btn-primary btn-sm" onClick={openCreate}>
              <Plus size={14} aria-hidden="true" />
              Create your first profile
            </button>
          </div>
        </div>
      ) : (
        <div className="profile-grid">
          {profiles.map((profile) => (
            <div key={profile.id} className="profile-card">
              <div className="profile-card-head">
                <div style={{ minWidth: 0 }}>
                  <div style={{ display: 'flex', alignItems: 'center', gap: 6, flexWrap: 'wrap', marginBottom: 6 }}>
                    <span className={`db-chip ${profile.database_type}`}>{dbLabel(profile.database_type)}</span>
                    {profile.encryption && (
                      <span className="badge badge-info">
                        <Lock size={11} aria-hidden="true" />
                        AES-256
                      </span>
                    )}
                    {profile.auto_verify !== false && (
                      <span className="badge badge-success">Auto-verify</span>
                    )}
                    {profile.verify_schedule_cron && (
                      <span className="badge badge-info">Scheduled test</span>
                    )}
                    {profile.heartbeat_configured && (
                      <span className="badge badge-info">Heartbeat</span>
                    )}
                    {profile.secondary_destination_id && (
                      <span className="badge badge-success">3-2-1</span>
                    )}
                    {profile.is_paused && <span className="badge badge-warning">Paused</span>}
                  </div>
                  <div className="profile-card-title truncate">{profile.name}</div>
                </div>
                <button
                  type="button"
                  className="btn btn-primary btn-sm"
                  style={{ flexShrink: 0 }}
                  onClick={() => handleRunBackup(profile)}
                  disabled={runningBackupId === profile.id}
                >
                  {runningBackupId === profile.id ? (
                    <Loader2 size={13} className="spinner" aria-hidden="true" />
                  ) : (
                    <Archive size={13} aria-hidden="true" />
                  )}
                  Backup
                </button>
              </div>

              <div className="profile-card-meta">
                <div className="profile-meta-row">
                  <Server size={13} style={{ flexShrink: 0, color: 'var(--text-muted)' }} aria-hidden="true" />
                  <span className="mono truncate">
                    {profile.database_type === 'sqlite'
                      ? profile.database_name
                      : `${profile.host}:${profile.port}/${profile.database_name}`}
                  </span>
                </div>
                <div className="profile-meta-row">
                  <Clock size={13} style={{ flexShrink: 0, color: 'var(--text-muted)' }} aria-hidden="true" />
                  <span>{describeCron(profile.schedule_cron)}</span>
                </div>
                <div className="profile-meta-row">
                  <Calendar size={13} style={{ flexShrink: 0, color: 'var(--text-muted)' }} aria-hidden="true" />
                  <span>
                    Retention:{' '}
                    {profile.retention_days === 0 ? 'Keep forever' : `${profile.retention_days} days`}
                    {profile.compression ? ' · gzip' : ''}
                  </span>
                </div>
              </div>

              <div className="profile-card-foot">
                <div style={{ display: 'flex', gap: 6 }}>
                  {profile.schedule_cron && (
                    <button
                      type="button"
                      className="btn btn-secondary btn-sm"
                      onClick={() => handleTogglePause(profile)}
                    >
                      {profile.is_paused ? (
                        <>
                          <Play size={12} aria-hidden="true" /> Resume
                        </>
                      ) : (
                        <>
                          <Pause size={12} aria-hidden="true" /> Pause
                        </>
                      )}
                    </button>
                  )}
                </div>

                <div style={{ display: 'flex', gap: 4 }}>
                  <button
                    type="button"
                    className="btn btn-ghost btn-icon"
                    onClick={() => openEdit(profile)}
                    aria-label={`Edit ${profile.name}`}
                    title="Edit profile"
                  >
                    <Pencil size={14} aria-hidden="true" />
                  </button>
                  <button
                    type="button"
                    className="btn btn-ghost btn-icon"
                    onClick={() => handleClone(profile)}
                    aria-label={`Clone ${profile.name}`}
                    title="Clone profile"
                  >
                    <Copy size={14} aria-hidden="true" />
                  </button>
                  <button
                    type="button"
                    className="btn btn-ghost btn-icon"
                    style={{ color: 'var(--danger-text)' }}
                    onClick={() => setDeleteTarget(profile)}
                    aria-label={`Delete ${profile.name}`}
                    title="Delete profile"
                  >
                    <Trash2 size={14} aria-hidden="true" />
                  </button>
                </div>
              </div>
            </div>
          ))}
        </div>
      )}

      {/* Create / Edit Slide-Over Drawer */}
      {drawerOpen && (
        <div
          className="overlay-backdrop"
          role="dialog"
          aria-modal="true"
          aria-labelledby="profile-drawer-title"
          onClick={() => !saving && closeDrawer()}
        >
          <div className="drawer" onClick={(e) => e.stopPropagation()}>
            <div className="drawer-header">
              <h2 id="profile-drawer-title" className="drawer-title">
                {editingProfile ? `Edit ${editingProfile.name}` : 'New Backup Profile'}
              </h2>
              <button
                type="button"
                className="btn btn-ghost btn-icon"
                onClick={closeDrawer}
                disabled={saving}
                aria-label="Close drawer"
              >
                <X size={16} aria-hidden="true" />
              </button>
            </div>

            <form id="profile-form" onSubmit={handleSubmit} style={{ display: 'flex', flexDirection: 'column', flex: 1, minHeight: 0 }}>
              <div className="drawer-body">
                <div className="form-grid-2">
                  <div className="field">
                    <label className="field-label" htmlFor="pf-name">Profile name</label>
                    <input
                      id="pf-name"
                      type="text"
                      className="input"
                      value={formData.name}
                      onChange={(e) => setFormData({ ...formData, name: e.target.value })}
                      placeholder="Production Postgres"
                      required
                    />
                  </div>
                  <div className="field">
                    <label className="field-label" htmlFor="pf-type">Engine</label>
                    <select
                      id="pf-type"
                      className="select"
                      value={formData.database_type}
                      onChange={(e) => handleDbTypeChange(e.target.value)}
                    >
                      <option value="postgresql">PostgreSQL</option>
                      <option value="mysql">MySQL</option>
                      <option value="mariadb">MariaDB</option>
                      <option value="mongodb">MongoDB</option>
                      <option value="redis">Redis</option>
                      <option value="sqlite">SQLite</option>
                    </select>
                  </div>
                </div>

                {formData.database_type !== 'sqlite' && (
                  <div className="form-grid-2">
                    <div className="field">
                      <label className="field-label" htmlFor="pf-host">Host</label>
                      <input
                        id="pf-host"
                        type="text"
                        className="input mono"
                        value={formData.host}
                        onChange={(e) => setFormData({ ...formData, host: e.target.value })}
                        placeholder="host.docker.internal"
                        spellCheck={false}
                        required
                      />
                      <span className="field-hint">
                        Use <span className="mono">host.docker.internal</span> for host DBs.
                      </span>
                    </div>
                    <div className="field">
                      <label className="field-label" htmlFor="pf-port">Port</label>
                      <input
                        id="pf-port"
                        type="number"
                        className="input mono tabular"
                        value={formData.port}
                        onChange={(e) => setFormData({ ...formData, port: parseInt(e.target.value, 10) || '' })}
                        min={1}
                        max={65535}
                        required
                      />
                    </div>
                  </div>
                )}

                <div className="field">
                  <label className="field-label" htmlFor="pf-db">
                    {formData.database_type === 'sqlite'
                      ? 'SQLite file path (inside container)'
                      : formData.database_type === 'redis'
                      ? 'Redis DB index'
                      : 'Database name'}
                  </label>
                  <input
                    id="pf-db"
                    type="text"
                    className="input mono"
                    value={formData.database_name}
                    onChange={(e) => setFormData({ ...formData, database_name: e.target.value })}
                    placeholder={
                      formData.database_type === 'sqlite'
                        ? '/data/app.db'
                        : formData.database_type === 'redis'
                        ? '0'
                        : 'app_production'
                    }
                    spellCheck={false}
                    required
                  />
                  {formData.database_type === 'redis' && (
                    <span className="field-hint">Exports a portable DUMP/PTTL snapshot (works even when --rdb replication is disabled).</span>
                  )}
                </div>

                {formData.database_type !== 'sqlite' && (
                  <div className="form-grid-2">
                    <div className="field">
                      <label className="field-label" htmlFor="pf-user">
                        Username {formData.database_type === 'redis' && <span style={{ color: 'var(--text-muted)', fontWeight: 400 }}>(optional)</span>}
                      </label>
                      <input
                        id="pf-user"
                        type="text"
                        className="input mono"
                        value={formData.username}
                        onChange={(e) => setFormData({ ...formData, username: e.target.value })}
                        autoComplete="off"
                        spellCheck={false}
                        required={formData.database_type !== 'redis'}
                      />
                    </div>
                    <div className="field">
                      <label className="field-label" htmlFor="pf-pass">
                        Password {formData.database_type === 'redis' && <span style={{ color: 'var(--text-muted)', fontWeight: 400 }}>(optional)</span>}
                      </label>
                      <input
                        id="pf-pass"
                        type="password"
                        className="input"
                        value={formData.password}
                        onChange={(e) => setFormData({ ...formData, password: e.target.value })}
                        autoComplete="new-password"
                        required={!editingProfile && formData.database_type !== 'redis'}
                        placeholder={editingProfile ? 'Keep existing…' : 'Database password…'}
                      />
                    </div>
                  </div>
                )}

                {/* Test Connection */}
                <div style={{ marginBottom: 18 }}>
                  <button
                    type="button"
                    className="btn btn-secondary btn-sm"
                    onClick={handleTestConnection}
                    disabled={
                      testingConnection ||
                      !formData.database_name ||
                      (formData.database_type !== 'sqlite' && !formData.host) ||
                      (formData.database_type !== 'sqlite' &&
                        formData.database_type !== 'redis' &&
                        (!formData.username || (!formData.password && !editingProfile)))
                    }
                  >
                    {testingConnection ? (
                      <Loader2 size={13} className="spinner" aria-hidden="true" />
                    ) : (
                      <PlugZap size={13} aria-hidden="true" />
                    )}
                    {testingConnection ? 'Testing…' : 'Test connection'}
                  </button>

                  {connectionResult && (
                    <div
                      className={`callout ${connectionResult.success ? 'callout-success' : 'callout-error'}`}
                      style={{ marginTop: 10 }}
                    >
                      {connectionResult.success ? (
                        <CheckCircle2 size={15} style={{ flexShrink: 0, marginTop: 1 }} aria-hidden="true" />
                      ) : (
                        <XCircle size={15} style={{ flexShrink: 0, marginTop: 1 }} aria-hidden="true" />
                      )}
                      <span>{connectionResult.message}</span>
                    </div>
                  )}
                </div>

                <div className="form-grid-2">
                  <div className="field">
                    <label className="field-label" htmlFor="pf-sched">Schedule</label>
                    <select
                      id="pf-sched"
                      className="select"
                      value={scheduleType}
                      onChange={(e) => handleScheduleTypeChange(e.target.value)}
                    >
                      {Object.entries(SCHEDULE_PRESETS).map(([key, preset]) => (
                        <option key={key} value={key}>
                          {preset.label}
                        </option>
                      ))}
                    </select>
                  </div>
                  <div className="field">
                    <label className="field-label" htmlFor="pf-ret">Retention</label>
                    <select
                      id="pf-ret"
                      className="select"
                      value={formData.retention_days}
                      onChange={(e) => setFormData({ ...formData, retention_days: parseInt(e.target.value, 10) })}
                    >
                      <option value={0}>Keep forever</option>
                      <option value={7}>7 days</option>
                      <option value={30}>30 days</option>
                      <option value={90}>90 days</option>
                      <option value={180}>180 days</option>
                      <option value={365}>365 days</option>
                    </select>
                  </div>
                </div>

                {scheduleType === 'custom' && (
                  <div className="field">
                    <label className="field-label" htmlFor="pf-cron">Cron expression (UTC)</label>
                    <input
                      id="pf-cron"
                      type="text"
                      className="input mono"
                      value={formData.schedule_cron}
                      onChange={(e) => setFormData({ ...formData, schedule_cron: e.target.value })}
                      placeholder="0 2 * * *"
                    />
                    <span className="field-hint">minute hour day month weekday</span>
                  </div>
                )}

                {scheduleType !== 'manual' && scheduleType !== 'custom' && (
                  <div className="field-hint" style={{ marginTop: -6, marginBottom: 14 }}>
                    Cron: <span className="mono">{SCHEDULE_PRESETS[scheduleType].cron}</span>
                  </div>
                )}

                <div style={{ display: 'flex', flexDirection: 'column', gap: 10 }}>
                  <div
                    className="toggle-row"
                    onClick={() => setFormData({ ...formData, compression: !formData.compression })}
                  >
                    <div>
                      <div className="toggle-title">Gzip compression</div>
                      <div className="toggle-desc">Shrinks stored dump archives via streaming gzip.</div>
                    </div>
                    <button
                      type="button"
                      role="switch"
                      aria-checked={formData.compression}
                      aria-label="Toggle gzip compression"
                      className="switch"
                      onClick={(e) => {
                        e.stopPropagation();
                        setFormData({ ...formData, compression: !formData.compression });
                      }}
                    >
                      <span className="switch-thumb" />
                    </button>
                  </div>

                  <div
                    className="toggle-row"
                    onClick={() => setFormData({ ...formData, encryption: !formData.encryption })}
                  >
                    <div>
                      <div className="toggle-title">AES-256-GCM encryption at rest</div>
                      <div className="toggle-desc">Encrypts dumps before uploading to MinIO or S3.</div>
                    </div>
                    <button
                      type="button"
                      role="switch"
                      aria-checked={formData.encryption}
                      aria-label="Toggle AES-256-GCM encryption"
                      className="switch"
                      onClick={(e) => {
                        e.stopPropagation();
                        setFormData({ ...formData, encryption: !formData.encryption });
                      }}
                    >
                      <span className="switch-thumb" />
                    </button>
                  </div>

                  <div
                    className="toggle-row"
                    onClick={() => setFormData({ ...formData, auto_verify: !formData.auto_verify })}
                  >
                    <div>
                      <div className="toggle-title">Auto dry-run verify after backup</div>
                      <div className="toggle-desc">Automatically verifies checksum, decryption, and archive structure after every backup.</div>
                    </div>
                    <button
                      type="button"
                      role="switch"
                      aria-checked={formData.auto_verify}
                      aria-label="Toggle automatic dry-run verification"
                      className="switch"
                      onClick={(e) => {
                        e.stopPropagation();
                        setFormData({ ...formData, auto_verify: !formData.auto_verify });
                      }}
                    >
                      <span className="switch-thumb" />
                    </button>
                  </div>
                </div>

                {/* Scheduled Dry-Run Verification */}
                <div style={{ marginTop: 18, paddingTop: 16, borderTop: '1px solid var(--border-subtle)' }}>
                  <div style={{ fontWeight: 600, fontSize: 13, marginBottom: 4 }}>
                    Scheduled Dry-Run Verification <span style={{ fontWeight: 400, color: 'var(--text-muted)' }}>(optional)</span>
                  </div>
                  <p className="field-hint" style={{ marginBottom: 12 }}>
                    Periodically re-verify the latest completed backup (e.g. <span className="mono">0 6 * * 0</span> for Sundays at 06:00 UTC). Optionally configure a scratch DB target for live test restores.
                  </p>
                  <div className="field">
                    <label className="field-label" htmlFor="pf-vcron">Verify cron (UTC)</label>
                    <input
                      id="pf-vcron"
                      type="text"
                      className="input mono"
                      value={formData.verify_schedule_cron}
                      onChange={(e) => setFormData({ ...formData, verify_schedule_cron: e.target.value })}
                      placeholder="0 6 * * 0"
                    />
                  </div>
                  {formData.verify_schedule_cron && (
                    <>
                      <div className="form-grid-2">
                        {formData.database_type !== 'sqlite' && (
                          <div className="field">
                            <label className="field-label" htmlFor="pf-vhost">Scratch host</label>
                            <input
                              id="pf-vhost"
                              type="text"
                              className="input mono"
                              value={formData.verify_target_host}
                              onChange={(e) => setFormData({ ...formData, verify_target_host: e.target.value, clear_verify_target: false })}
                              placeholder="scratch-db"
                            />
                          </div>
                        )}
                        <div className="field">
                          <label className="field-label" htmlFor="pf-vdb">
                            {formData.database_type === 'sqlite' ? 'Scratch file path' : 'Scratch database'}
                          </label>
                          <input
                            id="pf-vdb"
                            type="text"
                            className="input mono"
                            value={formData.verify_target_database}
                            onChange={(e) => setFormData({ ...formData, verify_target_database: e.target.value, clear_verify_target: false })}
                            placeholder={formData.database_type === 'sqlite' ? '/tmp/verify.db' : 'verify_scratch'}
                          />
                        </div>
                      </div>
                      {formData.database_type !== 'sqlite' && (
                        <div className="form-grid-2">
                          <div className="field">
                            <label className="field-label" htmlFor="pf-vport">Scratch port</label>
                            <input
                              id="pf-vport"
                              type="number"
                              className="input mono"
                              value={formData.verify_target_port}
                              onChange={(e) => setFormData({ ...formData, verify_target_port: e.target.value })}
                              placeholder={String(formData.port || 5432)}
                            />
                          </div>
                          <div className="field">
                            <label className="field-label" htmlFor="pf-vuser">Scratch user</label>
                            <input
                              id="pf-vuser"
                              type="text"
                              className="input mono"
                              value={formData.verify_target_username}
                              onChange={(e) => setFormData({ ...formData, verify_target_username: e.target.value })}
                            />
                          </div>
                        </div>
                      )}
                      {formData.database_type !== 'sqlite' && (
                        <div className="field">
                          <label className="field-label" htmlFor="pf-vpass">Scratch password</label>
                          <input
                            id="pf-vpass"
                            type="password"
                            className="input"
                            value={formData.verify_target_password}
                            onChange={(e) => setFormData({ ...formData, verify_target_password: e.target.value, clear_verify_target: false })}
                            autoComplete="new-password"
                            placeholder={editingProfile?.verify_target_password_configured ? 'Keep existing…' : 'Optional password…'}
                          />
                        </div>
                      )}
                      {(editingProfile?.verify_target_database || formData.verify_target_database) && (
                        <button
                          type="button"
                          className="btn btn-ghost btn-sm"
                          style={{ color: 'var(--danger-text)', paddingLeft: 0 }}
                          onClick={() =>
                            setFormData({
                              ...formData,
                              verify_target_host: '',
                              verify_target_port: '',
                              verify_target_database: '',
                              verify_target_username: '',
                              verify_target_password: '',
                              clear_verify_target: true,
                            })
                          }
                        >
                          Clear scratch target (archive check only)
                        </button>
                      )}
                    </>
                  )}
                </div>

                {/* Dead-Man's Switch / Heartbeat URL */}
                <div style={{ marginTop: 16, paddingTop: 16, borderTop: '1px solid var(--border-subtle)' }}>
                  <div style={{ fontWeight: 600, fontSize: 13, marginBottom: 4 }}>
                    Dead-Man&apos;s Switch / Heartbeat <span style={{ fontWeight: 400, color: 'var(--text-muted)' }}>(optional)</span>
                  </div>
                  <p className="field-hint" style={{ marginBottom: 10 }}>
                    Ping a Healthchecks.io (<span className="mono">/fail</span> on error), Uptime Kuma (<span className="mono">/api/push/…</span>), or generic push URL after backups. Encrypted at rest.
                  </p>
                  <div className="field" style={{ marginBottom: 6 }}>
                    <label className="field-label" htmlFor="pf-hb">Push URL</label>
                    <input
                      id="pf-hb"
                      type="url"
                      className="input mono"
                      value={formData.heartbeat_url}
                      onChange={(e) => setFormData({ ...formData, heartbeat_url: e.target.value, clear_heartbeat: false })}
                      placeholder={
                        editingProfile?.heartbeat_configured
                          ? `Saved (${editingProfile.heartbeat_url_preview}) — paste to replace…`
                          : 'https://hc-ping.com/your-uuid'
                      }
                    />
                  </div>
                  {editingProfile?.heartbeat_configured && !formData.clear_heartbeat && (
                    <button
                      type="button"
                      className="btn btn-ghost btn-sm"
                      style={{ color: 'var(--danger-text)', paddingLeft: 0 }}
                      onClick={() => setFormData({ ...formData, heartbeat_url: '', clear_heartbeat: true })}
                    >
                      Remove saved heartbeat URL
                    </button>
                  )}
                </div>

                {destinations.length > 0 && (
                  <div style={{ marginTop: 16, paddingTop: 16, borderTop: '1px solid var(--border-subtle)' }}>
                    <div style={{ fontWeight: 600, fontSize: 13, marginBottom: 8 }}>
                      Storage Destinations (3-2-1 Replication)
                    </div>
                    <div className="form-grid-2">
                      <div className="field">
                        <label className="field-label" htmlFor="pf-pdest">Primary storage</label>
                        <select
                          id="pf-pdest"
                          className="select"
                          value={formData.primary_destination_id}
                          onChange={(e) => setFormData({ ...formData, primary_destination_id: e.target.value })}
                        >
                          <option value="">Default (.env MinIO/S3)</option>
                          {destinations.map((d) => (
                            <option key={d.id} value={d.id}>
                              {d.name} ({d.bucket})
                            </option>
                          ))}
                        </select>
                      </div>
                      <div className="field">
                        <label className="field-label" htmlFor="pf-sdest">Secondary off-site mirror</label>
                        <select
                          id="pf-sdest"
                          className="select"
                          value={formData.secondary_destination_id}
                          onChange={(e) => setFormData({ ...formData, secondary_destination_id: e.target.value })}
                        >
                          <option value="">None</option>
                          {destinations.map((d) => (
                            <option key={d.id} value={d.id}>
                              {d.name} ({d.bucket})
                            </option>
                          ))}
                        </select>
                      </div>
                    </div>
                  </div>
                )}
              </div>

              <div className="drawer-footer">
                <button type="button" className="btn btn-secondary" onClick={closeDrawer} disabled={saving}>
                  Cancel
                </button>
                <button type="submit" className="btn btn-primary" disabled={saving}>
                  {saving && <Loader2 size={14} className="spinner" aria-hidden="true" />}
                  {editingProfile ? 'Save changes' : 'Create profile'}
                </button>
              </div>
            </form>
          </div>
        </div>
      )}

      <ConfirmModal
        open={Boolean(deleteTarget)}
        title="Delete backup profile?"
        description={
          deleteTarget
            ? `This permanently deletes "${deleteTarget.name}" along with all of its backup records, restore history, and stored archive files.`
            : ''
        }
        confirmLabel="Delete profile"
        loading={deleting}
        onConfirm={confirmDelete}
        onCancel={() => setDeleteTarget(null)}
      />
    </div>
  );
}

export default Profiles;
