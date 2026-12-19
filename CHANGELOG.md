# Changelog

## v2.0.0 — Complete Real-Time Home Service Booking Platform
- **Phase 1**: Audited existing codebase and backed up original project to `backups/pre_enhancement_backup`.
- **Phase 2–3**: Redesigned database into 29 normalized Django ORM entities compatible with MySQL 8, created initial migrations, `seed_platform`, and non-destructive `migrate_legacy_data`.
- **Phase 4**: Implemented custom `User` (`CUSTOMER`, `PROVIDER`, `ADMIN`), PBKDF2 hashing, email/mobile login, brute-force lockout, role decorators, and `.env` secret management (removed hardcoded `SECRET_KEY` and Gemini API key).
- **Phase 5–7**: Built complete Customer, Service Provider, and Admin portals with real database metrics, KYC document protection, and admin audit logs.
- **Phase 8–10**: Implemented Tamil Nadu location hierarchy, Haversine distance filtering, transaction-safe booking engine (`HSYYYYMMDDXXXX`), 12-state lifecycle, slot conflict checks, coupons, payments, refunds, payouts, and PDF invoices.
- **Phase 11–12**: Added visibility-aware Fetch API polling for notifications, booking tracking, and customer–provider chat, plus complaints, support tickets, and 8 CSV-exportable reports.
- **Phase 13–15**: Added responsive Bootstrap 5 templates, comprehensive Django tests, and full project documentation.
