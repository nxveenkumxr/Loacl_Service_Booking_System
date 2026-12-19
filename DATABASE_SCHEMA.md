# Database Schema (29 Normalized Entities)

All entities are defined via Django ORM in `mysite/home/models.py` for MySQL 8 (`utf8mb4`, `STRICT_TRANS_TABLES`).

## Entity Groups
1. **Users & Profiles**: `User`, `CustomerProfile`, `CustomerAddress`, `ProviderProfile`, `ProviderDocument`
2. **Services & Coverage**: `ServiceCategory`, `Service`, `ProviderService`, `ProviderServiceArea`
3. **Availability & Bookings**: `ProviderAvailability`, `ProviderTimeSlot`, `Booking`, `BookingStatusHistory`, `BookingAttachment`
4. **Financials & Promotions**: `Payment`, `Refund`, `ProviderPayout`, `Invoice`, `Coupon`, `CouponUsage`, `PlatformSettings`
5. **Engagement & Governance**: `Review`, `Favourite`, `Complaint`, `SupportTicket`, `Notification`, `Conversation`, `ChatMessage`, `AdminAuditLog`

## Integrity Controls
- Unique constraints on `(provider, service)`, `(provider, day_of_week)`, `(provider, date, start_time)`, `(customer, provider)` favourites, `(category, name)` services, `Booking.reference_number`, `Payment.transaction_reference`, `Invoice.invoice_number`, and `Coupon.code`.
- `DecimalField` used for all prices, taxes, discounts, commissions, payouts, and ratings.
- Composite indexes on `(role, is_active)`, `(verification_status, is_available, district)`, `(provider, preferred_date, time_slot_start, status)`, `(customer, status)`, and `(user, is_read)`.
