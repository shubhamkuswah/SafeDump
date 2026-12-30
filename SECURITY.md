# Security Policy

SafeDump stores database connection credentials and handles production backup archives. We take security vulnerabilities seriously.

## Reporting a Vulnerability

**Please do not report security vulnerabilities via public GitHub issues.**

Instead, report them privately via GitHub Security Advisories:
- https://github.com/shubhamkuswah/SafeDump/security/advisories/new

Please include:
- A clear description of the issue and its potential impact
- Steps to reproduce or a proof of concept
- Affected version/commit and environment details

We will acknowledge receipt within **72 hours** and work with you on a coordinated fix and disclosure.

## Hardening Checklist for Self-Hosters

When deploying SafeDump outside local development:

1. Set `APP_ENV=production` so startup fails fast if required secrets are missing or weak.
2. Generate strong unique values for both `SECRET_KEY` and `ENCRYPTION_KEY`:
   ```bash
   openssl rand -hex 32
   python3 -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"
   ```
3. Run behind HTTPS/TLS (reverse proxy such as Caddy, Nginx, or Traefik) and restrict `CORS_ORIGINS`.
4. Replace default PostgreSQL and MinIO passwords.
5. Set `MYSQL_SSL=true` when backing up MySQL/MariaDB servers over TLS.
6. Restrict network access to the SafeDump web UI and API (VPN or private network recommended).
7. Rotate credentials and re-save backup profiles if you ever rotate `ENCRYPTION_KEY`.
