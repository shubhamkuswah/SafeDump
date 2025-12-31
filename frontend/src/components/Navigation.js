import React from 'react';
import { Link } from 'react-router-dom';
import { useAuth } from '../App';

function Navigation() {
  const { logout } = useAuth();

  return (
    <nav className="nav">
      <div className="nav-content">
        <div style={{ display: 'flex', alignItems: 'center', gap: '10px' }}>
          <h2 style={{ margin: 0 }}>🛡️ RestoreDB</h2>
        </div>
        <ul className="nav-links">
          <li><Link to="/dashboard">Dashboard</Link></li>
          <li><Link to="/profiles">Profiles</Link></li>
          <li><Link to="/backups">Backups</Link></li>
          <li><Link to="/restores">Restores</Link></li>
          <li>
            <button onClick={logout} className="btn btn-secondary" style={{ padding: '6px 16px' }}>
              Logout
            </button>
          </li>
        </ul>
      </div>
    </nav>
  );
}

export default Navigation;
