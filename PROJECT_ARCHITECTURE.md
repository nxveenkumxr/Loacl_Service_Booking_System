# Project Architecture

## Directory Structure
- `HomeServiceNewDj/mysite/mysite/`
  - `settings.py`: Environment-driven configuration for MySQL 8 (`DB_ENGINE=mysql`) or local SQLite fallback, security middleware, session/cookie hardening, logging, and media roots.
  - `urls.py`: Root URLconf plus custom `handler403`, `handler404`, and `handler500`.
- `HomeServiceNewDj/mysite/home/`
  - `models.py`: 29 normalized Django ORM models.
  - `forms.py`: Bootstrap 5 styled Django forms with server-side validation.
  - `backends.py`: `EmailOrMobileBackend` supporting login via email, mobile, or username.
  - `decorators.py`: Server-side RBAC decorators.
  - `storage.py` & `validators.py`: Non-public `protected_media` KYC storage and Pillow/extension/size upload validators.
  - `services/`: Domain service layer (`booking_service.py`, `payment_service.py`, `location_service.py`, `audit_service.py`, `report_service.py`).
  - `views/`: Modular view package (`public.py`, `auth_views.py`, `customer.py`, `provider.py`, `admin_views.py`, `api.py`).
  - `management/commands/`: `seed_platform.py` and `migrate_legacy_data.py`.
  - `templates/home/`: Responsive Bootstrap 5 templates inheriting `base.html`.
  - `static/home/`: CSS (`bootstrap.min.css`, `style.css`, `platform.css`), JS (`main.js`, `platform.js`), and image assets.

## Request & Real-Time Polling Flow
- Standard SSR forms and views handle mutations inside `transaction.atomic()`.
- `home/static/home/js/platform.js` uses `document.visibilityState` to pause Fetch API polling when the browser tab is inactive and polls `/api/notifications/`, `/api/bookings/<ref>/status/`, and `/api/chat/<id>/messages/`.
