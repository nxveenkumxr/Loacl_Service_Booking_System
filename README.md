# 24X7 Local Home Service Platform

A full-stack Django + MySQL 8 Home Service Booking Platform inspired by real-world service marketplaces. Built strictly with HTML5, CSS3, Vanilla JavaScript (Fetch API), Bootstrap 5, Python, Django, and MySQL 8 ORM.

## Core Capabilities
- **Three Role-Based Portals**: Customer, Service Provider, and Admin with server-side authorization (`@customer_required`, `@provider_required`, `@admin_required`).
- **Location-Aware Discovery**: Tamil Nadu district/town/village/area/pincode hierarchy, optional browser geolocation, and Haversine radius filtering (`5/10/20/50 km`) without showing unrelated locations.
- **Booking & Scheduling Engine**: Transaction-safe booking creation (`HSYYYYMMDDXXXX`), slot conflict prevention, weekly schedules, date/holiday overrides, 12-state booking lifecycle, and immutable status history.
- **Payments, Invoices & Payouts**: Cash on completion + configurable gateway adapter (test mode when live credentials are unset), server-side tax/commission calculation, refunds, provider payouts, and PDF invoice download (`reportlab`).
- **Communication & Governance**: Visibility-aware Fetch API polling for notifications, booking tracking, and customer–provider chat; complaints, support tickets, coupons, CSV reports, and admin audit logs.

## Quick Start
See [INSTALLATION.md](INSTALLATION.md) and [.env.example](.env.example).
