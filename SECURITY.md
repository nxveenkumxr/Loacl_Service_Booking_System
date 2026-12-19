# Security Controls

- **Password Hashing**: Django PBKDF2 hashing via `AbstractUser` (`set_password`). No plaintext passwords are stored or copied during legacy migration.
- **Role-Based Access Control**: Server-side `@customer_required`, `@provider_required`, and `@admin_required` decorators check authentication, active status, and exact role.
- **Brute-Force Lockout**: 5 consecutive failed logins trigger a 15-minute account lock (`locked_until`).
- **Protected KYC Documents**: Stored in `PROTECTED_MEDIA_ROOT` (`protected_media/`) outside public `/media/` and `/static/`, served exclusively through `protected_document_download` after verifying owner or Admin role.
- **Upload Validation**: 5 MB cap, strict extension allowlists (`.jpg`, `.jpeg`, `.png`, `.webp`, `.pdf`), and `PIL.Image.verify()` verification.
- **CSRF & Cookies**: `CsrfViewMiddleware`, `SESSION_COOKIE_HTTPONLY = True`, `CSRF_COOKIE_HTTPONLY = True`, `X_FRAME_OPTIONS = "DENY"`, `SECURE_CONTENT_TYPE_NOSNIFF = True`, and HTTPS/HSTS flags when `DJANGO_DEBUG=False`.
- **Server-Side Pricing & Ownership**: Booking totals, taxes, discounts, commissions, and state transitions are computed and validated strictly on the server inside `transaction.atomic()`.
- **Secrets Management**: `DJANGO_SECRET_KEY`, DB credentials, payment gateway keys, and `GEMINI_API_KEY` are loaded from environment variables / `.env`.
