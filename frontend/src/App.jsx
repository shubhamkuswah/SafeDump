import React, { createContext, useState, useContext, useEffect } from 'react';
import { BrowserRouter as Router, Routes, Route, Navigate } from 'react-router-dom';
import { ToastContainer, toast } from 'react-toastify';
import 'react-toastify/dist/ReactToastify.css';
import Login from './pages/Login';
import Register from './pages/Register';
import Dashboard from './pages/Dashboard';
import Profiles from './pages/Profiles';
import Backups from './pages/Backups';
import Restores from './pages/Restores';
import AuditLog from './pages/AuditLog';
import Settings from './pages/Settings';
import Navigation from './components/Navigation';

const AuthContext = createContext(null);
const ThemeContext = createContext(null);

export const useAuth = () => useContext(AuthContext);
export const useTheme = () => useContext(ThemeContext);

function ProtectedLayout({ children }) {
  return <Navigation>{children}</Navigation>;
}

function App() {
  const [token, setToken] = useState(localStorage.getItem('token'));
  const [user, setUser] = useState(null);
  const [theme, setTheme] = useState(() => {
    const saved = localStorage.getItem('safedump-theme');
    return saved === 'light' || saved === 'dark' ? saved : 'dark';
  });

  useEffect(() => {
    if (token) {
      localStorage.setItem('token', token);
    } else {
      localStorage.removeItem('token');
    }
  }, [token]);

  useEffect(() => {
    document.documentElement.setAttribute('data-theme', theme);
    localStorage.setItem('safedump-theme', theme);
    const meta = document.querySelector('meta[name="theme-color"]');
    if (meta) meta.setAttribute('content', theme === 'dark' ? '#09090b' : '#f8fafc');
  }, [theme]);

  const toggleTheme = () => setTheme((prev) => (prev === 'dark' ? 'light' : 'dark'));

  const login = (newToken) => {
    setToken(newToken);
  };

  const logout = () => {
    setToken(null);
    setUser(null);
    toast.info('Signed out');
  };

  return (
    <ThemeContext.Provider value={{ theme, toggleTheme }}>
      <AuthContext.Provider value={{ token, user, login, logout }}>
        <Router>
          <Routes>
            <Route path="/login" element={!token ? <Login /> : <Navigate to="/dashboard" />} />
            <Route path="/register" element={!token ? <Register /> : <Navigate to="/dashboard" />} />
            <Route
              path="/dashboard"
              element={
                token ? (
                  <ProtectedLayout>
                    <Dashboard />
                  </ProtectedLayout>
                ) : (
                  <Navigate to="/login" />
                )
              }
            />
            <Route
              path="/profiles"
              element={
                token ? (
                  <ProtectedLayout>
                    <Profiles />
                  </ProtectedLayout>
                ) : (
                  <Navigate to="/login" />
                )
              }
            />
            <Route
              path="/backups"
              element={
                token ? (
                  <ProtectedLayout>
                    <Backups />
                  </ProtectedLayout>
                ) : (
                  <Navigate to="/login" />
                )
              }
            />
            <Route
              path="/restores"
              element={
                token ? (
                  <ProtectedLayout>
                    <Restores />
                  </ProtectedLayout>
                ) : (
                  <Navigate to="/login" />
                )
              }
            />
            <Route
              path="/audit"
              element={
                token ? (
                  <ProtectedLayout>
                    <AuditLog />
                  </ProtectedLayout>
                ) : (
                  <Navigate to="/login" />
                )
              }
            />
            <Route
              path="/settings"
              element={
                token ? (
                  <ProtectedLayout>
                    <Settings />
                  </ProtectedLayout>
                ) : (
                  <Navigate to="/login" />
                )
              }
            />
            <Route path="/" element={<Navigate to={token ? '/dashboard' : '/login'} />} />
          </Routes>
        </Router>
        <ToastContainer
          position="bottom-right"
          autoClose={3200}
          hideProgressBar
          newestOnTop
          closeOnClick
          pauseOnFocusLoss
          draggable
          pauseOnHover
          theme={theme}
        />
      </AuthContext.Provider>
    </ThemeContext.Provider>
  );
}

export default App;
