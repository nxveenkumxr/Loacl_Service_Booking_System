# Legacy Database Migration Guide

## Legacy Source Tables
`regtb`, `employeetb`, `servicetb`, `booktb`, `reviewtb`, `feedtb`, `temptb` (from `1homeservicedj.sql`).

## Backup & Safety
- Pre-enhancement snapshot stored at `backups/pre_enhancement_backup/`.
- Legacy tables are **never dropped** automatically by `migrate_legacy_data`.

## Mapping Summary
- `regtb` → `User (CUSTOMER)` + `CustomerProfile` + `CustomerAddress` (repairs swapped `Email`/`Mobile` legacy fields; sets unusable password + `requires_password_reset=True`).
- `employeetb` → `User (PROVIDER)` + `ProviderProfile` + `ProviderService` + `ProviderServiceArea` + `ProviderAvailability`.
- `servicetb` → `ServiceCategory` + default `Service`.
- `booktb` → `Booking` + `BookingStatusHistory` + `Payment` (for `Paid` rows).
- `reviewtb` → `Review` + provider rating recalculation.
- `feedtb` → `SupportTicket`.

## Execution
```bash
python mysite/manage.py migrate
python mysite/manage.py seed_platform
python mysite/manage.py migrate_legacy_data --source auto
```
Legacy users authenticate once via `/legacy-reset/` (verifying mobile number) to establish a PBKDF2 password hash.
