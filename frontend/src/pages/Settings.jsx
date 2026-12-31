import React, { useState, useEffect } from 'react';
import { toast } from 'react-toastify';
import { Bell, Mail, Webhook, Send, Save, Trash2, Loader2, CheckCircle2, AlertCircle } from 'lucide-react';
import { getAlertSettings, updateAlertSettings, sendTestAlert } from '../api';

function Settings() {
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [testing, setTesting] = useState(false);
  const [testResult, setTestResult] = useState(null);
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
        const res = await getAlertSettings();
        applyResponse(res.data);
      } catch {
        toast.error('Failed to load alert settings');
      } finally {
        setLoading(false);
      }
    })();
  }, []);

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
    </div>
  );
}

export default Settings;
