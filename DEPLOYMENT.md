# Deployment Preparation Guide

## Production Checklist
1. Set `DJANGO_DEBUG=False`, a strong `DJANGO_SECRET_KEY`, and exact `DJANGO_ALLOWED_HOSTS` in `.env`.
2. Configure `DB_ENGINE=mysql` with MySQL 8 credentials (`DB_NAME`, `DB_USER`, `DB_PASSWORD`, `DB_HOST`, `DB_PORT`).
3. Collect static files:
   ```bash
   python mysite/manage.py collectstatic --noinput
   ```
4. Run database migrations and checks:
   ```bash
   python mysite/manage.py check --deploy
   python mysite/manage.py migrate
   ```
5. Serve behind a production WSGI server (e.g., Gunicorn/Waitress) and HTTPS reverse proxy (Nginx/IIS/Caddy). Ensure `protected_media/` is never exposed directly by the reverse proxy.
6. Configure scheduled MySQL backups:
   ```bash
   mysqldump -u homeservice_user -p homeservice_db > backup_$(date +%F).sql
   ```
