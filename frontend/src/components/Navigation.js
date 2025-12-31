import React from 'react';
import { Link, useLocation } from 'react-router-dom';
import { useAuth } from '../App';

function Navigation() {
  const { logout } = useAuth();
  const location = useLocation();

  return (
    <nav className="nav">
      <div className="nav-content">
        <div style={{ display: 'flex', alignItems: 'center', gap: '12px' }}>
          <div style={{
            fontSize: '2rem',
            background: 'linear-gradient(135deg, #667eea 0%, #764ba2 100%)',
            WebkitBackgroundClip: 'text',
            WebkitTextFillColor: 'transparent',
            backgroundClip: 'text'
          }}>🛡️</div>
          <h2 style={{ 
            margin: 0,
            background: 'linear-gradient(135deg, #667eea 0%, #764ba2 100%)',
            WebkitBackgroundClip: 'text',
            WebkitTextFillColor: 'transparent',
            backgroundClip: 'text',
            fontWeight: 800,
            fontSize: '1.5rem'
          }}>SafeDump</h2>
        </div>
        <ul className="nav-links">
          <li><Link to="/dashboard" className={location.pathname === '/dashboard' ? 'active' : ''}>Dashboard</Link></li>
          <li><Link to="/profiles" className={location.pathname === '/profiles' ? 'active' : ''}>Profiles</Link></li>
          <li><Link to="/backups" className={location.pathname === '/backups' ? 'active' : ''}>Backups</Link></li>
          <li><Link to="/restores" className={location.pathname === '/restores' ? 'active' : ''}>Restores</Link></li>
          <li>
            <button onClick={logout} className="btn btn-danger" style={{ padding: '0.5rem 1.25rem', fontSize: '0.9rem' }}>
              🚪 Logout
            </button>
          </li>
        </ul>
      </div>
    </nav>
  );
}

export default Navigation;
