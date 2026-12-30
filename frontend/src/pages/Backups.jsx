import React, { useState, useEffect, useCallback } from 'react';
import { toast } from 'react-toastify';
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
} from '../api';

function Backups() {
  const [profiles, setProfiles] = useState([]);
  const [backups, setBackups] = useState([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');
  const [success, setSuccess] = useState('');
  const [showRestoreForm, setShowRestoreForm] = useState(false);
  const [selectedBackup, setSelectedBackup] = useState(null);
  const [editingNotes, setEditingNotes] = useState(null);
  const [verifyingId, setVerifyingId] = useState(null);
  const [dryRunningId, setDryRunningId] = useState(null);
  const [searchTerm, setSearchTerm] = useState('');
  const [statusFilter, setStatusFilter] = useState('all');
  const [profileFilter, setProfileFilter] = useState('all');

  // Pagination state
  const [currentPage, setCurrentPage] = useState(1);
  const [pageSize, setPageSize] = useState(25);
  const [totalBackups, setTotalBackups] = useState(0);

  const [restoreData, setRestoreData] = useState({
    target_host: '',
    target_port: 5432,
    target_database: '',
    target_username: '',
    target_password: '',
  });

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
      setProfiles(profilesRes.data);
      setBackups(backupsRes.data.items || []);
      setTotalBackups(backupsRes.data.total || 0);
    } catch (err) {
      const errorMsg = 'Failed to load data';
      setError(errorMsg);
      toast.error(`❌ ${errorMsg}`);
    } finally {
      setLoading(false);
    }
  }, [currentPage, pageSize, profileFilter, statusFilter, searchTerm]);

  useEffect(() => {
    loadData();
    const interval = setInterval(loadData, 5000);
    return () => clearInterval(interval);
  }, [loadData]);

  const handleCreateBackup = async (profileId) => {
    setError('');
    setSuccess('');

    try {
      await createBackup(profileId);
      const successMsg = 'Backup started successfully';
      setSuccess(successMsg);
      toast.success(`🚀 ${successMsg}`);
      loadData();
    } catch (err) {
      const errorMsg = err.response?.data?.detail || 'Failed to start backup';
      setError(errorMsg);
      toast.error(`❌ ${errorMsg}`);
    }
  };

  const handleDeleteBackup = async (id) => {
    if (!window.confirm('Are you sure you want to delete this backup?')) return;

    try {
      await deleteBackup(id);
      const successMsg = 'Backup deleted successfully';
      setSuccess(successMsg);
      toast.success(`🗑️ ${successMsg}`);
      loadData();
    } catch (err) {
      const errorMsg = 'Failed to delete backup';
      setError(errorMsg);
      toast.error(`❌ ${errorMsg}`);
    }
  };

  const handleRestore = async (e) => {
    e.preventDefault();
    setError('');
    setSuccess('');

    try {
      await createRestore({
        backup_id: selectedBackup.id,
        ...restoreData
      });
      const successMsg = 'Restore started successfully';
      setSuccess(successMsg);
      toast.success(`🔄 ${successMsg}`);
      setShowRestoreForm(false);
      setSelectedBackup(null);
      setRestoreData({
        target_host: '',
        target_port: 5432,
        target_database: '',
        target_username: '',
        target_password: '',
      });
    } catch (err) {
      const errorMsg = err.response?.data?.detail || 'Failed to start restore';
      setError(errorMsg);
      toast.error(`❌ ${errorMsg}`);
    }
  };

  const handleDownloadBackup = async (backup) => {
    try {
      const response = await downloadBackup(backup.id);
      
      // Create blob from response data
      const blob = new Blob([response.data]);
      const url = window.URL.createObjectURL(blob);
      
      // Create download link and trigger download
      const link = document.createElement('a');
      link.href = url;
      link.download = backup.file_path ? backup.file_path.split('/').pop() : `backup-${backup.id}.sql.gz`;
      document.body.appendChild(link);
      link.click();
      document.body.removeChild(link);
      
      // Clean up
      window.URL.revokeObjectURL(url);
      
      const successMsg = 'Download started successfully';
      setSuccess(successMsg);
      toast.success(`⬇️ ${successMsg}`);
    } catch (err) {
      const errorMsg = err.response?.data?.detail || 'Failed to download backup';
      setError(errorMsg);
      toast.error(`❌ ${errorMsg}`);
    }
  };

  const handleVerifyBackup = async (backup) => {
    setVerifyingId(backup.id);
    setError('');
    setSuccess('');
    try {
      const res = await verifyBackup(backup.id);
      if (res.data.verified) {
        setSuccess(res.data.message);
        toast.success(`✅ Backup #${backup.id}: ${res.data.message}`);
      } else {
        setError(res.data.message);
        toast.error(`❌ Backup #${backup.id}: ${res.data.message}`);
      }
      loadData();
    } catch (err) {
      const errorMsg = err.response?.data?.detail || 'Failed to verify backup';
      setError(errorMsg);
      toast.error(`❌ ${errorMsg}`);
    } finally {
      setVerifyingId(null);
    }
  };

  const handleDryRunBackup = async (backup) => {
    setDryRunningId(backup.id);
    setError('');
    setSuccess('');
    try {
      const res = await dryRunRestore(backup.id);
      if (res.data.passed) {
        setSuccess(res.data.message);
        toast.success(`🧪 Backup #${backup.id}: ${res.data.message}`);
      } else {
        setError(res.data.message);
        toast.error(`❌ Backup #${backup.id}: ${res.data.message}`);
      }
      loadData();
    } catch (err) {
      const errorMsg = err.response?.data?.detail || 'Dry-run restore failed';
      setError(errorMsg);
      toast.error(`❌ ${errorMsg}`);
    } finally {
      setDryRunningId(null);
    }
  };

  const handleSaveNotes = async (backupId, notes) => {
    try {
      await updateBackupNotes(backupId, notes);
      const successMsg = 'Notes updated successfully';
      setSuccess(successMsg);
      toast.success(`📝 ${successMsg}`);
      setEditingNotes(null);
      loadData();
    } catch (err) {
      const errorMsg = 'Failed to update notes';
      setError(errorMsg);
      toast.error(`❌ ${errorMsg}`);
    }
  };

  if (loading) {
    return <div className="container"><div className="loading">Loading...</div></div>;
  }

  return (
    <div className="container">
      <h1>💾 Backups</h1>

      {error && <div className="error">{error}</div>}
      {success && <div className="success">{success}</div>}

      {/* Search and Filter Section */}
      <div className="card" style={{ marginBottom: '24px' }}>
        <div style={{ display: 'grid', gridTemplateColumns: '2fr 1fr 1fr', gap: '16px', alignItems: 'end' }}>
          <div className="form-group" style={{ marginBottom: 0 }}>
            <label>🔍 Search by ID or Notes</label>
            <input
              type="text"
              placeholder="Search backups..."
              value={searchTerm}
              onChange={(e) => {
                setSearchTerm(e.target.value);
                setCurrentPage(1);
              }}
            />
          </div>
          
          <div className="form-group" style={{ marginBottom: 0 }}>
            <label>Filter by Status</label>
            <select
              value={statusFilter}
              onChange={(e) => {
                setStatusFilter(e.target.value);
                setCurrentPage(1);
              }}
            >
              <option value="all">All Statuses</option>
              <option value="completed">✓ Completed</option>
              <option value="in_progress">⏳ In Progress</option>
              <option value="failed">✗ Failed</option>
              <option value="pending">⏸️ Pending</option>
            </select>
          </div>
          
          <div className="form-group" style={{ marginBottom: 0 }}>
            <label>Filter by Profile</label>
            <select
              value={profileFilter}
              onChange={(e) => {
                setProfileFilter(e.target.value);
                setCurrentPage(1);
              }}
            >
              <option value="all">All Profiles</option>
              {profiles.map(profile => (
                <option key={profile.id} value={profile.id}>{profile.name}</option>
              ))}
            </select>
          </div>
        </div>
        
        {(searchTerm || statusFilter !== 'all' || profileFilter !== 'all') && (
          <div style={{ marginTop: '12px', fontSize: '14px', color: 'rgba(0,0,0,0.6)' }}>
            Showing {backups.length} of {totalBackups} matching backups
            {(searchTerm || statusFilter !== 'all' || profileFilter !== 'all') && (
              <button
                onClick={() => {
                  setSearchTerm('');
                  setStatusFilter('all');
                  setProfileFilter('all');
                  setCurrentPage(1);
                }}
                style={{
                  marginLeft: '12px',
                  padding: '4px 10px',
                  fontSize: '12px',
                  border: 'none',
                  background: 'rgba(102, 126, 234, 0.1)',
                  color: '#667eea',
                  borderRadius: '6px',
                  cursor: 'pointer'
                }}
              >
                ✖ Clear filters
              </button>
            )}
          </div>
        )}
      </div>

      {showRestoreForm && selectedBackup && (
        <div className="card">
          <h2>🔄 Restore Backup #{selectedBackup.id}</h2>
          <form onSubmit={handleRestore}>
            <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: '16px' }}>
              <div className="form-group">
                <label>Target Host</label>
                <input
                  type="text"
                  value={restoreData.target_host}
                  onChange={(e) => setRestoreData({ ...restoreData, target_host: e.target.value })}
                  required
                />
              </div>

              <div className="form-group">
                <label>Target Port</label>
                <input
                  type="number"
                  value={restoreData.target_port}
                  onChange={(e) => setRestoreData({ ...restoreData, target_port: parseInt(e.target.value) })}
                  required
                />
              </div>
            </div>

            <div className="form-group">
              <label>Target Database</label>
              <input
                type="text"
                value={restoreData.target_database}
                onChange={(e) => setRestoreData({ ...restoreData, target_database: e.target.value })}
                required
              />
            </div>

            <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: '16px' }}>
              <div className="form-group">
                <label>Target Username</label>
                <input
                  type="text"
                  value={restoreData.target_username}
                  onChange={(e) => setRestoreData({ ...restoreData, target_username: e.target.value })}
                  required
                />
              </div>

              <div className="form-group">
                <label>Target Password</label>
                <input
                  type="password"
                  value={restoreData.target_password}
                  onChange={(e) => setRestoreData({ ...restoreData, target_password: e.target.value })}
                  required
                />
              </div>
            </div>

            <div style={{ display: 'flex', gap: '10px' }}>
              <button type="submit" className="btn btn-success">▶️ Start Restore</button>
              <button
                type="button"
                className="btn btn-secondary"
                onClick={() => {
                  setShowRestoreForm(false);
                  setSelectedBackup(null);
                }}
              >
                ✖ Cancel
              </button>
            </div>
          </form>
        </div>
      )}

      {profiles.map(profile => {
        const profileBackups = backups.filter(b => b.profile_id === profile.id);
        
        // Skip profiles with no matching backups when filters are active
        if (profileBackups.length === 0 && (searchTerm || statusFilter !== 'all' || profileFilter !== 'all')) {
          return null;
        }
        
        return (
          <div key={profile.id} className="card">
            <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: '20px' }}>
              <h2 style={{ display: 'flex', alignItems: 'center', gap: '10px' }}>
                💼 {profile.name}
                <span style={{ fontSize: '14px', fontWeight: '400', color: 'rgba(0,0,0,0.5)' }}>
                  ({profileBackups.length} {profileBackups.length === 1 ? 'backup' : 'backups'})
                </span>
              </h2>
              <button
                className="btn btn-primary"
                onClick={() => handleCreateBackup(profile.id)}
              >
                ➕ Create Backup
              </button>
            </div>

            {profileBackups.length === 0 ? (
              <div className="empty-state">
                <div style={{ fontSize: '48px', marginBottom: '12px' }}>📦</div>
                <p>No backups yet for this profile</p>
              </div>
            ) : (
              <div style={{ overflowX: 'auto' }}>
                <table className="table">
                  <thead>
                    <tr>
                      <th>ID</th>
                      <th>Status</th>
                      <th>Integrity</th>
                      <th>Size</th>
                      <th>Notes</th>
                      <th>Created</th>
                      <th>Completed</th>
                      <th>Error</th>
                      <th>Actions</th>
                    </tr>
                  </thead>
                  <tbody>
                  {profileBackups.map(backup => (
                    <tr key={backup.id}>
                      <td><strong>#{backup.id}</strong></td>
                      <td>
                        <span className={`badge badge-${
                          backup.status === 'completed' ? 'success' :
                          backup.status === 'failed' ? 'danger' :
                          backup.status === 'in_progress' ? 'warning' : 'info'
                        }`} style={{ whiteSpace: 'nowrap' }}>
                          {backup.status === 'completed' ? '✓ ' : backup.status === 'failed' ? '✗ ' : backup.status === 'in_progress' ? '⏳ ' : ''}
                          {backup.status.replace('_', ' ')}
                        </span>
                      </td>
                      <td style={{ fontSize: '12px' }}>
                        <div style={{ display: 'flex', flexDirection: 'column', gap: '4px', alignItems: 'flex-start' }}>
                          {backup.file_path && backup.file_path.endsWith('.enc') && (
                            <span
                              className="badge badge-info"
                              style={{ padding: '2px 8px', fontSize: '11px', whiteSpace: 'nowrap' }}
                              title="Encrypted at rest with streaming AES-256-GCM"
                            >
                              🔒 AES-256
                            </span>
                          )}
                          {backup.dry_run_status === 'passed' ? (
                            <span
                              className="badge badge-success"
                              style={{ padding: '2px 8px', fontSize: '11px', whiteSpace: 'nowrap' }}
                              title={`Dry-run passed ${backup.dry_run_at ? new Date(backup.dry_run_at).toLocaleString() : ''}${backup.dry_run_details ? `\n${backup.dry_run_details}` : ''}`}
                            >
                              🧪 Tested
                            </span>
                          ) : backup.dry_run_status === 'failed' ? (
                            <span
                              className="badge badge-danger"
                              style={{ padding: '2px 8px', fontSize: '11px', whiteSpace: 'nowrap' }}
                              title={`Dry-run failed ${backup.dry_run_at ? new Date(backup.dry_run_at).toLocaleString() : ''}${backup.dry_run_details ? `\n${backup.dry_run_details}` : ''}`}
                            >
                              ✗ Test Failed
                            </span>
                          ) : backup.verified_at ? (
                            <span
                              className="badge badge-success"
                              style={{ padding: '2px 8px', fontSize: '11px', whiteSpace: 'nowrap' }}
                              title={`Verified ${new Date(backup.verified_at).toLocaleString()}${backup.checksum ? `\nSHA-256: ${backup.checksum}` : ''}`}
                            >
                              ✓ Verified
                            </span>
                          ) : backup.checksum ? (
                            <span
                              style={{ color: '#6b7280', fontFamily: 'monospace' }}
                              title={`SHA-256: ${backup.checksum}`}
                            >
                              {backup.checksum.slice(0, 8)}…
                            </span>
                          ) : (
                            <span style={{ color: 'rgba(0,0,0,0.4)' }}>—</span>
                          )}
                        </div>
                      </td>
                      <td style={{ whiteSpace: 'nowrap' }}>
                        {backup.file_size
                          ? backup.file_size < 1024 * 1024
                            ? `${(backup.file_size / 1024).toFixed(1)} KB`
                            : `${(backup.file_size / 1024 / 1024).toFixed(2)} MB`
                          : '—'}
                      </td>
                      <td style={{ maxWidth: '250px' }}>
                        {editingNotes === backup.id ? (
                          <div style={{ display: 'flex', gap: '4px' }}>
                            <input
                              type="text"
                              defaultValue={backup.notes || ''}
                              onKeyDown={(e) => {
                                if (e.key === 'Enter') {
                                  handleSaveNotes(backup.id, e.target.value);
                                } else if (e.key === 'Escape') {
                                  setEditingNotes(null);
                                }
                              }}
                              autoFocus
                              style={{ 
                                fontSize: '13px', 
                                padding: '4px 8px',
                                border: '1px solid #667eea',
                                borderRadius: '4px',
                                flex: 1
                              }}
                            />
                            <button
                              onClick={(e) => {
                                const input = e.target.previousSibling;
                                handleSaveNotes(backup.id, input.value);
                              }}
                              style={{
                                padding: '4px 8px',
                                fontSize: '12px',
                                background: '#10b981',
                                color: 'white',
                                border: 'none',
                                borderRadius: '4px',
                                cursor: 'pointer'
                              }}
                            >
                              ✓
                            </button>
                            <button
                              onClick={() => setEditingNotes(null)}
                              style={{
                                padding: '4px 8px',
                                fontSize: '12px',
                                background: '#ef4444',
                                color: 'white',
                                border: 'none',
                                borderRadius: '4px',
                                cursor: 'pointer'
                              }}
                            >
                              ✗
                            </button>
                          </div>
                        ) : (
                          <div
                            onClick={() => setEditingNotes(backup.id)}
                            style={{
                              cursor: 'pointer',
                              padding: '4px 8px',
                              borderRadius: '4px',
                              fontSize: '13px',
                              color: backup.notes ? '#000' : 'rgba(0,0,0,0.4)',
                              border: '1px solid transparent',
                              transition: 'all 0.2s'
                            }}
                            onMouseEnter={(e) => {
                              e.target.style.border = '1px solid rgba(102, 126, 234, 0.3)';
                              e.target.style.background = 'rgba(102, 126, 234, 0.05)';
                            }}
                            onMouseLeave={(e) => {
                              e.target.style.border = '1px solid transparent';
                              e.target.style.background = 'transparent';
                            }}
                            title="Click to edit notes"
                          >
                            {backup.notes || '📝 Add notes...'}
                          </div>
                        )}
                      </td>
                      <td style={{ fontSize: '13px' }}>{new Date(backup.created_at).toLocaleString()}</td>
                      <td style={{ fontSize: '13px' }}>{backup.completed_at ? new Date(backup.completed_at).toLocaleString() : '—'}</td>
                      <td style={{ maxWidth: '400px' }}>
                        {backup.error_message ? (
                          <details style={{ cursor: 'pointer' }}>
                            <summary style={{ 
                              color: '#ef4444', 
                              fontWeight: '500',
                              fontSize: '13px',
                              padding: '4px',
                              borderRadius: '4px',
                              display: 'inline-block'
                            }}>
                              ⚠️ Error Details
                            </summary>
                            <div style={{
                              marginTop: '8px',
                              padding: '10px',
                              backgroundColor: 'rgba(239, 68, 68, 0.1)',
                              border: '1px solid rgba(239, 68, 68, 0.2)',
                              borderRadius: '6px',
                              fontSize: '12px',
                              color: '#dc2626',
                              wordWrap: 'break-word',
                              whiteSpace: 'normal',
                              maxWidth: '400px'
                            }}>
                              {backup.error_message}
                            </div>
                          </details>
                        ) : (
                          <span style={{ color: 'rgba(0,0,0,0.4)' }}>—</span>
                        )}
                      </td>
                      <td>
                        <div style={{ display: 'flex', gap: '6px', flexWrap: 'wrap' }}>
                          {backup.status === 'completed' && (
                            <>
                              <button
                                className="btn btn-secondary"
                                onClick={() => handleVerifyBackup(backup)}
                                disabled={verifyingId === backup.id}
                                style={{ padding: '6px 12px', fontSize: '13px' }}
                                title="Verify SHA-256 checksum in storage"
                              >
                                {verifyingId === backup.id ? '⏳ Checking...' : '🔍 Verify'}
                              </button>
                              <button
                                className="btn btn-warning"
                                onClick={() => handleDryRunBackup(backup)}
                                disabled={dryRunningId === backup.id}
                                style={{ padding: '6px 12px', fontSize: '13px' }}
                                title="Decrypt, decompress, and validate archive structure"
                              >
                                {dryRunningId === backup.id ? '⏳ Testing...' : '🧪 Dry Run'}
                              </button>
                              <button
                                className="btn btn-primary"
                                onClick={() => handleDownloadBackup(backup)}
                                style={{ padding: '6px 12px', fontSize: '13px' }}
                                title="Download backup file"
                              >
                                ⬇️ Download
                              </button>
                              <button
                                className="btn btn-success"
                                onClick={() => {
                                  setSelectedBackup(backup);
                                  setShowRestoreForm(true);
                                }}
                                style={{ padding: '6px 12px', fontSize: '13px' }}
                              >
                                🔄 Restore
                              </button>
                            </>
                          )}
                          <button
                            className="btn btn-danger"
                            onClick={() => handleDeleteBackup(backup.id)}
                            style={{ padding: '6px 12px', fontSize: '13px' }}
                          >
                            🗑️ Delete
                          </button>
                        </div>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
            )}
          </div>
        );
      })}

      {/* Pagination Controls */}
      {totalBackups > 0 && (
        <div className="card" style={{ marginTop: '20px' }}>
          <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: '16px' }}>
            {/* Page info and size selector */}
            <div style={{ display: 'flex', alignItems: 'center', gap: '16px' }}>
              <span style={{ fontSize: '14px', color: 'rgba(0,0,0,0.6)' }}>
                Showing {((currentPage - 1) * pageSize) + 1} - {Math.min(currentPage * pageSize, totalBackups)} of {totalBackups}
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
                  const totalPages = Math.ceil(totalBackups / pageSize);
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
                disabled={currentPage >= Math.ceil(totalBackups / pageSize)}
                className="btn btn-secondary"
                style={{ padding: '6px 12px', fontSize: '13px' }}
              >
                Next ▶
              </button>
              <button
                onClick={() => setCurrentPage(Math.ceil(totalBackups / pageSize))}
                disabled={currentPage >= Math.ceil(totalBackups / pageSize)}
                className="btn btn-secondary"
                style={{ padding: '6px 12px', fontSize: '13px' }}
              >
                Last ⏭
              </button>
            </div>
          </div>
        </div>
      )}

      {profiles.length === 0 && (
        <div className="card">
          <div className="empty-state">
            <div style={{ fontSize: '64px', marginBottom: '16px' }}>💾</div>
            <h3>No profiles yet</h3>
            <p>Create a backup profile first to start creating backups</p>
          </div>
        </div>
      )}
    </div>
  );
}

export default Backups;
