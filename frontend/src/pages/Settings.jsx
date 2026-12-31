import React, { useState, useEffect } from 'react';
import { toast } from 'react-toastify';
import { Bell, Mail, Webhook, Send, Save, Trash2, Loader2, CheckCircle2, AlertCircle, KeyRound, Copy, Check, Plus, HardDrive, PlugZap, RefreshCw, Shield } from 'lucide-react';
import {
  getAlertSettings,
  updateAlertSettings,
  sendTestAlert,
  getApiTokens,
  createApiToken,
  revokeApiToken,
  getDestinations,
  createDestination,
  deleteDestination,
  testDestination,
  getKeyringStatus,
  reencryptCredentials,
} from '../api';
import { formatRelativeTime } from '../utils';

const AVAILABLE_SCOPES = [
  { id: 'backups:write', label: 'backups:write' },
  { id: 'backups:read', label: 'backups:read' },
  { id: 'profiles:read', label: 'profiles:read' },
  { id: 'profiles:write', label: 'profiles:write' },
  { id: 'restores:write', label: 'restores:write' },
  { id: 'audit:read', label: 'audit:read' },
  { id: 'metrics:read', label: 'metrics:read' },
];

function Settings() {
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [testing, setTesting] = useState(false);
  const [testResult, setTestResult] = useState(null);
  const [tokens, setTokens] = useState([]);
  const [tokenName, setTokenName] = useState('');
  const [tokenScopes, setTokenScopes] = useState(['backups:read', 'backups:write', 'profiles:read']);
  const [tokenExpiry, setTokenExpiry] = useState('90');
  const [creatingToken, setCreatingToken] = useState(false);
  const [createdToken, setCreatedToken] = useState(null);
  const [copiedToken, setCopiedToken] = useState(false);
  const [destinations, setDestinations] = useState([]);
  const [destForm, setDestForm] = useState({
    name: '',
    provider: 's3',
    endpoint: '',
    bucket: '',
    region: '',
    use_ssl: true,
    access_key: '',
    secret_key: '',
    object_lock_enabled: false,
    object_lock_mode: 'GOVERNANCE',
    object_lock_days: 7,
  });
  const [savingDest, setSavingDest] = useState(false);
  const [testingDestId, setTestingDestId] = useState(null);
  const [keyring, setKeyring] = useState(null);
  const [reencrypting, setReencrypting] = useState(false);
  const [meta, setMeta] = useState({
    webhook_configured: false,
    webhook_url_preview: null,
    webhook_type: null,
    smtp_server_configured: false,
    using_env_webhook_fallback: false,
    using_env_email_fallback: false,
  });
  const [form, setForm] = useState({
    webhook_enabled: false,
    webhook_url: '',
    email_enabled: false,
    alert_email_to: '',
    notify_on_backup_failure: true,
    notify_on_restore_failure: true,
    notify_on_verify_failure: true,
  });

  const applyResponse = (data) => {
    setMeta({
      webhook_configured: data.webhook_configured,
      webhook_url_preview: data.webhook_url_preview,
      webhook_type: data.webhook_type,
      smtp_server_configured: data.smtp_server_configured,
      using_env_webhook_fallback: data.using_env_webhook_fallback,
      using_env_email_fallback: data.using_env_email_fallback,
    });
    setForm({
      webhook_enabled: data.webhook_enabled,
      webhook_url: '',
      email_enabled: data.email_enabled,
      alert_email_to: data.alert_email_to || '',
      notify_on_backup_failure: data.notify_on_backup_failure,
      notify_on_restore_failure: data.notify_on_restore_failure,
      notify_on_verify_failure: data.notify_on_verify_failure,
    });
  };

  useEffect(() => {
    (async () => {
      try {
        const [alertRes, tokRes, destRes, keyRes] = await Promise.all([
          getAlertSettings(),
          getApiTokens(),
          getDestinations(),
          getKeyringStatus(),
        ]);
        applyResponse(alertRes.data);
        setTokens(tokRes.data || []);
        setDestinations(destRes.data || []);
        setKeyring(keyRes.data || null);
      } catch {
        toast.error('Failed to load settings');
      } finally {
        setLoading(false);
      }
    })();
  }, []);

  const handleCreateDestination = async (e) => {
    e.preventDefault();
    setSavingDest(true);
    try {
      await createDestination({
        ...destForm,
        object_lock_days: Number(destForm.object_lock_days || 0),
      });
      const res = await getDestinations();
      setDestinations(res.data || []);
      setDestForm({
        name: '',
        provider: 's3',
        endpoint: '',
        bucket: '',
        region: '',
        use_ssl: true,
        access_key: '',
        secret_key: '',
        object_lock_enabled: false,
        object_lock_mode: 'GOVERNANCE',
        object_lock_days: 7,
      });
      toast.success('Storage destination added');
    } catch (err) {
      toast.error(err.response?.data?.detail || 'Failed to add destination');
    } finally {
      setSavingDest(false);
    }
  };

  const handleTestDestination = async (dest) => {
    setTestingDestId(dest.id);
    try {
      const res = await testDestination(dest.id);
      if (res.data.success) toast.success(res.data.message);
      else toast.error(res.data.message);
    } catch {
      toast.error('Destination connection test failed');
    } finally {
      setTestingDestId(null);
    }
  };

  const handleDeleteDestination = async (dest) => {
    try {
      await deleteDestination(dest.id);
      setDestinations((prev) => prev.filter((d) => d.id !== dest.id));
      toast.info(`Removed destination "${dest.name}"`);
    } catch {
      toast.error('Failed to delete destination');
    }
  };

  const handleReencrypt = async () => {
    setReencrypting(true);
    try {
      const res = await reencryptCredentials();
      toast.success(res.data.message);
    } catch (err) {
      toast.error(err.response?.data?.detail || 'Failed to re-encrypt credentials');
    } finally {
      setReencrypting(false);
    }
  };

  const toggleScope = (scope) => {
    setTokenScopes((prev) =>
      prev.includes(scope) ? prev.filter((s) => s !== scope) : [...prev, scope]
    );
  };

  const handleCreateToken = async (e) => {
    e.preventDefault();
    if (!tokenName.trim()) return;
    if (tokenScopes.length === 0) {
      toast.warning('Select at least one scope');
      return;
    }
    setCreatingToken(true);
    try {
      const res = await createApiToken({
        name: tokenName.trim(),
        scopes: tokenScopes,
        expires_in_days: tokenExpiry ? parseInt(tokenExpiry, 10) : null,
      });
      setCreatedToken(res.data.token);
      setCopiedToken(false);
      setTokenName('');
      const listRes = await getApiTokens();
      setTokens(listRes.data || []);
      toast.success('API token created — copy it now');
    } catch (err) {
      toast.error(err.response?.data?.detail || 'Failed to create API token');
    } finally {
      setCreatingToken(false);
    }
  };

  const handleRevokeToken = async (tok) => {
    try {
      await revokeApiToken(tok.id);
      const listRes = await getApiTokens();
      setTokens(listRes.data || []);
      toast.info(`Revoked token "${tok.name}"`);
    } catch {
      toast.error('Failed to revoke token');
    }
  };

  const handleCopyToken = async () => {
    if (!createdToken) return;
    try {
      await navigator.clipboard.writeText(createdToken);
      setCopiedToken(true);
      setTimeout(() => setCopiedToken(false), 1800);
    } catch {
      toast.error('Copy failed');
    }
  };

  const handleSave = async (e) => {
    e.preventDefault();
    setSaving(true);
    setTestResult(null);
    try {
      const payload = {
        webhook_enabled: form.webhook_enabled,
        webhook_url: form.webhook_url.trim() || null,
        clear_webhook: false,
        email_enabled: form.email_enabled,
        alert_email_to: form.alert_email_to,
        notify_on_backup_failure: form.notify_on_backup_failure,
        notify_on_restore_failure: form.notify_on_restore_failure,
        notify_on_verify_failure: form.notify_on_verify_failure,
      };
      const res = await updateAlertSettings(payload);
      applyResponse(res.data);
      toast.success('Alert settings saved');
    } catch (err) {
      toast.error(err.response?.data?.detail || 'Failed to save alert settings');
    } finally {
      setSaving(false);
    }
  };

  const handleClearWebhook = async () => {
    setSaving(true);
    try {
      const res = await updateAlertSettings({
        webhook_enabled: false,
        clear_webhook: true,
        email_enabled: form.email_enabled,
        alert_email_to: form.alert_email_to,
        notify_on_backup_failure: form.notify_on_backup_failure,
        notify_on_restore_failure: form.notify_on_restore_failure,
        notify_on_verify_failure: form.notify_on_verify_failure,
      });
      applyResponse(res.data);
      toast.info('Saved webhook cleared');
    } catch {
      toast.error('Failed to clear webhook');
    } finally {
      setSaving(false);
    }
  };

  const handleTest = async () => {
    setTesting(true);
    setTestResult(null);
    try {
      const res = await sendTestAlert();
      setTestResult(res.data);
      if (!res.data.configured) toast.info(res.data.message);
      else if (res.data.message.includes('successfully')) toast.success(res.data.message);
      else toast.warning(res.data.message);
    } catch (err) {
      toast.error(err.response?.data?.detail || 'Failed to send test alert');
    } finally {
      setTesting(false);
    }
  };

  if (loading) {
    return (
      <div style={{ display: 'flex', alignItems: 'center', gap: 10, color: 'var(--text-muted)', padding: '32px 0' }}>
        <Loader2 size={16} className="spinner" aria-hidden="true" />
        <span>Loading settings…</span>
      </div>
    );
  }

  return (
    <div style={{ maxWidth: 960 }}>
      <div className="page-header">
        <div>
          <h1 className="page-title">Alert Settings</h1>
          <p className="page-subtitle">
            Configure personal webhook and email failure alerts. Stored webhook URLs are Fernet-encrypted at rest.
          </p>
        </div>
        <div className="page-header-actions">
          <button type="button" className="btn btn-secondary" onClick={handleTest} disabled={testing}>
            {testing ? <Loader2 size={14} className="spinner" aria-hidden="true" /> : <Send size={14} aria-hidden="true" />}
            Send test alert
          </button>
        </div>
      </div>

      {testResult && (
        <div
          className={`callout ${
            !testResult.configured
              ? 'callout-warning'
              : testResult.message.includes('successfully')
              ? 'callout-success'
              : 'callout-error'
          }`}
          style={{ marginBottom: 18, flexDirection: 'column', gap: 6 }}
        >
          <div style={{ display: 'flex', alignItems: 'center', gap: 8, fontWeight: 500 }}>
            {testResult.message.includes('successfully') ? (
              <CheckCircle2 size={15} aria-hidden="true" />
            ) : (
              <AlertCircle size={15} aria-hidden="true" />
            )}
            <span>{testResult.message}</span>
          </div>
          {Object.keys(testResult.results || {}).length > 0 && (
            <div className="mono" style={{ fontSize: 12 }}>
              {Object.entries(testResult.results)
                .map(([k, v]) => `${k}: ${v}`)
                .join(' · ')}
            </div>
          )}
        </div>
      )}

      <form onSubmit={handleSave} style={{ display: 'flex', flexDirection: 'column', gap: 18 }}>
        {/* Webhook Channel */}
        <div className="panel">
          <div className="panel-header">
            <div className="panel-title">
              <Webhook size={15} aria-hidden="true" />
              Webhook Notifications
            </div>
            <div style={{ display: 'flex', gap: 6, alignItems: 'center' }}>
              {meta.webhook_configured && (
                <span className="badge badge-success">{meta.webhook_type || 'Saved'}</span>
              )}
              {meta.using_env_webhook_fallback && (
                <span className="badge badge-info">Using .env fallback</span>
              )}
            </div>
          </div>
          <div className="panel-padded" style={{ display: 'flex', flexDirection: 'column', gap: 14 }}>
            <div
              className="toggle-row"
              onClick={() => setForm((prev) => ({ ...prev, webhook_enabled: !prev.webhook_enabled }))}
            >
              <div>
                <div className="toggle-title">Enable custom webhook alerts</div>
                <div className="toggle-desc">Supports Slack, Discord, and generic JSON webhook endpoints.</div>
              </div>
              <button
                type="button"
                role="switch"
                aria-checked={form.webhook_enabled}
                aria-label="Enable custom webhook alerts"
                className="switch"
                onClick={(e) => {
                  e.stopPropagation();
                  setForm((prev) => ({ ...prev, webhook_enabled: !prev.webhook_enabled }));
                }}
              >
                <span className="switch-thumb" />
              </button>
            </div>

            <div className="field" style={{ marginBottom: 0 }}>
              <label className="field-label" htmlFor="st-webhook">
                Webhook URL
              </label>
              <div style={{ display: 'flex', gap: 8 }}>
                <input
                  id="st-webhook"
                  type="url"
                  className="input mono"
                  value={form.webhook_url}
                  onChange={(e) => setForm((prev) => ({ ...prev, webhook_url: e.target.value }))}
                  placeholder={
                    meta.webhook_configured
                      ? `Saved (${meta.webhook_url_preview}) — paste new URL to replace…`
                      : 'https://hooks.slack.com/services/…'
                  }
                  autoComplete="off"
                  spellCheck={false}
                />
                {meta.webhook_configured && (
                  <button
                    type="button"
                    className="btn btn-danger-ghost btn-icon"
                    onClick={handleClearWebhook}
                    disabled={saving}
                    title="Remove saved webhook"
                    aria-label="Remove saved webhook"
                    style={{ width: 38, height: 38 }}
                  >
                    <Trash2 size={15} aria-hidden="true" />
                  </button>
                )}
              </div>
              <span className="field-hint">
                Leave blank to keep your existing encrypted webhook URL.
              </span>
            </div>
          </div>
        </div>

        {/* Email Channel */}
        <div className="panel">
          <div className="panel-header">
            <div className="panel-title">
              <Mail size={15} aria-hidden="true" />
              Email Notifications
            </div>
            <span className={`badge ${meta.smtp_server_configured ? 'badge-success' : 'badge-neutral'}`}>
              {meta.smtp_server_configured ? 'SMTP server ready' : 'SMTP not configured in .env'}
            </span>
          </div>
          <div className="panel-padded" style={{ display: 'flex', flexDirection: 'column', gap: 14 }}>
            <div
              className="toggle-row"
              onClick={() => setForm((prev) => ({ ...prev, email_enabled: !prev.email_enabled }))}
            >
              <div>
                <div className="toggle-title">Enable email failure alerts</div>
                <div className="toggle-desc">
                  Requires global <span className="mono">SMTP_HOST</span> credentials in server <span className="mono">.env</span>.
                </div>
              </div>
              <button
                type="button"
                role="switch"
                aria-checked={form.email_enabled}
                aria-label="Enable email failure alerts"
                className="switch"
                onClick={(e) => {
                  e.stopPropagation();
                  setForm((prev) => ({ ...prev, email_enabled: !prev.email_enabled }));
                }}
              >
                <span className="switch-thumb" />
              </button>
            </div>

            <div className="field" style={{ marginBottom: 0 }}>
              <label className="field-label" htmlFor="st-email">
                Recipient email address(es)
              </label>
              <input
                id="st-email"
                type="text"
                className="input mono"
                value={form.alert_email_to}
                onChange={(e) => setForm((prev) => ({ ...prev, alert_email_to: e.target.value }))}
                placeholder="ops@company.com, oncall@company.com"
                spellCheck={false}
              />
              <span className="field-hint">Comma-separated list of addresses.</span>
            </div>
          </div>
        </div>

        {/* Event Toggles */}
        <div className="panel">
          <div className="panel-header">
            <div className="panel-title">
              <Bell size={15} aria-hidden="true" />
              Trigger Events
            </div>
          </div>
          <div className="panel-padded" style={{ display: 'flex', flexDirection: 'column', gap: 10 }}>
            {[
              {
                key: 'notify_on_backup_failure',
                title: 'Backup failures',
                desc: 'Alert when a manual or scheduled backup fails.',
              },
              {
                key: 'notify_on_restore_failure',
                title: 'Restore failures',
                desc: 'Alert when a restore job fails.',
              },
              {
                key: 'notify_on_verify_failure',
                title: 'Verification & dry-run failures',
                desc: 'Alert on SHA-256 mismatches or failed automatic/manual dry-run tests.',
              },
            ].map(({ key, title, desc }) => (
              <div
                key={key}
                className="toggle-row"
                onClick={() => setForm((prev) => ({ ...prev, [key]: !prev[key] }))}
              >
                <div>
                  <div className="toggle-title">{title}</div>
                  <div className="toggle-desc">{desc}</div>
                </div>
                <button
                  type="button"
                  role="switch"
                  aria-checked={form[key]}
                  aria-label={title}
                  className="switch"
                  onClick={(e) => {
                    e.stopPropagation();
                    setForm((prev) => ({ ...prev, [key]: !prev[key] }));
                  }}
                >
                  <span className="switch-thumb" />
                </button>
              </div>
            ))}
          </div>
        </div>

        <div style={{ display: 'flex', justifyContent: 'flex-end', gap: 10 }}>
          <button type="submit" className="btn btn-primary" disabled={saving}>
            {saving ? <Loader2 size={14} className="spinner" aria-hidden="true" /> : <Save size={14} aria-hidden="true" />}
            {saving ? 'Saving…' : 'Save alert settings'}
          </button>
        </div>
      </form>

      {/* Scoped API Tokens */}
      <div className="panel" style={{ marginTop: 18 }}>
        <div className="panel-header">
          <div className="panel-title">
            <KeyRound size={15} aria-hidden="true" />
            API Tokens (CI/CD Automation)
          </div>
        </div>
        <div className="panel-padded">
          <p className="field-hint" style={{ marginBottom: 14 }}>
            Create revocable bearer tokens (<span className="mono">sfd_…</span>) to trigger pre-deploy backups or scrape{' '}
            <span className="mono">/metrics</span> without sharing your login password.
          </p>

          {createdToken && (
            <div className="callout callout-success" style={{ marginBottom: 14, alignItems: 'center', justifyContent: 'space-between', flexWrap: 'wrap', gap: 10 }}>
              <div style={{ minWidth: 0 }}>
                <div style={{ fontWeight: 600, fontSize: 12.5, marginBottom: 3 }}>
                  Copy your new token now — it won&apos;t be shown again
                </div>
                <code className="mono" style={{ fontSize: 12, wordBreak: 'break-all' }}>{createdToken}</code>
              </div>
              <button type="button" className="btn btn-secondary btn-sm" onClick={handleCopyToken}>
                {copiedToken ? <Check size={13} /> : <Copy size={13} />}
                {copiedToken ? 'Copied' : 'Copy'}
              </button>
            </div>
          )}

          <form onSubmit={handleCreateToken} style={{ marginBottom: 16 }}>
            <div className="form-grid-2" style={{ marginBottom: 10 }}>
              <div className="field" style={{ marginBottom: 0 }}>
                <label className="field-label" htmlFor="tok-name">Token name</label>
                <input
                  id="tok-name"
                  type="text"
                  className="input"
                  placeholder="GitHub Actions Deploy"
                  value={tokenName}
                  onChange={(e) => setTokenName(e.target.value)}
                  required
                />
              </div>
              <div className="field" style={{ marginBottom: 0 }}>
                <label className="field-label" htmlFor="tok-exp">Expiration</label>
                <select
                  id="tok-exp"
                  className="select"
                  value={tokenExpiry}
                  onChange={(e) => setTokenExpiry(e.target.value)}
                >
                  <option value="30">30 days</option>
                  <option value="90">90 days</option>
                  <option value="365">1 year</option>
                  <option value="">Never</option>
                </select>
              </div>
            </div>

            <div style={{ display: 'flex', flexWrap: 'wrap', gap: 8, marginBottom: 12 }}>
              {AVAILABLE_SCOPES.map(({ id, label }) => {
                const active = tokenScopes.includes(id);
                return (
                  <button
                    key={id}
                    type="button"
                    className={`btn btn-sm ${active ? 'btn-primary' : 'btn-secondary'}`}
                    onClick={() => toggleScope(id)}
                    style={{ fontFamily: 'var(--font-mono)', fontSize: 11.5 }}
                  >
                    {label}
                  </button>
                );
              })}
            </div>

            <button type="submit" className="btn btn-primary btn-sm" disabled={creatingToken || !tokenName.trim()}>
              {creatingToken ? <Loader2 size={13} className="spinner" /> : <Plus size={13} />}
              Generate token
            </button>
          </form>

          {tokens.length > 0 && (
            <div className="table-wrap">
              <table className="data-table">
                <thead>
                  <tr>
                    <th>Name</th>
                    <th>Prefix</th>
                    <th>Scopes</th>
                    <th>Last Used</th>
                    <th>Status</th>
                    <th className="align-right">Action</th>
                  </tr>
                </thead>
                <tbody>
                  {tokens.map((tok) => (
                    <tr key={tok.id}>
                      <td style={{ fontWeight: 500 }}>{tok.name}</td>
                      <td className="mono" style={{ fontSize: 12 }}>{tok.token_prefix}…</td>
                      <td className="mono" style={{ fontSize: 11.5, color: 'var(--text-secondary)' }}>
                        {tok.scopes.join(', ')}
                      </td>
                      <td style={{ color: 'var(--text-muted)', whiteSpace: 'nowrap' }}>
                        {tok.last_used_at ? formatRelativeTime(tok.last_used_at) : 'Never'}
                      </td>
                      <td>
                        {tok.revoked_at ? (
                          <span className="badge badge-danger">Revoked</span>
                        ) : (
                          <span className="badge badge-success">Active</span>
                        )}
                      </td>
                      <td className="align-right">
                        {!tok.revoked_at && (
                          <button
                            type="button"
                            className="btn btn-ghost btn-sm"
                            style={{ color: 'var(--danger-text)' }}
                            onClick={() => handleRevokeToken(tok)}
                          >
                            <Trash2 size={13} /> Revoke
                          </button>
                        )}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </div>
      </div>

      {/* Storage Destinations (3-2-1 + Object Lock) */}
      <div className="panel" style={{ marginTop: 18 }}>
        <div className="panel-header">
          <div className="panel-title">
            <HardDrive size={15} aria-hidden="true" />
            Storage Destinations (3-2-1 &amp; Object Lock)
          </div>
        </div>
        <div className="panel-padded">
          <p className="field-hint" style={{ marginBottom: 14 }}>
            Add AWS S3, Cloudflare R2, Backblaze B2, or MinIO buckets to assign per-profile primary storage or off-site 3-2-1 mirrors with optional immutable S3 Object Lock.
          </p>

          <form onSubmit={handleCreateDestination} style={{ marginBottom: 16 }}>
            <div className="form-grid-2">
              <div className="field">
                <label className="field-label" htmlFor="dst-name">Name</label>
                <input
                  id="dst-name"
                  className="input"
                  placeholder="Off-site Cloudflare R2"
                  value={destForm.name}
                  onChange={(e) => setDestForm({ ...destForm, name: e.target.value })}
                  required
                />
              </div>
              <div className="field">
                <label className="field-label" htmlFor="dst-provider">Provider</label>
                <select
                  id="dst-provider"
                  className="select"
                  value={destForm.provider}
                  onChange={(e) => setDestForm({ ...destForm, provider: e.target.value })}
                >
                  <option value="s3">AWS S3</option>
                  <option value="r2">Cloudflare R2</option>
                  <option value="b2">Backblaze B2</option>
                  <option value="minio">MinIO</option>
                  <option value="custom">Custom S3-compatible</option>
                </select>
              </div>
            </div>
            <div className="form-grid-2">
              <div className="field">
                <label className="field-label" htmlFor="dst-endpoint">Endpoint</label>
                <input
                  id="dst-endpoint"
                  className="input mono"
                  placeholder="s3.amazonaws.com"
                  value={destForm.endpoint}
                  onChange={(e) => setDestForm({ ...destForm, endpoint: e.target.value })}
                  required
                />
              </div>
              <div className="field">
                <label className="field-label" htmlFor="dst-bucket">Bucket</label>
                <input
                  id="dst-bucket"
                  className="input mono"
                  placeholder="my-safedump-backups"
                  value={destForm.bucket}
                  onChange={(e) => setDestForm({ ...destForm, bucket: e.target.value })}
                  required
                />
              </div>
            </div>
            <div className="form-grid-2">
              <div className="field">
                <label className="field-label" htmlFor="dst-ak">Access Key</label>
                <input
                  id="dst-ak"
                  className="input mono"
                  value={destForm.access_key}
                  onChange={(e) => setDestForm({ ...destForm, access_key: e.target.value })}
                  required
                />
              </div>
              <div className="field">
                <label className="field-label" htmlFor="dst-sk">Secret Key</label>
                <input
                  id="dst-sk"
                  type="password"
                  className="input"
                  value={destForm.secret_key}
                  onChange={(e) => setDestForm({ ...destForm, secret_key: e.target.value })}
                  autoComplete="new-password"
                  required
                />
              </div>
            </div>
            <div className="form-grid-2">
              <div className="field">
                <label className="field-label" htmlFor="dst-region">Region (optional)</label>
                <input
                  id="dst-region"
                  className="input mono"
                  placeholder="us-east-1"
                  value={destForm.region}
                  onChange={(e) => setDestForm({ ...destForm, region: e.target.value })}
                />
              </div>
              <div style={{ display: 'flex', alignItems: 'center', gap: 16, paddingTop: 18 }}>
                <label style={{ display: 'inline-flex', alignItems: 'center', gap: 6, fontSize: 13 }}>
                  <input
                    type="checkbox"
                    checked={destForm.use_ssl}
                    onChange={(e) => setDestForm({ ...destForm, use_ssl: e.target.checked })}
                  />
                  Use TLS (HTTPS)
                </label>
                <label style={{ display: 'inline-flex', alignItems: 'center', gap: 6, fontSize: 13 }}>
                  <input
                    type="checkbox"
                    checked={destForm.object_lock_enabled}
                    onChange={(e) => setDestForm({ ...destForm, object_lock_enabled: e.target.checked })}
                  />
                  Enable Object Lock
                </label>
              </div>
            </div>
            {destForm.object_lock_enabled && (
              <div className="form-grid-2">
                <div className="field">
                  <label className="field-label" htmlFor="dst-lmode">Lock Mode</label>
                  <select
                    id="dst-lmode"
                    className="select"
                    value={destForm.object_lock_mode}
                    onChange={(e) => setDestForm({ ...destForm, object_lock_mode: e.target.value })}
                  >
                    <option value="GOVERNANCE">GOVERNANCE</option>
                    <option value="COMPLIANCE">COMPLIANCE</option>
                  </select>
                </div>
                <div className="field">
                  <label className="field-label" htmlFor="dst-ldays">Lock Days</label>
                  <input
                    id="dst-ldays"
                    type="number"
                    min={1}
                    max={3650}
                    className="input mono"
                    value={destForm.object_lock_days}
                    onChange={(e) => setDestForm({ ...destForm, object_lock_days: e.target.value })}
                  />
                </div>
              </div>
            )}
            <button type="submit" className="btn btn-primary btn-sm" disabled={savingDest}>
              {savingDest ? <Loader2 size={13} className="spinner" /> : <Plus size={13} />}
              Add destination
            </button>
          </form>

          {destinations.length > 0 && (
            <div className="table-wrap">
              <table className="data-table">
                <thead>
                  <tr>
                    <th>Name</th>
                    <th>Endpoint / Bucket</th>
                    <th>Access Key</th>
                    <th>Object Lock</th>
                    <th className="align-right">Actions</th>
                  </tr>
                </thead>
                <tbody>
                  {destinations.map((d) => (
                    <tr key={d.id}>
                      <td style={{ fontWeight: 500 }}>{d.name}</td>
                      <td className="mono" style={{ fontSize: 12 }}>
                        {d.endpoint}/{d.bucket}
                      </td>
                      <td className="mono" style={{ fontSize: 12, color: 'var(--text-muted)' }}>
                        {d.access_key_preview}
                      </td>
                      <td>
                        {d.object_lock_enabled ? (
                          <span className="badge badge-warning">
                            <Shield size={11} /> {d.object_lock_mode} · {d.object_lock_days}d
                          </span>
                        ) : (
                          <span style={{ color: 'var(--text-muted)' }}>Off</span>
                        )}
                      </td>
                      <td className="align-right" style={{ whiteSpace: 'nowrap' }}>
                        <button
                          type="button"
                          className="btn btn-secondary btn-sm"
                          style={{ marginRight: 6 }}
                          disabled={testingDestId === d.id}
                          onClick={() => handleTestDestination(d)}
                        >
                          {testingDestId === d.id ? <Loader2 size={12} className="spinner" /> : <PlugZap size={12} />}
                          Test
                        </button>
                        <button
                          type="button"
                          className="btn btn-ghost btn-sm"
                          style={{ color: 'var(--danger-text)' }}
                          onClick={() => handleDeleteDestination(d)}
                        >
                          <Trash2 size={13} />
                        </button>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </div>
      </div>

      {/* Encryption Keyring */}
      {keyring && (
        <div className="panel" style={{ marginTop: 18 }}>
          <div className="panel-header">
            <div className="panel-title">
              <Shield size={15} aria-hidden="true" />
              Encryption Keyring
            </div>
          </div>
          <div className="panel-padded" style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: 12 }}>
            <div>
              <div style={{ fontSize: 13.5, fontWeight: 500, marginBottom: 4 }}>
                Active key: <code className="mono">{keyring.active_key_id}</code>{' '}
                <span className={`badge ${keyring.rotation_enabled ? 'badge-success' : 'badge-info'}`} style={{ marginLeft: 6 }}>
                  {keyring.rotation_enabled ? 'SFDENC02 rotation active' : 'Single key mode'}
                </span>
              </div>
              <div className="field-hint">
                Loaded key IDs: <span className="mono">{keyring.key_ids.join(', ')}</span>. Set <span className="mono">ENCRYPTION_KEYS=&quot;k2:new,k1:old&quot;</span> to rotate keys with zero downtime.
              </div>
            </div>
            <button type="button" className="btn btn-secondary btn-sm" disabled={reencrypting} onClick={handleReencrypt}>
              {reencrypting ? <Loader2 size={13} className="spinner" /> : <RefreshCw size={13} />}
              Re-encrypt credentials
            </button>
          </div>
        </div>
      )}
    </div>
  );
}

export default Settings;
