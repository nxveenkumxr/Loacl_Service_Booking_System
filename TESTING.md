# Testing Guide

## Test Suite
Located in `HomeServiceNewDj/mysite/home/tests.py` using Django's built-in `TestCase` and `Client`.

### Covered Areas
- Public catalog & all 16 seeded categories
- Customer registration, mobile/email login, role isolation (403 enforcement), and 5-attempt login lockout
- Location hierarchy filtering & Haversine radius filtering (`Chennai` vs `Madurai` isolation)
- Protected KYC document download access control (403 for customers, 200 for owning provider & admin) and Admin audit logging
- Booking creation (`HS...`), coupon calculation, server-side tax/final amount, overlapping slot rejection, pre-completion review block, online payment, 12-state progression, rating recalculation, and PDF invoice generation
- Cancellation refund workflow, complaints, chat notifications, admin refund processing, and CSV report export
- Upload validator rejection of non-image executable files

## Running Tests
```bash
python HomeServiceNewDj/mysite/manage.py check
python HomeServiceNewDj/mysite/manage.py test home -v 2
```
