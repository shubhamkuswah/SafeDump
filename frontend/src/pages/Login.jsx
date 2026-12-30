import React, { useState } from 'react';
import { Link } from 'react-router-dom';
import { toast } from 'react-toastify';
import { login } from '../api';
import { useAuth } from '../App';

function Login() {
  const [username, setUsername] = useState('');
  const [password, setPassword] = useState('');
  const [error, setError] = useState('');
  const [loading, setLoading] = useState(false);
  const { login: authLogin } = useAuth();

  const handleSubmit = async (e) => {
    e.preventDefault();
    setError('');
    setLoading(true);

    try {
      const response = await login(username, password);
      authLogin(response.data.access_token);
      toast.success('🎉 Welcome back!');
    } catch (err) {
      const errorMsg = err.response?.data?.detail || 'Login failed';
      setError(errorMsg);
      toast.error(`❌ ${errorMsg}`);
    } finally {
      setLoading(false);
    }
  };

  return (
    <div style={{
      minHeight: '100vh',
      display: 'flex',
      alignItems: 'center',
      justifyContent: 'center',
      padding: '2rem'
    }}>
      <div style={{ maxWidth: '480px', width: '100%' }}>
        <div className="card" style={{ 
          background: 'rgba(255, 255, 255, 0.95)',
          backdropFilter: 'blur(10px)'
        }}>
          <div style={{ textAlign: 'center', marginBottom: '2rem' }}>
            <div style={{ fontSize: '4rem', marginBottom: '1rem' }}>🛡️</div>
            <h1 style={{ 
              marginBottom: '0.5rem',
              fontSize: '2.5rem'
            }}>SafeDump</h1>
            <p style={{ 
              color: 'var(--text-secondary)', 
              fontSize: '1.1rem',
              fontWeight: 500
            }}>Secure Database Backup Platform</p>
          </div>
          
          {error && <div className="error">{error}</div>}
          
          <form onSubmit={handleSubmit}>
            <div className="form-group">
              <label>👤 Username</label>
              <input
                type="text"
                value={username}
                onChange={(e) => setUsername(e.target.value)}
                required
                placeholder="Enter your username"
              />
            </div>
            
            <div className="form-group">
              <label>🔒 Password</label>
              <input
                type="password"
                value={password}
                onChange={(e) => setPassword(e.target.value)}
                required
                placeholder="Enter your password"
              />
            </div>
            
            <button 
              type="submit" 
              className="btn btn-primary" 
              style={{ width: '100%', fontSize: '1.1rem', padding: '1rem' }} 
              disabled={loading}
            >
              {loading ? '⏳ Logging in...' : '🚀 Login'}
            </button>
          </form>
          
          <p style={{ 
            textAlign: 'center', 
            marginTop: '2rem',
            fontSize: '1rem',
            color: 'var(--text-secondary)'
          }}>
            Don't have an account? <Link 
              to="/register" 
              style={{
                color: 'var(--primary-color)',
                fontWeight: 600,
                textDecoration: 'none'
              }}
            >Register here</Link>
          </p>
        </div>
      </div>
    </div>
  );
}

export default Login;
