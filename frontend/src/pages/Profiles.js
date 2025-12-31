import React, { useState, useEffect } from 'react';
import { getProfiles, createProfile, deleteProfile } from '../api';
import api from '../api';

function Profiles() {
  const [profiles, setProfiles] = useState([]);
  const [loading, setLoading] = useState(true);
  const [showForm, setShowForm] = useState(false);
  const [editingProfile, setEditingProfile] = useState(null);
  const [error, setError] = useState('');
  const [success, setSuccess] = useState('');
  
  const [formData, setFormData] = useState({
    name: '',
    database_type: 'postgresql',
    host: '',
    port: 5432,
    database_name: '',
    username: '',
    password: '',
    retention_days: 30,
  });

  useEffect(() => {
    loadProfiles();
  }, []);

  const loadProfiles = async () => {
    try {
      const response = await getProfiles();
      setProfiles(response.data);
    } catch (err) {
      setError('Failed to load profiles');
    } finally {
      setLoading(false);
    }
  };

  const handleSubmit = async (e) => {
    e.preventDefault();
    setError('');
    setSuccess('');

    try {
      if (editingProfile) {
        await api.put(`/api/profiles/${editingProfile.id}`, formData);
        setSuccess('Profile updated successfully');
      } else {
        await createProfile(formData);
        setSuccess('Profile created successfully');
      }
      setShowForm(false);
      setEditingProfile(null);
      loadProfiles();
      setFormData({
        name: '',
        database_type: 'postgresql',
        host: '',
        port: 5432,
        database_name: '',
        username: '',
        password: '',
        retention_days: 30,
      });
    } catch (err) {
      setError(err.response?.data?.detail || `Failed to ${editingProfile ? 'update' : 'create'} profile`);
    }
  };

  const handleEdit = (profile) => {
    setEditingProfile(profile);
    setFormData({
      name: profile.name,
      database_type: profile.database_type,
      host: profile.host,
      port: profile.port,
      database_name: profile.database_name,
      username: profile.username,
      password: '', // Don't populate password for security
      retention_days: profile.retention_days,
    });
    setShowForm(true);
  };

  const handleCancelEdit = () => {
    setShowForm(false);
    setEditingProfile(null);
    setFormData({
      name: '',
      database_type: 'postgresql',
      host: '',
      port: 5432,
      database_name: '',
      username: '',
      password: '',
      retention_days: 30,
    });
  };

  const handleDelete = async (id) => {
    if (!window.confirm('Are you sure you want to delete this profile?')) return;

    try {
      await deleteProfile(id);
      setSuccess('Profile deleted successfully');
      loadProfiles();
    } catch (err) {
      setError('Failed to delete profile');
    }
  };

  if (loading) {
    return <div className="container"><div className="loading">Loading...</div></div>;
  }

  return (
    <div className="container">
      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: '20px' }}>
        <h1>Backup Profiles</h1>
        <button className="btn btn-primary" onClick={() => showForm ? handleCancelEdit() : setShowForm(true)}>
          {showForm ? 'Cancel' : '+ New Profile'}
        </button>
      </div>

      {error && <div className="error">{error}</div>}
      {success && <div className="success">{success}</div>}

      {showForm && (
        <div className="card">
          <h2>{editingProfile ? 'Edit Backup Profile' : 'Create Backup Profile'}</h2>
          <form onSubmit={handleSubmit}>
            <div className="form-group">
              <label>Profile Name</label>
              <input
                type="text"
                value={formData.name}
                onChange={(e) => setFormData({ ...formData, name: e.target.value })}
                required
              />
            </div>

            <div className="form-group">
              <label>Database Type</label>
              <select
                value={formData.database_type}
                onChange={(e) => setFormData({ ...formData, database_type: e.target.value })}
              >
                <option value="postgresql">PostgreSQL</option>
                <option value="mysql">MySQL</option>
                <option value="mariadb">MariaDB</option>
              </select>
            </div>

            <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: '16px' }}>
              <div className="form-group">
                <label>Host</label>
                <input
                  type="text"
                  value={formData.host}
                  onChange={(e) => setFormData({ ...formData, host: e.target.value })}
                  placeholder="172.23.0.1 or database IP"
                  required
                />
                <small style={{ color: '#666', fontSize: '12px' }}>
                  Use <code>172.23.0.1</code> for databases on your host machine (Docker gateway IP)
                </small>
              </div>

              <div className="form-group">
                <label>Port</label>
                <input
                  type="number"
                  value={formData.port}
                  onChange={(e) => setFormData({ ...formData, port: parseInt(e.target.value) })}
                  required
                />
              </div>
            </div>

            <div className="form-group">
              <label>Database Name</label>
              <input
                type="text"
                value={formData.database_name}
                onChange={(e) => setFormData({ ...formData, database_name: e.target.value })}
                required
              />
            </div>

            <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: '16px' }}>
              <div className="form-group">
                <label>Username</label>
                <input
                  type="text"
                  value={formData.username}
                  onChange={(e) => setFormData({ ...formData, username: e.target.value })}
                  required
                />
              </div>

              <div className="form-group">
                <label>Password</label>
                <input
                  type="password"
                  value={formData.password}
                  onChange={(e) => setFormData({ ...formData, password: e.target.value })}
                  required={!editingProfile}
                  placeholder={editingProfile ? "Leave blank to keep current password" : ""}
                />
              </div>
            </div>

            <div className="form-group">
              <label>Retention Days</label>
              <input
                type="number"
                value={formData.retention_days}
                onChange={(e) => setFormData({ ...formData, retention_days: parseInt(e.target.value) })}
                required
              />
            </div>

            <button type="submit" className="btn btn-primary">
              {editingProfile ? 'Update Profile' : 'Create Profile'}
            </button>
          </form>
        </div>
      )}

      <div className="card">
        {profiles.length === 0 ? (
          <div className="empty-state">
            <h3>No profiles yet</h3>
            <p>Create your first backup profile to get started</p>
          </div>
        ) : (
          <table className="table">
            <thead>
              <tr>
                <th>Name</th>
                <th>Type</th>
                <th>Host</th>
                <th>Database</th>
                <th>Retention</th>
                <th>Actions</th>
              </tr>
            </thead>
            <tbody>
              {profiles.map(profile => (
                <tr key={profile.id}>
                  <td>{profile.name}</td>
                  <td>{profile.database_type}</td>
                  <td>{profile.host}:{profile.port}</td>
                  <td>{profile.database_name}</td>
                  <td>{profile.retention_days} days</td>
                  <td>
                    <div style={{ display: 'flex', gap: '8px' }}>
                      <button
                        className="btn btn-primary"
                        onClick={() => handleEdit(profile)}
                        style={{ padding: '6px 12px' }}
                      >
                        Edit
                      </button>
                      <button
                        className="btn btn-danger"
                        onClick={() => handleDelete(profile.id)}
                        style={{ padding: '6px 12px' }}
                      >
                        Delete
                      </button>
                    </div>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </div>
    </div>
  );
}

export default Profiles;
