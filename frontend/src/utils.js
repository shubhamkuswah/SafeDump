export function formatBytes(bytes) {
  if (!bytes || bytes <= 0) return '0 B';
  if (bytes < 1024) return `${bytes} B`;
  const k = 1024;
  const sizes = ['B', 'KB', 'MB', 'GB', 'TB'];
  const i = Math.min(Math.floor(Math.log(bytes) / Math.log(k)), sizes.length - 1);
  return `${(bytes / Math.pow(k, i)).toFixed(i >= 2 ? 2 : 1)} ${sizes[i]}`;
}

export function formatRelativeTime(isoString) {
  if (!isoString) return '—';
  const date = new Date(isoString);
  const diffSec = Math.round((date.getTime() - Date.now()) / 1000);
  const abs = Math.abs(diffSec);

  const rtf = new Intl.RelativeTimeFormat('en', { numeric: 'auto' });
  if (abs < 60) return abs < 5 ? 'just now' : rtf.format(diffSec, 'second');
  const diffMin = Math.round(diffSec / 60);
  if (Math.abs(diffMin) < 60) return rtf.format(diffMin, 'minute');
  const diffHr = Math.round(diffMin / 60);
  if (Math.abs(diffHr) < 24) return rtf.format(diffHr, 'hour');
  const diffDay = Math.round(diffHr / 24);
  if (Math.abs(diffDay) < 30) return rtf.format(diffDay, 'day');
  return date.toLocaleDateString();
}

export function formatDateTime(isoString) {
  if (!isoString) return '—';
  return new Date(isoString).toLocaleString();
}

export function formatCountdown(isoString) {
  if (!isoString) return '—';
  const diff = new Date(isoString).getTime() - Date.now();
  if (diff < 0) return 'Due now';
  const totalMinutes = Math.floor(diff / 60000);
  const days = Math.floor(totalMinutes / (60 * 24));
  const hours = Math.floor((totalMinutes % (60 * 24)) / 60);
  const minutes = totalMinutes % 60;
  if (days > 0) return `in ${days}d ${hours}h`;
  if (hours > 0) return `in ${hours}h ${minutes}m`;
  return `in ${Math.max(1, minutes)}m`;
}

export function describeCron(cron) {
  if (!cron) return 'Manual only';
  const map = {
    '0 * * * *': 'Every hour',
    '0 */6 * * *': 'Every 6 hours',
    '0 */12 * * *': 'Every 12 hours',
    '0 2 * * *': 'Daily at 02:00 UTC',
    '0 0 * * *': 'Daily at 00:00 UTC',
    '0 2 * * 0': 'Weekly · Sun 02:00 UTC',
    '0 2 1 * *': 'Monthly · 1st at 02:00 UTC',
  };
  return map[cron.trim()] || `Custom (${cron})`;
}

export function parseDryRunDetails(raw) {
  if (!raw) return null;
  try {
    return JSON.parse(raw);
  } catch {
    return null;
  }
}

export function dbLabel(type) {
  if (type === 'postgresql') return 'PG';
  if (type === 'mysql') return 'MySQL';
  if (type === 'mariadb') return 'MariaDB';
  if (type === 'mongodb') return 'Mongo';
  if (type === 'redis') return 'Redis';
  if (type === 'sqlite') return 'SQLite';
  return (type || '').toUpperCase();
}
