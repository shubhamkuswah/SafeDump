import React, { useState, useEffect } from 'react';
import { getSystemHealth } from '../api';

function SystemHealth() {
  const [health, setHealth] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');

  const fetchHealth = async () => {
    try {
      const response = await getSystemHealth();
      setHealth(response.data);
      setError('');
    } catch (err) {
      setError('Failed to fetch system health');
      console.error('Health check error:', err);
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    fetchHealth();
    // Refresh every 10 seconds
    const interval = setInterval(fetchHealth, 10000);
    return () => clearInterval(interval);
  }, []);

  const getStatusColor = (status) => {
    switch (status) {
      case 'healthy':
        return '#10b981'; // green
      case 'warning':
        return '#fbbf24'; // yellow
      case 'unhealthy':
        return '#ef4444'; // red
      default:
        return '#6b7280'; // gray
    }
  };

  const getStatusIcon = (status) => {
    switch (status) {
      case 'healthy':
        return '✅';
      case 'warning':
        return '⚠️';
      case 'unhealthy':
        return '❌';
      default:
        return '❓';
    }
  };

  if (loading) {
    return (
      <div className="card">
        <h2>🏥 System Health</h2>
        <div style={{ textAlign: 'center', padding: '2rem' }}>
          <div className="loading">Checking system health...</div>
        </div>
      </div>
    );
  }

  if (error || !health) {
    return (
      <div className="card">
        <h2>🏥 System Health</h2>
        <div className="error" style={{ marginTop: '1rem' }}>{error || 'No health data available'}</div>
      </div>
    );
  }

  return (
    <div className="card">
      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: '1.5rem' }}>
        <h2 style={{ margin: 0 }}>🏥 System Health</h2>
        <div style={{
          padding: '0.5rem 1rem',
          borderRadius: '8px',
          background: health.overall === 'healthy' 
            ? 'linear-gradient(135deg, #10b981 0%, #059669 100%)'
            : health.overall === 'warning'
            ? 'linear-gradient(135deg, #fbbf24 0%, #f59e0b 100%)'
            : 'linear-gradient(135deg, #ef4444 0%, #dc2626 100%)',
          color: 'white',
          fontWeight: 'bold',
          textTransform: 'capitalize'
        }}>
          {getStatusIcon(health.overall)} {health.overall}
        </div>
      </div>

      <div style={{ display: 'grid', gap: '1rem' }}>
        {/* Database Health */}
        <div style={{
          padding: '1rem',
          border: `2px solid ${getStatusColor(health.database.status)}`,
          borderRadius: '8px',
          background: 'rgba(255, 255, 255, 0.5)'
        }}>
          <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'start', marginBottom: '0.5rem' }}>
            <div>
              <div style={{ 
                fontSize: '1.1rem', 
                fontWeight: 'bold',
                display: 'flex',
                alignItems: 'center',
                gap: '0.5rem'
              }}>
                🗄️ Database
                <span style={{ 
                  fontSize: '0.9rem',
                  color: getStatusColor(health.database.status),
                  fontWeight: 'bold'
                }}>
                  {getStatusIcon(health.database.status)}
                </span>
              </div>
              <div style={{ fontSize: '0.9rem', color: 'var(--text-secondary)', marginTop: '0.25rem' }}>
                {health.database.message}
              </div>
            </div>
          </div>
          {health.database.details && Object.keys(health.database.details).length > 0 && (
            <div style={{ 
              display: 'grid', 
              gridTemplateColumns: 'repeat(auto-fit, minmax(150px, 1fr))',
              gap: '0.75rem',
              marginTop: '0.75rem'
            }}>
              {health.database.details.size_mb !== undefined && (
                <div>
                  <div style={{ fontSize: '0.8rem', color: 'var(--text-secondary)' }}>Database Size</div>
                  <div style={{ fontSize: '1rem', fontWeight: 'bold' }}>{health.database.details.size_mb} MB</div>
                </div>
              )}
              {health.database.details.active_connections !== undefined && (
                <div>
                  <div style={{ fontSize: '0.8rem', color: 'var(--text-secondary)' }}>Active Connections</div>
                  <div style={{ fontSize: '1rem', fontWeight: 'bold' }}>{health.database.details.active_connections}</div>
                </div>
              )}
            </div>
          )}
        </div>

        {/* MinIO Health */}
        <div style={{
          padding: '1rem',
          border: `2px solid ${getStatusColor(health.minio.status)}`,
          borderRadius: '8px',
          background: 'rgba(255, 255, 255, 0.5)'
        }}>
          <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'start', marginBottom: '0.5rem' }}>
            <div>
              <div style={{ 
                fontSize: '1.1rem', 
                fontWeight: 'bold',
                display: 'flex',
                alignItems: 'center',
                gap: '0.5rem'
              }}>
                📦 Storage
                <span style={{ 
                  fontSize: '0.9rem',
                  color: getStatusColor(health.minio.status),
                  fontWeight: 'bold'
                }}>
                  {getStatusIcon(health.minio.status)}
                </span>
              </div>
              <div style={{ fontSize: '0.9rem', color: 'var(--text-secondary)', marginTop: '0.25rem' }}>
                {health.minio.message}
              </div>
            </div>
          </div>
          {health.minio.details && Object.keys(health.minio.details).length > 0 && (
            <div style={{ 
              display: 'grid', 
              gridTemplateColumns: 'repeat(auto-fit, minmax(150px, 1fr))',
              gap: '0.75rem',
              marginTop: '0.75rem'
            }}>
              {health.minio.details.bucket && (
                <div>
                  <div style={{ fontSize: '0.8rem', color: 'var(--text-secondary)' }}>Bucket</div>
                  <div style={{ fontSize: '1rem', fontWeight: 'bold' }}>{health.minio.details.bucket}</div>
                </div>
              )}
              {health.minio.details.object_count !== undefined && (
                <div>
                  <div style={{ fontSize: '0.8rem', color: 'var(--text-secondary)' }}>Objects</div>
                  <div style={{ fontSize: '1rem', fontWeight: 'bold' }}>{health.minio.details.object_count}</div>
                </div>
              )}
              {health.minio.details.total_size_mb !== undefined && (
                <div>
                  <div style={{ fontSize: '0.8rem', color: 'var(--text-secondary)' }}>Total Size</div>
                  <div style={{ fontSize: '1rem', fontWeight: 'bold' }}>{health.minio.details.total_size_mb} MB</div>
                </div>
              )}
            </div>
          )}
        </div>

        {/* Disk Health */}
        <div style={{
          padding: '1rem',
          border: `2px solid ${getStatusColor(health.disk.status)}`,
          borderRadius: '8px',
          background: 'rgba(255, 255, 255, 0.5)'
        }}>
          <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'start', marginBottom: '0.5rem' }}>
            <div>
              <div style={{ 
                fontSize: '1.1rem', 
                fontWeight: 'bold',
                display: 'flex',
                alignItems: 'center',
                gap: '0.5rem'
              }}>
                💿 Disk Space
                <span style={{ 
                  fontSize: '0.9rem',
                  color: getStatusColor(health.disk.status),
                  fontWeight: 'bold'
                }}>
                  {getStatusIcon(health.disk.status)}
                </span>
              </div>
              <div style={{ fontSize: '0.9rem', color: 'var(--text-secondary)', marginTop: '0.25rem' }}>
                {health.disk.message}
              </div>
            </div>
          </div>
          {health.disk.details && Object.keys(health.disk.details).length > 0 && (
            <>
              <div style={{ 
                display: 'grid', 
                gridTemplateColumns: 'repeat(auto-fit, minmax(100px, 1fr))',
                gap: '0.75rem',
                marginTop: '0.75rem'
              }}>
                {health.disk.details.total_gb !== undefined && (
                  <div>
                    <div style={{ fontSize: '0.8rem', color: 'var(--text-secondary)' }}>Total</div>
                    <div style={{ fontSize: '1rem', fontWeight: 'bold' }}>{health.disk.details.total_gb} GB</div>
                  </div>
                )}
                {health.disk.details.used_gb !== undefined && (
                  <div>
                    <div style={{ fontSize: '0.8rem', color: 'var(--text-secondary)' }}>Used</div>
                    <div style={{ fontSize: '1rem', fontWeight: 'bold' }}>{health.disk.details.used_gb} GB</div>
                  </div>
                )}
                {health.disk.details.free_gb !== undefined && (
                  <div>
                    <div style={{ fontSize: '0.8rem', color: 'var(--text-secondary)' }}>Free</div>
                    <div style={{ fontSize: '1rem', fontWeight: 'bold' }}>{health.disk.details.free_gb} GB</div>
                  </div>
                )}
                {health.disk.details.used_percent !== undefined && (
                  <div>
                    <div style={{ fontSize: '0.8rem', color: 'var(--text-secondary)' }}>Usage</div>
                    <div style={{ fontSize: '1rem', fontWeight: 'bold' }}>{health.disk.details.used_percent}%</div>
                  </div>
                )}
              </div>
              {/* Progress bar */}
              {health.disk.details.used_percent !== undefined && (
                <div style={{ marginTop: '0.75rem' }}>
                  <div style={{
                    height: '8px',
                    background: '#e5e7eb',
                    borderRadius: '4px',
                    overflow: 'hidden'
                  }}>
                    <div style={{
                      width: `${health.disk.details.used_percent}%`,
                      height: '100%',
                      background: health.disk.details.used_percent >= 90 
                        ? '#ef4444'
                        : health.disk.details.used_percent >= 75
                        ? '#fbbf24'
                        : '#10b981',
                      transition: 'width 0.3s ease'
                    }} />
                  </div>
                </div>
              )}
            </>
          )}
        </div>
      </div>

      <div style={{ 
        marginTop: '1rem', 
        padding: '0.75rem',
        background: 'rgba(102, 126, 234, 0.1)',
        borderRadius: '6px',
        fontSize: '0.85rem',
        color: 'var(--text-secondary)',
        textAlign: 'center'
      }}>
        🔄 Auto-refreshing every 10 seconds
      </div>
    </div>
  );
}

export default SystemHealth;
