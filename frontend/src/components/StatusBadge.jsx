import React from 'react';
import { CheckCircle2, XCircle, Loader2, Clock } from 'lucide-react';

export function StatusBadge({ status }) {
  const normalized = (status || '').toLowerCase();

  if (normalized === 'completed' || normalized === 'passed' || normalized === 'healthy') {
    return (
      <span className="badge badge-success">
        <CheckCircle2 size={12} aria-hidden="true" />
        {normalized.replace('_', ' ')}
      </span>
    );
  }

  if (normalized === 'failed' || normalized === 'unhealthy') {
    return (
      <span className="badge badge-danger">
        <XCircle size={12} aria-hidden="true" />
        {normalized.replace('_', ' ')}
      </span>
    );
  }

  if (normalized === 'in_progress' || normalized === 'warning') {
    return (
      <span className="badge badge-warning">
        {normalized === 'in_progress' ? (
          <Loader2 size={12} className="spinner" aria-hidden="true" />
        ) : (
          <Clock size={12} aria-hidden="true" />
        )}
        {normalized.replace('_', ' ')}
      </span>
    );
  }

  return (
    <span className="badge badge-neutral">
      <Clock size={12} aria-hidden="true" />
      {(normalized || 'pending').replace('_', ' ')}
    </span>
  );
}

export default StatusBadge;
