import React, { useState, useEffect } from 'react';
import { Link, useLocation } from 'react-router-dom';
import {
  ShieldCheck,
  LayoutDashboard,
  Database,
  Archive,
  RotateCcw,
  ScrollText,
  Settings,
  LogOut,
  Sun,
  Moon,
  Menu,
  X,
} from 'lucide-react';
import { useAuth, useTheme } from '../App';
import { getSystemHealth } from '../api';

const NAV_ITEMS = [
  { to: '/dashboard', label: 'Overview', icon: LayoutDashboard },
  { to: '/profiles', label: 'Profiles', icon: Database },
  { to: '/backups', label: 'Backups', icon: Archive },
  { to: '/restores', label: 'Restores', icon: RotateCcw },
  { to: '/audit', label: 'Audit Log', icon: ScrollText },
  { to: '/settings', label: 'Settings', icon: Settings },
];

function Navigation({ children }) {
  const { logout } = useAuth();
  const { theme, toggleTheme } = useTheme();
  const location = useLocation();
  const [mobileOpen, setMobileOpen] = useState(false);
  const [healthState, setHealthState] = useState('neutral');

  useEffect(() => {
    setMobileOpen(false);
  }, [location.pathname]);

  useEffect(() => {
    let active = true;
    const poll = async () => {
      try {
        const res = await getSystemHealth();
        if (active) setHealthState(res.data?.overall || 'healthy');
      } catch {
        if (active) setHealthState('unhealthy');
      }
    };
    poll();
    const id = setInterval(poll, 30000);
    return () => {
      active = false;
      clearInterval(id);
    };
  }, []);

  const healthText =
    healthState === 'healthy'
      ? 'All systems healthy'
      : healthState === 'warning'
      ? 'System warning'
      : healthState === 'unhealthy'
      ? 'Health check issue'
      : 'Checking status…';

  return (
    <div className="app-shell">
      <div
        className={`sidebar-backdrop ${mobileOpen ? 'open' : ''}`}
        onClick={() => setMobileOpen(false)}
      />

      <aside className={`sidebar ${mobileOpen ? 'open' : ''}`} aria-label="Primary navigation">
        <div className="sidebar-brand">
          <span className="brand-mark" aria-hidden="true">
            <ShieldCheck size={17} strokeWidth={2.4} />
          </span>
          <span className="brand-name">SafeDump</span>
          <span className="brand-version">v0.7</span>
          <button
            type="button"
            className="btn btn-ghost btn-icon"
            onClick={() => setMobileOpen(false)}
            aria-label="Close navigation"
            style={{ marginLeft: 'auto', display: mobileOpen ? 'inline-flex' : 'none' }}
          >
            <X size={16} />
          </button>
        </div>

        <nav className="sidebar-nav">
          <div className="nav-section-label">Workspace</div>
          {NAV_ITEMS.map(({ to, label, icon: Icon }) => {
            const isActive = location.pathname === to;
            return (
              <Link
                key={to}
                to={to}
                className={`sidebar-link ${isActive ? 'active' : ''}`}
                aria-current={isActive ? 'page' : undefined}
              >
                <Icon size={16} strokeWidth={1.9} aria-hidden="true" />
                {label}
              </Link>
            );
          })}
        </nav>

        <div className="sidebar-footer">
          <Link to="/dashboard" className="health-pill" style={{ textDecoration: 'none' }}>
            <span className={`status-dot ${healthState}`} aria-hidden="true" />
            <span className="truncate">{healthText}</span>
          </Link>

          <div className="sidebar-actions-row">
            <button
              type="button"
              className="btn btn-secondary btn-sm"
              style={{ flex: 1 }}
              onClick={toggleTheme}
              aria-label={`Switch to ${theme === 'dark' ? 'light' : 'dark'} theme`}
            >
              {theme === 'dark' ? <Sun size={14} aria-hidden="true" /> : <Moon size={14} aria-hidden="true" />}
              {theme === 'dark' ? 'Light' : 'Dark'}
            </button>
            <button
              type="button"
              className="btn btn-secondary btn-sm"
              style={{ flex: 1 }}
              onClick={logout}
            >
              <LogOut size={14} aria-hidden="true" />
              Logout
            </button>
          </div>
        </div>
      </aside>

      <div className="main-area">
        <header className="mobile-topbar">
          <div style={{ display: 'flex', alignItems: 'center', gap: 10 }}>
            <span className="brand-mark" style={{ width: 26, height: 26 }} aria-hidden="true">
              <ShieldCheck size={15} strokeWidth={2.4} />
            </span>
            <span className="brand-name">SafeDump</span>
          </div>
          <button
            type="button"
            className="btn btn-secondary btn-icon"
            onClick={() => setMobileOpen(true)}
            aria-label="Open navigation"
          >
            <Menu size={17} />
          </button>
        </header>

        <main className="page-content">{children}</main>
      </div>
    </div>
  );
}

export default Navigation;
