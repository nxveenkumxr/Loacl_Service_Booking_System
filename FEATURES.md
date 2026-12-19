# Platform Features

## Customer Portal
- Registration with Tamil Nadu address hierarchy, email/mobile uniqueness, and T&C acceptance
- Login via email, mobile, or username with Remember Me, Forgot Password, and brute-force lockout
- Dashboard with real booking metrics, favourites, notifications, and recommended services
- Profile management, password change, and multiple saved addresses
- Service catalog (16 categories) & location-aware provider search (hierarchy + browser geolocation + 5/10/20/50 km Haversine filter + sorting + pagination + instant suggestions)
- Booking engine with live slot availability, coupon validation, duplicate & conflict protection, issue photo upload, reschedule, cancel, rebook, HTML/PDF invoice, online/cash payment, complaints, reviews, and live chat

## Service Provider Portal
- Registration & secure KYC document upload (stored in `protected_media`)
- Availability toggle, weekly working/break hours, date/holiday slot overrides
- Service catalog pricing & coverage area management
- 12-state booking execution (`PENDING` → `ACCEPTED` → `ON_THE_WAY` → `ARRIVED` → `IN_PROGRESS` → `COMPLETED`) with before/after photos & cash collection
- Daily/weekly/monthly/lifetime earnings, commission deduction, payout history, ratings breakdown, and admin support tickets

## Admin Portal
- Real-time DB metrics dashboard
- Customer & Provider search, filtering, and account activation/deactivation
- KYC review queue with protected document viewer
- Category, Service, Booking, Payment, Refund, Payout, Review Moderation, Complaint, Coupon, and Platform Settings management
- 8 analytical reports with standard-library CSV downloads and immutable `AdminAuditLog`
