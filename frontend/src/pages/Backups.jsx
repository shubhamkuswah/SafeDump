import React, { useState, useEffect, useCallback, useMemo, useRef } from 'react';
import { useSearchParams } from 'react-router-dom';
import { toast } from 'react-toastify';
import {
  Search,
  RotateCcw,
  MoreHorizontal,
  ShieldCheck,
  FlaskConical,
  Download,
  Lock,
  Trash2,
  Eye,
  X,
  Copy,
  Check,
  Loader2,
  Archive,
  Plus,
  ChevronLeft,
  ChevronRight,
  AlertTriangle,
  CalendarClock,
} from 'lucide-react';
import {
  getProfiles,
  getBackups,
  createBackup,
  deleteBackup,
  createRestore,
  downloadBackup,
  verifyBackup,
  dryRunRestore,
  updateBackupNotes,
  getRetentionPreview,
  runRetentionCleanup,
} from '../api';
import { StatusBadge } from '../components/StatusBadge';
import ConfirmModal from '../components/ConfirmModal';
import {
  dbLabel,
  formatBytes,
  formatDateTime,
  formatRelativeTime,
  parseDryRunDetails,
} from '../utils';

function CopyButton({ value, label = 'Copy' }) {
  const [copied, setCopied] = useState(false);
  const handleCopy = async () => {
    try {
      await navigator.clipboard.writeText(value);
      setCopied(true);
      setTimeout(() => setCopied(false), 1500);
    } catch {
      toast.error('Copy failed');
    }
  };
  return (
    <button
      type="button"
      className="btn btn-ghost btn-icon"
      style={{ width: 24, height: 24, padding: 3 }}
      onClick={handleCopy}
      aria-label={label}
      title={label}
    >
      {copied ? <Check size={13} style={{ color: 'var(--accent-text)' }} /> : <Copy size={13} />}
    </button>
  );
}

function Backups() {
  const [searchParams, setSearchParams] = useSearchParams();
  const [profiles, setProfiles] = useState([]);
  const [backups, setBackups] = useState([]);
  const [totalBackups, setTotalBackups] = useState(0);
  const [loading, setLoading] = useState(true);

  const searchTerm = searchParams.get('q') || '';
  const statusFilter = searchParams.get('status') || 'all';
  const profileFilter = searchParams.get('profile') || 'all';
  const currentPage = Math.max(1, parseInt(searchParams.get('page') || '1', 10) || 1);
  const pageSize = parseInt(searchParams.get('limit') || '25', 10) || 25;

  const [openMenuId, setOpenMenuId] = useState(null);
  const [detailBackup, setDetailBackup] = useState(null);
  const [noteDraft, setNoteDraft] = useState('');
  const [savingNote, setSavingNote] = useState(false);

  const [restoreBackup, setRestoreBackup] = useState(null);
  const [restoreData, setRestoreData] = useState({
    target_host: '',
    target_port: 5432,
    target_database: '',
    target_username: '',
    target_password: '',
  });
  const [submittingRestore, setSubmittingRestore] = useState(false);

  const [verifyingId, setVerifyingId] = useState(null);
  const [dryRunningId, setDryRunningId] = useState(null);
  const [deleteTarget, setDeleteTarget] = useState(null);
  const [deleting, setDeleting] = useState(false);
  const [creatingProfileId, setCreatingProfileId] = useState('');
  const [retentionOpen, setRetentionOpen] = useState(false);
  const [retentionLoading, setRetentionLoading] = useState(false);
  const [retentionData, setRetentionData] = useState(null);
  const [cleanupConfirmOpen, setCleanupConfirmOpen] = useState(false);
  const [runningCleanup, setRunningCleanup] = useState(false);

  const menuContainerRef = useRef(null);

  const updateParams = (patch) => {
    const next = new URLSearchParams(searchParams);
    for (const [k, v] of Object.entries(patch)) {
      if (v === '' || v === 'all' || v === null || v === undefined) next.delete(k);
      else next.set(k, String(v));
    }
    setSearchParams(next, { replace: true });
  };

  const loadData = useCallback(async () => {
    try {
      const offset = (currentPage - 1) * pageSize;
      const [profilesRes, backupsRes] = await Promise.all([
        getProfiles(),
        getBackups({
          profileId: profileFilter,
          status: statusFilter,
          search: searchTerm,
          limit: pageSize,
          offset,
        }),
      ]);
      const profList = profilesRes.data || [];
      const items = backupsRes.data.items || [];
      setProfiles(profList);
      setBackups(items);
      setTotalBackups(backupsRes.data.total || 0);
      setDetailBackup((prev) => (prev ? items.find((i) => i.id === prev.id) || prev : null));
    } catch {
      toast.error('Failed to load backups');
    } finally {
      setLoading(false);
    }
  }, [currentPage, pageSize, profileFilter, statusFilter, searchTerm]);

  useEffect(() => {
    loadData();
    const interval = setInterval(loadData, 5000);
    return () => clearInterval(interval);
  }, [loadData]);

  useEffect(() => {
    const onDocClick = (e) => {
      if (menuContainerRef.current && !menuContainerRef.current.contains(e.target)) {
        setOpenMenuId(null);
      }
    };
    const onKey = (e) => {
      if (e.key === 'Escape') {
        setOpenMenuId(null);
        setDetailBackup(null);
        setRestoreBackup(null);
      }
    };
    document.addEventListener('mousedown', onDocClick);
    window.addEventListener('keydown', onKey);
    return () => {
      document.removeEventListener('mousedown', onDocClick);
      window.removeEventListener('keydown', onKey);
    };
  }, []);

  const profileMap = useMemo(() => new Map(profiles.map((p) => [p.id, p])), [profiles]);

  const openDetails = (backup) => {
    setOpenMenuId(null);
    setDetailBackup(backup);
    setNoteDraft(backup.notes || '');
  };

  const openRestoreModal = (backup) => {
    setOpenMenuId(null);
    const src = profileMap.get(backup.profile_id);
    setRestoreBackup(backup);
    setRestoreData({
      target_host: src?.database_type === 'sqlite' ? 'local' : '',
      target_port:
        src?.database_type === 'postgresql'
          ? 5432
          : src?.database_type === 'mongodb'
          ? 27017
          : src?.database_type === 'redis'
          ? 6379
          : src?.database_type === 'sqlite'
          ? 0
          : 3306,
      target_database: '',
      target_username: src?.database_type === 'sqlite' ? 'sqlite' : '',
      target_password: '',
    });
  };

  const prefillFromSource = () => {
    if (!restoreBackup) return;
    const src = profileMap.get(restoreBackup.profile_id);
    if (!src) return;
    setRestoreData((prev) => ({
      ...prev,
      target_host: src.host,
      target_port: src.port,
      target_database: src.database_name,
      target_username: src.username,
    }));
  };

  const openRetentionPreview = async () => {
    setRetentionOpen(true);
    setRetentionLoading(true);
    try {
      const res = await getRetentionPreview(profileFilter);
      setRetentionData(res.data);
    } catch {
      toast.error('Failed to load retention preview');
    } finally {
      setRetentionLoading(false);
    }
  };

  const handleConfirmCleanup = async () => {
    setRunningCleanup(true);
    try {
      const res = await runRetentionCleanup(profileFilter);
      toast.success(
        `Cleaned up ${res.data.deleted_count} backup(s), freeing ${formatBytes(res.data.freed_bytes)}`
      );
      setCleanupConfirmOpen(false);
      await openRetentionPreview();
      loadData();
    } catch (err) {
      toast.error(err.response?.data?.detail || 'Retention cleanup failed');
    } finally {
      setRunningCleanup(false);
    }
  };

  const handleRunNewBackup = async () => {
    const targetId = creatingProfileId || (profiles[0] ? String(profiles[0].id) : '');
    if (!targetId) return;
    try {
      await createBackup(parseInt(targetId, 10));
      toast.success('Backup started');
      loadData();
    } catch (err) {
      toast.error(err.response?.data?.detail || 'Failed to start backup');
    }
  };

  const handleVerify = async (backup) => {
    setOpenMenuId(null);
    setVerifyingId(backup.id);
    try {
      const res = await verifyBackup(backup.id);
      if (res.data.verified) toast.success(`Backup #${backup.id}: ${res.data.message}`);
      else toast.error(`Backup #${backup.id}: ${res.data.message}`);
      loadData();
    } catch (err) {
      toast.error(err.response?.data?.detail || 'Verification failed');
    } finally {
      setVerifyingId(null);
    }
  };

  const handleDryRun = async (backup) => {
    setOpenMenuId(null);
    setDryRunningId(backup.id);
    try {
      const res = await dryRunRestore(backup.id);
      if (res.data.passed) toast.success(`Backup #${backup.id}: ${res.data.message}`);
      else toast.error(`Backup #${backup.id}: ${res.data.message}`);
      loadData();
    } catch (err) {
      toast.error(err.response?.data?.detail || 'Dry-run failed');
    } finally {
      setDryRunningId(null);
    }
  };

  const handleDownload = async (backup, raw = false) => {
    setOpenMenuId(null);
    try {
      const response = await downloadBackup(backup.id, raw);
      const blob = new Blob([response.data]);
      const url = window.URL.createObjectURL(blob);
      const link = document.createElement('a');
      let filename = backup.file_path ? backup.file_path.split('/').pop() : `backup-${backup.id}.dump`;
      if (!raw && filename.endsWith('.enc')) filename = filename.slice(0, -4);
      link.href = url;
      link.download = filename;
      document.body.appendChild(link);
      link.click();
      document.body.removeChild(link);
      window.URL.revokeObjectURL(url);
      toast.success(`Downloading ${filename}`);
    } catch (err) {
      toast.error(err.response?.data?.detail || 'Download failed');
    }
  };

  const handleSaveNote = async () => {
    if (!detailBackup) return;
    setSavingNote(true);
    try {
      await updateBackupNotes(detailBackup.id, noteDraft);
      toast.success('Notes saved');
      loadData();
    } catch {
      toast.error('Failed to save notes');
    } finally {
      setSavingNote(false);
    }
  };

  const handleRestoreSubmit = async (e) => {
    e.preventDefault();
    if (!restoreBackup) return;
    setSubmittingRestore(true);
    try {
      await createRestore({ backup_id: restoreBackup.id, ...restoreData });
      toast.success(`Restore started for backup #${restoreBackup.id}`);
      setRestoreBackup(null);
    } catch (err) {
      toast.error(err.response?.data?.detail || 'Failed to start restore');
    } finally {
      setSubmittingRestore(false);
    }
  };

  const confirmDelete = async () => {
    if (!deleteTarget) return;
    setDeleting(true);
    try {
      await deleteBackup(deleteTarget.id);
      toast.success(`Deleted backup #${deleteTarget.id}`);
      if (detailBackup?.id === deleteTarget.id) setDetailBackup(null);
      setDeleteTarget(null);
      loadData();
    } catch (err) {
      toast.error(err.response?.data?.detail || 'Failed to delete backup');
    } finally {
      setDeleting(false);
    }
  };

  const totalPages = Math.max(1, Math.ceil(totalBackups / pageSize));
  const restoreSource = restoreBackup ? profileMap.get(restoreBackup.profile_id) : null;
  const targetsSourceDb = Boolean(
    restoreSource &&
      restoreData.target_host.trim().toLowerCase() === restoreSource.host.toLowerCase() &&
      Number(restoreData.target_port) === Number(restoreSource.port) &&
      restoreData.target_database.trim() === restoreSource.database_name
  );

  if (loading) {
    return (
      <div style={{ display: 'flex', alignItems: 'center', gap: 10, color: 'var(--text-muted)', padding: '32px 0' }}>
        <Loader2 size={16} className="spinner" aria-hidden="true" />
        <span>Loading backups…</span>
      </div>
    );
  }

  return (
    <div>
      <div className="page-header">
        <div>
          <h1 className="page-title">Backups</h1>
          <p className="page-subtitle">Inspect archives, verify SHA-256 checksums, test restores, and restore snapshots.</p>
        </div>
        {profiles.length > 0 && (
          <div className="page-header-actions">
            <button type="button" className="btn btn-secondary" onClick={openRetentionPreview}>
              <CalendarClock size={15} aria-hidden="true" />
              Retention preview
            </button>
            <select
              className="select"
              style={{ width: 'auto', minWidth: 180 }}
              aria-label="Profile to back up"
              value={creatingProfileId || String(profiles[0]?.id || '')}
              onChange={(e) => setCreatingProfileId(e.target.value)}
            >
              {profiles.map((p) => (
                <option key={p.id} value={p.id}>
                  {p.name}
                </option>
              ))}
            </select>
            <button type="button" className="btn btn-primary" onClick={handleRunNewBackup}>
              <Plus size={15} aria-hidden="true" />
              Run backup
            </button>
          </div>
        )}
      </div>

      <div className="panel" ref={menuContainerRef}>
        <div className="toolbar">
          <div className="input-with-icon toolbar-search">
            <span className="input-icon" aria-hidden="true">
              <Search size={14} />
            </span>
            <input
              type="text"
              className="input"
              aria-label="Search backups by ID or notes"
              placeholder="Search ID or notes…"
              value={searchTerm}
              onChange={(e) => updateParams({ q: e.target.value, page: 1 })}
            />
          </div>

          <select
            className="select toolbar-select"
            aria-label="Filter by status"
            value={statusFilter}
            onChange={(e) => updateParams({ status: e.target.value, page: 1 })}
          >
            <option value="all">All statuses</option>
            <option value="completed">Completed</option>
            <option value="in_progress">In progress</option>
            <option value="pending">Pending</option>
            <option value="failed">Failed</option>
          </select>

          <select
            className="select toolbar-select"
            aria-label="Filter by profile"
            value={profileFilter}
            onChange={(e) => updateParams({ profile: e.target.value, page: 1 })}
          >
            <option value="all">All profiles</option>
            {profiles.map((p) => (
              <option key={p.id} value={p.id}>
                {p.name}
              </option>
            ))}
          </select>

          {(searchTerm || statusFilter !== 'all' || profileFilter !== 'all') && (
            <button
              type="button"
              className="btn btn-ghost btn-sm"
              onClick={() => updateParams({ q: '', status: 'all', profile: 'all', page: 1 })}
            >
              Reset
            </button>
          )}
        </div>

        {backups.length === 0 ? (
          <div className="empty-state">
            <div className="empty-icon">
              <Archive size={20} aria-hidden="true" />
            </div>
            <div className="empty-title">No matching backups</div>
            <p className="empty-desc">
              {profiles.length === 0
                ? 'Create a database profile first to run your first backup.'
                : 'Try clearing filters or trigger a new backup above.'}
            </p>
          </div>
        ) : (
          <div className="table-wrap">
            <table className="data-table">
              <thead>
                <tr>
                  <th>ID</th>
                  <th>Profile</th>
                  <th>Status</th>
                  <th>Protection</th>
                  <th>Size</th>
                  <th>Notes</th>
                  <th>Created</th>
                  <th className="align-right">Actions</th>
                </tr>
              </thead>
              <tbody>
                {backups.map((backup) => {
                  const profile = profileMap.get(backup.profile_id);
                  const isBusy = verifyingId === backup.id || dryRunningId === backup.id;
                  const isEncrypted = Boolean(backup.file_path?.endsWith('.enc'));
                  return (
                    <tr
                      key={backup.id}
                      className="clickable"
                      onClick={() => openDetails(backup)}
                    >
                      <td className="mono tabular" style={{ fontWeight: 500 }}>
                        #{backup.id}
                      </td>
                      <td>
                        <div style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
                          {profile && (
                            <span className={`db-chip ${profile.database_type}`}>
                              {dbLabel(profile.database_type)}
                            </span>
                          )}
                          <span className="truncate" style={{ maxWidth: 190 }}>
                            {profile?.name || `Profile #${backup.profile_id}`}
                          </span>
                        </div>
                      </td>
                      <td>
                        <StatusBadge status={backup.status} />
                      </td>
                      <td>
                        <div style={{ display: 'flex', gap: 6, flexWrap: 'wrap' }}>
                          {isEncrypted && (
                            <span className="badge badge-info">
                              <Lock size={11} aria-hidden="true" />
                              AES-256
                            </span>
                          )}
                          {backup.object_lock_until && new Date(backup.object_lock_until) > new Date() && (
                            <span className="badge badge-warning" title={`Immutable until ${formatDateTime(backup.object_lock_until)}`}>
                              <ShieldCheck size={11} aria-hidden="true" />
                              Locked
                            </span>
                          )}
                          {backup.replica_status === 'completed' && (
                            <span className="badge badge-success">3-2-1</span>
                          )}
                          {backup.replica_status === 'failed' && (
                            <span className="badge badge-danger" title={backup.replica_error || 'Mirror failed'}>
                              Mirror failed
                            </span>
                          )}
                          {backup.dry_run_status === 'passed' ? (
                            <span className="badge badge-success">
                              <FlaskConical size={11} aria-hidden="true" />
                              Tested
                            </span>
                          ) : backup.dry_run_status === 'failed' ? (
                            <span className="badge badge-danger">
                              <FlaskConical size={11} aria-hidden="true" />
                              Test failed
                            </span>
                          ) : backup.verified_at ? (
                            <span className="badge badge-success">
                              <ShieldCheck size={11} aria-hidden="true" />
                              Verified
                            </span>
                          ) : backup.checksum ? (
                            <span className="mono" style={{ fontSize: 11.5, color: 'var(--text-muted)' }}>
                              {backup.checksum.slice(0, 8)}…
                            </span>
                          ) : (
                            <span style={{ color: 'var(--text-muted)' }}>—</span>
                          )}
                        </div>
                      </td>
                      <td className="tabular" style={{ whiteSpace: 'nowrap' }}>
                        {backup.file_size ? formatBytes(backup.file_size) : '—'}
                      </td>
                      <td style={{ maxWidth: 180 }}>
                        <span className="truncate" style={{ display: 'block', color: backup.notes ? 'var(--text-secondary)' : 'var(--text-muted)' }}>
                          {backup.notes || '—'}
                        </span>
                      </td>
                      <td style={{ color: 'var(--text-muted)', whiteSpace: 'nowrap' }} title={formatDateTime(backup.created_at)}>
                        {formatRelativeTime(backup.created_at)}
                      </td>
                      <td className="align-right" onClick={(e) => e.stopPropagation()}>
                        <div style={{ display: 'inline-flex', alignItems: 'center', gap: 6 }}>
                          {backup.status === 'completed' && (
                            <button
                              type="button"
                              className="btn btn-secondary btn-sm"
                              onClick={() => openRestoreModal(backup)}
                            >
                              <RotateCcw size={13} aria-hidden="true" />
                              Restore
                            </button>
                          )}

                          <div className="menu-wrap">
                            <button
                              type="button"
                              className="btn btn-ghost btn-icon"
                              aria-label={`More actions for backup ${backup.id}`}
                              aria-expanded={openMenuId === backup.id}
                              onClick={() => setOpenMenuId((prev) => (prev === backup.id ? null : backup.id))}
                            >
                              {isBusy ? (
                                <Loader2 size={15} className="spinner" aria-hidden="true" />
                              ) : (
                                <MoreHorizontal size={15} aria-hidden="true" />
                              )}
                            </button>

                            {openMenuId === backup.id && (
                              <div className="menu-popover" role="menu">
                                <button
                                  type="button"
                                  className="menu-item"
                                  role="menuitem"
                                  onClick={() => openDetails(backup)}
                                >
                                  <Eye size={14} aria-hidden="true" />
                                  Inspect details
                                </button>
                                {backup.status === 'completed' && (
                                  <>
                                    <button
                                      type="button"
                                      className="menu-item"
                                      role="menuitem"
                                      disabled={verifyingId === backup.id}
                                      onClick={() => handleVerify(backup)}
                                    >
                                      <ShieldCheck size={14} aria-hidden="true" />
                                      Verify SHA-256
                                    </button>
                                    <button
                                      type="button"
                                      className="menu-item"
                                      role="menuitem"
                                      disabled={dryRunningId === backup.id}
                                      onClick={() => handleDryRun(backup)}
                                    >
                                      <FlaskConical size={14} aria-hidden="true" />
                                      Dry-run test restore
                                    </button>
                                    <button
                                      type="button"
                                      className="menu-item"
                                      role="menuitem"
                                      onClick={() => handleDownload(backup, false)}
                                    >
                                      <Download size={14} aria-hidden="true" />
                                      {isEncrypted ? 'Download decrypted' : 'Download'}
                                    </button>
                                    {isEncrypted && (
                                      <button
                                        type="button"
                                        className="menu-item"
                                        role="menuitem"
                                        onClick={() => handleDownload(backup, true)}
                                      >
                                        <Lock size={14} aria-hidden="true" />
                                        Download raw (.enc)
                                      </button>
                                    )}
                                  </>
                                )}
                                <div className="menu-sep" />
                                <button
                                  type="button"
                                  className="menu-item danger"
                                  role="menuitem"
                                  onClick={() => {
                                    setOpenMenuId(null);
                                    setDeleteTarget(backup);
                                  }}
                                >
                                  <Trash2 size={14} aria-hidden="true" />
                                  Delete backup
                                </button>
                              </div>
                            )}
                          </div>
                        </div>
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        )}

        {totalBackups > 0 && (
          <div className="pagination">
            <div style={{ display: 'flex', alignItems: 'center', gap: 12 }}>
              <span className="tabular">
                {(currentPage - 1) * pageSize + 1}–{Math.min(currentPage * pageSize, totalBackups)} of {totalBackups}
              </span>
              <select
                className="select"
                aria-label="Rows per page"
                style={{ width: 'auto', padding: '4px 8px', fontSize: 12.5 }}
                value={pageSize}
                onChange={(e) => updateParams({ limit: e.target.value, page: 1 })}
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
                onClick={() => updateParams({ page: currentPage - 1 })}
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
                onClick={() => updateParams({ page: currentPage + 1 })}
              >
                Next
                <ChevronRight size={14} aria-hidden="true" />
              </button>
            </div>
          </div>
        )}
      </div>

      {/* Backup Detail Slide-Over Drawer */}
      {detailBackup && (
        <div
          className="overlay-backdrop"
          role="dialog"
          aria-modal="true"
          aria-labelledby="backup-detail-title"
          onClick={() => setDetailBackup(null)}
        >
          <div className="drawer" onClick={(e) => e.stopPropagation()}>
            <div className="drawer-header">
              <div>
                <h2 id="backup-detail-title" className="drawer-title mono">
                  Backup #{detailBackup.id}
                </h2>
                <div style={{ fontSize: 12, color: 'var(--text-muted)', marginTop: 2 }}>
                  {profileMap.get(detailBackup.profile_id)?.name || `Profile #${detailBackup.profile_id}`}
                </div>
              </div>
              <button
                type="button"
                className="btn btn-ghost btn-icon"
                onClick={() => setDetailBackup(null)}
                aria-label="Close drawer"
              >
                <X size={16} aria-hidden="true" />
              </button>
            </div>

            <div className="drawer-body" style={{ display: 'flex', flexDirection: 'column', gap: 20 }}>
              <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap' }}>
                <StatusBadge status={detailBackup.status} />
                {detailBackup.file_path?.endsWith('.enc') && (
                  <span className="badge badge-info">
                    <Lock size={11} aria-hidden="true" />
                    AES-256-GCM Encrypted
                  </span>
                )}
                {detailBackup.dry_run_status === 'passed' && (
                  <span className="badge badge-success">
                    <FlaskConical size={11} aria-hidden="true" />
                    Dry-run passed
                  </span>
                )}
              </div>

              <div className="kv-grid">
                <div className="kv-label">Size</div>
                <div className="kv-value tabular">{detailBackup.file_size ? formatBytes(detailBackup.file_size) : '—'}</div>

                <div className="kv-label">Created</div>
                <div className="kv-value">{formatDateTime(detailBackup.created_at)}</div>

                <div className="kv-label">Completed</div>
                <div className="kv-value">{formatDateTime(detailBackup.completed_at)}</div>

                <div className="kv-label">Verified</div>
                <div className="kv-value">{formatDateTime(detailBackup.verified_at)}</div>

                <div className="kv-label">Storage key</div>
                <div className="kv-value">
                  <span className="mono truncate" style={{ fontSize: 12 }}>
                    {detailBackup.file_path || '—'}
                  </span>
                  {detailBackup.file_path && <CopyButton value={detailBackup.file_path} label="Copy storage key" />}
                </div>

                <div className="kv-label">SHA-256</div>
                <div className="kv-value">
                  <span className="mono truncate" style={{ fontSize: 12 }}>
                    {detailBackup.checksum || '—'}
                  </span>
                  {detailBackup.checksum && <CopyButton value={detailBackup.checksum} label="Copy SHA-256 checksum" />}
                </div>
              </div>

              {(() => {
                const parsed = parseDryRunDetails(detailBackup.dry_run_details);
                if (!parsed) return null;
                if (parsed.error) {
                  return (
                    <div>
                      <div className="field-label" style={{ marginBottom: 6 }}>Dry-run error</div>
                      <pre className="code-block">{parsed.error}</pre>
                    </div>
                  );
                }
                const entries = Object.entries(parsed).filter(([, v]) => typeof v === 'number');
                return (
                  <div>
                    <div className="field-label" style={{ marginBottom: 8 }}>
                      Archive Validation Summary ({formatRelativeTime(detailBackup.dry_run_at)})
                    </div>
                    <div className="toc-grid">
                      {entries.map(([key, val]) => (
                        <div key={key} className="toc-stat">
                          <div className="toc-stat-num">{val}</div>
                          <div className="toc-stat-lbl">{key.replace('_', ' ')}</div>
                        </div>
                      ))}
                    </div>
                  </div>
                );
              })()}

              {detailBackup.error_message && (
                <div>
                  <div className="field-label" style={{ marginBottom: 6 }}>Backup error</div>
                  <pre className="code-block">{detailBackup.error_message}</pre>
                </div>
              )}

              <div>
                <label className="field-label" htmlFor="detail-notes" style={{ display: 'block', marginBottom: 6 }}>
                  Notes
                </label>
                <textarea
                  id="detail-notes"
                  className="textarea"
                  value={noteDraft}
                  onChange={(e) => setNoteDraft(e.target.value)}
                  placeholder="Add context (e.g. pre-migration snapshot)…"
                />
                <div style={{ marginTop: 8 }}>
                  <button
                    type="button"
                    className="btn btn-secondary btn-sm"
                    onClick={handleSaveNote}
                    disabled={savingNote}
                  >
                    {savingNote ? 'Saving…' : 'Save notes'}
                  </button>
                </div>
              </div>
            </div>

            {detailBackup.status === 'completed' && (
              <div className="drawer-footer" style={{ justifyContent: 'space-between' }}>
                <div style={{ display: 'flex', gap: 6 }}>
                  <button
                    type="button"
                    className="btn btn-secondary btn-sm"
                    disabled={verifyingId === detailBackup.id}
                    onClick={() => handleVerify(detailBackup)}
                  >
                    <ShieldCheck size={13} aria-hidden="true" />
                    Verify
                  </button>
                  <button
                    type="button"
                    className="btn btn-secondary btn-sm"
                    disabled={dryRunningId === detailBackup.id}
                    onClick={() => handleDryRun(detailBackup)}
                  >
                    <FlaskConical size={13} aria-hidden="true" />
                    Dry run
                  </button>
                </div>
                <button
                  type="button"
                  className="btn btn-primary btn-sm"
                  onClick={() => {
                    const b = detailBackup;
                    setDetailBackup(null);
                    openRestoreModal(b);
                  }}
                >
                  <RotateCcw size={13} aria-hidden="true" />
                  Restore
                </button>
              </div>
            )}
          </div>
        </div>
      )}

      {/* Restore Modal */}
      {restoreBackup && (
        <div
          className="overlay-backdrop centered"
          role="dialog"
          aria-modal="true"
          aria-labelledby="restore-modal-title"
          onClick={() => !submittingRestore && setRestoreBackup(null)}
        >
          <div className="modal" onClick={(e) => e.stopPropagation()}>
            <div className="modal-header">
              <div>
                <h2 id="restore-modal-title" className="modal-title">
                  Restore Backup #{restoreBackup.id}
                </h2>
                <div style={{ fontSize: 12, color: 'var(--text-muted)', marginTop: 2 }}>
                  Source: {restoreSource?.name || `Profile #${restoreBackup.profile_id}`}
                </div>
              </div>
              <button
                type="button"
                className="btn btn-ghost btn-icon"
                onClick={() => setRestoreBackup(null)}
                disabled={submittingRestore}
                aria-label="Close modal"
              >
                <X size={16} aria-hidden="true" />
              </button>
            </div>

            <form onSubmit={handleRestoreSubmit}>
              <div className="modal-body">
                {restoreSource && (
                  <div style={{ marginBottom: 14 }}>
                    <button
                      type="button"
                      className="btn btn-secondary btn-sm"
                      onClick={prefillFromSource}
                    >
                      Pre-fill from source profile
                    </button>
                  </div>
                )}

                {targetsSourceDb && (
                  <div className="callout callout-warning" style={{ marginBottom: 14 }}>
                    <AlertTriangle size={15} style={{ flexShrink: 0, marginTop: 1 }} aria-hidden="true" />
                    <span>
                      You are targeting the original source database. Restoring will overwrite existing objects.
                    </span>
                  </div>
                )}

                {restoreSource?.database_type !== 'sqlite' && (
                  <div className="form-grid-2">
                    <div className="field">
                      <label className="field-label" htmlFor="rs-host">Target host</label>
                      <input
                        id="rs-host"
                        type="text"
                        className="input mono"
                        value={restoreData.target_host}
                        onChange={(e) => setRestoreData({ ...restoreData, target_host: e.target.value })}
                        placeholder="host.docker.internal"
                        required
                      />
                    </div>
                    <div className="field">
                      <label className="field-label" htmlFor="rs-port">Port</label>
                      <input
                        id="rs-port"
                        type="number"
                        className="input mono tabular"
                        value={restoreData.target_port}
                        onChange={(e) => setRestoreData({ ...restoreData, target_port: parseInt(e.target.value, 10) || '' })}
                        min={1}
                        max={65535}
                        required
                      />
                    </div>
                  </div>
                )}

                <div className="field">
                  <label className="field-label" htmlFor="rs-db">
                    {restoreSource?.database_type === 'sqlite'
                      ? 'Target SQLite file path'
                      : restoreSource?.database_type === 'redis'
                      ? 'Target Redis DB index'
                      : 'Target database'}
                  </label>
                  <input
                    id="rs-db"
                    type="text"
                    className="input mono"
                    value={restoreData.target_database}
                    onChange={(e) => setRestoreData({ ...restoreData, target_database: e.target.value })}
                    placeholder={
                      restoreSource?.database_type === 'sqlite'
                        ? '/data/restored.db'
                        : restoreSource?.database_type === 'redis'
                        ? '1'
                        : 'app_restored'
                    }
                    required
                  />
                </div>

                {restoreSource?.database_type !== 'sqlite' && (
                  <div className="form-grid-2">
                    <div className="field">
                      <label className="field-label" htmlFor="rs-user">
                        Username {restoreSource?.database_type === 'redis' && <span style={{ color: 'var(--text-muted)', fontWeight: 400 }}>(optional)</span>}
                      </label>
                      <input
                        id="rs-user"
                        type="text"
                        className="input mono"
                        value={restoreData.target_username}
                        onChange={(e) => setRestoreData({ ...restoreData, target_username: e.target.value })}
                        required={restoreSource?.database_type !== 'redis'}
                      />
                    </div>
                    <div className="field">
                      <label className="field-label" htmlFor="rs-pass">
                        Password {restoreSource?.database_type === 'redis' && <span style={{ color: 'var(--text-muted)', fontWeight: 400 }}>(optional)</span>}
                      </label>
                      <input
                        id="rs-pass"
                        type="password"
                        className="input"
                        value={restoreData.target_password}
                        onChange={(e) => setRestoreData({ ...restoreData, target_password: e.target.value })}
                        autoComplete="new-password"
                        required={restoreSource?.database_type !== 'redis'}
                      />
                    </div>
                  </div>
                )}
              </div>

              <div className="modal-footer">
                <button
                  type="button"
                  className="btn btn-secondary"
                  onClick={() => setRestoreBackup(null)}
                  disabled={submittingRestore}
                >
                  Cancel
                </button>
                <button type="submit" className="btn btn-primary" disabled={submittingRestore}>
                  {submittingRestore && <Loader2 size={14} className="spinner" aria-hidden="true" />}
                  Start restore
                </button>
              </div>
            </form>
          </div>
        </div>
      )}

      <ConfirmModal
        open={Boolean(deleteTarget)}
        title={`Delete backup #${deleteTarget?.id}?`}
        description="This permanently removes the backup metadata and deletes the stored archive from object storage."
        confirmLabel="Delete backup"
        loading={deleting}
        onConfirm={confirmDelete}
        onCancel={() => setDeleteTarget(null)}
      />

      {retentionOpen && (
        <div
          className="overlay-backdrop"
          role="dialog"
          aria-modal="true"
          aria-labelledby="retention-modal-title"
          onClick={() => setRetentionOpen(false)}
        >
          <div className="modal" style={{ maxWidth: 640 }} onClick={(e) => e.stopPropagation()}>
            <div className="modal-header">
              <h2 id="retention-modal-title" className="modal-title">Retention Cleanup Preview</h2>
              <button
                type="button"
                className="btn btn-ghost btn-icon"
                onClick={() => setRetentionOpen(false)}
                aria-label="Close preview"
              >
                <X size={16} aria-hidden="true" />
              </button>
            </div>
            <div className="modal-body">
              {retentionLoading ? (
                <div style={{ display: 'flex', alignItems: 'center', gap: 10, color: 'var(--text-muted)', padding: '16px 0' }}>
                  <Loader2 size={15} className="spinner" /> Computing eligible backups…
                </div>
              ) : retentionData ? (
                <>
                  <div className={`callout ${retentionData.total_backups > 0 ? 'callout-warning' : 'callout-success'}`} style={{ marginBottom: 14 }}>
                    <span>
                      {retentionData.total_backups > 0
                        ? `${retentionData.total_backups} backup(s) (${formatBytes(retentionData.total_bytes)}) would be deleted by the next daily 03:00 UTC cleanup.`
                        : 'No completed backups are currently past their retention window.'}
                    </span>
                  </div>
                  <div style={{ display: 'flex', flexDirection: 'column', gap: 10 }}>
                    {retentionData.profiles.map((p) => (
                      <div key={p.profile_id} className="panel" style={{ padding: 12 }}>
                        <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: 8 }}>
                          <div style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
                            <span className={`db-chip ${p.database_type}`}>{dbLabel(p.database_type)}</span>
                            <strong style={{ fontSize: 13.5 }}>{p.profile_name}</strong>
                          </div>
                          <span className="mono" style={{ fontSize: 12, color: 'var(--text-muted)' }}>
                            {p.retention_days === 0 ? 'Keep forever' : `${p.retention_days}d retention`}
                          </span>
                        </div>
                        {p.candidate_count > 0 && (
                          <div style={{ marginTop: 8, fontSize: 12.5, color: 'var(--text-secondary)' }}>
                            {p.candidate_count} eligible ({formatBytes(p.candidate_bytes)}):{' '}
                            {p.candidates.slice(0, 6).map((c) => `#${c.id} (${c.age_days}d)`).join(', ')}
                            {p.candidates.length > 6 ? ` +${p.candidates.length - 6} more` : ''}
                          </div>
                        )}
                      </div>
                    ))}
                  </div>
                </>
              ) : null}
            </div>
            <div className="modal-footer">
              {retentionData && retentionData.total_backups > 0 && (
                <button
                  type="button"
                  className="btn btn-danger"
                  style={{ marginRight: 'auto' }}
                  onClick={() => setCleanupConfirmOpen(true)}
                >
                  <Trash2 size={14} aria-hidden="true" />
                  Run cleanup now ({retentionData.total_backups})
                </button>
              )}
              <button type="button" className="btn btn-secondary" onClick={() => setRetentionOpen(false)}>
                Close
              </button>
            </div>
          </div>
        </div>
      )}

      <ConfirmModal
        open={cleanupConfirmOpen}
        title="Run retention cleanup now?"
        description={
          retentionData
            ? `This will permanently delete ${retentionData.total_backups} expired backup(s) (${formatBytes(retentionData.total_bytes)}) from object storage and metadata.`
            : ''
        }
        confirmLabel="Delete expired backups"
        loading={runningCleanup}
        onConfirm={handleConfirmCleanup}
        onCancel={() => setCleanupConfirmOpen(false)}
      />
    </div>
  );
}

export default Backups;
