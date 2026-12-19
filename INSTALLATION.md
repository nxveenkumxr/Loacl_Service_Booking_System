# Installation Guide

## Prerequisites
- Python 3.12+
- MySQL 8.0+
- Installed Python packages (`Django`, `mysqlclient`, `pillow`, `reportlab`)

## Setup Steps
1. Copy `.env.example` to `.env` in `HomeServiceNewDj/` and configure MySQL 8 credentials:
   ```sql
   CREATE DATABASE homeservice_db CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;
   CREATE USER 'homeservice_user'@'127.0.0.1' IDENTIFIED BY 'strong_password';
   GRANT ALL PRIVILEGES ON homeservice_db.* TO 'homeservice_user'@'127.0.0.1';
   FLUSH PRIVILEGES;
   ```
2. Run migrations and seed initial categories/services:
   ```bash
   python mysite/manage.py migrate
   python mysite/manage.py seed_platform
   ```
3. (Optional) Migrate legacy data non-destructively:
   ```bash
   python mysite/manage.py migrate_legacy_data --source auto
   ```
4. Create an Admin superuser:
   ```bash
   python mysite/manage.py createsuperuser
   ```
5. Start the development server:
   ```bash
   python mysite/manage.py runserver 127.0.0.1:8000
   ```
