# Diyneco ecosystem: architecture assessment and implementation plan

Status: **adopted and being built** (2026-12-12). The owner sent the full brief (sections 1 to
30) and asked for building to continue phase by phase, with ordinary engineering decisions
recorded in `docs/DECISIONS.md` rather than waiting for approval. This document answers
section 3 (audit and plan); progress is tracked in section 6 below and in `docs/PROGRESS.md`.

The legal and governance requirements every slice must meet are in
`01-compliance-register.md` (research draft with sources; decision D101 lists the rules that
bind the build). Worldwide expansion is designed in `02-global-expansion.md` (markets with
launch gates, country charges, FX, payment routes per country, languages, data residency).

---

## 1. What exists today (inspected 2026-12-12, `main` at c597e0a, 131 commits)

Diyneco is already a production-grade **hotel operations platform** (room service and property
operations). It is not a prototype. Its core rules are in `CLAUDE.md`, and decisions D1 to D98
are in `docs/DECISIONS.md`.

| Area | What is built | Where |
|---|---|---|
| Backend | FastAPI, Pydantic v2, SQLAlchemy 2 async, Alembic (38 migrations), worker process, strict layering (router → tenancy → service → repository) | `backend/app` |
| Database | One Postgres (Supabase, staging) with about 90 tables in schema `app`. Every hotel row has `hotel_id` plus RLS. Money is in minor units, financial tables are append-only, ids are UUID v7 | `backend/alembic/versions`, `docs/03-database-specification.md` |
| Auth | **FastAPI owns all authentication**: EdDSA JWT, rotating refresh tokens, TOTP MFA, PIN step-up, device credentials, API keys. Supabase Auth is not used. Hotel and platform accounts are kept strictly apart (D75) | `services/auth.py`, `mfa.py`, `rbac.py` |
| Tenancy | Hotel = tenant. Owners run several properties from one login (D86, D90). Platform admin reads across hotels only through definer functions (D48) | `repositories/*`, `services/properties.py` |
| Onboarding | Signup with a 6-digit emailed code (D84), countries and provinces worldwide (D84, D85), 15 property categories, hotels start `pending_approval` and Admin approves them (D35) | `services/signup.py`, `apps/admin/app/hotels` |
| Property ops | `room_types` (name, base rate, capacity, amenities), `rooms`, `guests`, `stays` (reserved → active → checked out), folios, invoices, credit notes, daily close, a rack view | `apps/merchant/app/{rooms,stays,rack,guests}` |
| Guest services | Guest tablet (device-paired, session reset at checkout), menu, orders, kitchen display with buzzer, room-service dispatch, service requests (D93), guest feedback (D98) | `apps/guest`, `apps/kitchen`, `apps/room-service` |
| Payments | Provider-independent `PaymentProvider` protocol, with a `SandboxProvider` and a `StitchProvider` (Pay by Bank, Svix webhooks). Today it is used **only for hotels paying Diyneco's subscription invoices** (D73, D79) | `billing/providers.py`, `services/sub_payments.py` |
| Admin | Hotels, owners, insights, countries, plans and pricing, company and tax, legal documents, website CMS, platform staff, flags, health | `apps/admin` |
| Public web | `apps/website`: marketing site, pricing and legal pages, fed by the CMS (D88) | `apps/website` |
| Infra | Railway (api, worker, Redis), Supabase (Postgres and Storage), Vercel (one project per app), GitHub Actions (CI, security, container, migrate, deploy) | `.github/workflows`, `infra/` |

**Last commit was 2026-10-16.** Before any build work, the state of the live services needs
checking: Railway credits or plan, the GitHub Actions billing status, the Supabase migration
level (0038) and the open owner actions listed in `docs/PROGRESS.md` (env var rename, CORS,
production KMS and SMTP).

## 2. Gap analysis against the master prompt

| Master prompt section | Already covered | Missing |
|---|---|---|
| 5 Marketplace (public search and booking) | Nothing public-facing beyond the marketing site | Everything: customer accounts, search, property pages, booking UI, reviews |
| 6.1–6.2 Property registration and email OTP | Guided signup, emailed 6-digit code, `pending_approval`, admin approval | Business and representative details, **verification documents** (configurable by country and property type), verification cases and their status timeline |
| 6.3–6.4 Dashboard and multiple properties | Several properties per owner, staff on several properties, reports | Accommodation KPIs (occupancy, ADR, RevPAR, booking revenue) |
| 6.5 Room management | `room_types` (name, base rate, capacity, amenities) and physical rooms | Descriptions, photos, adult and child capacity, beds, weekend and seasonal rates, extra-guest charges, minimum and maximum stay, restrictions |
| 6.6 Availability calendar | Rack view of physical rooms | Room-type inventory calendar, closures, maintenance blocks, rate and restriction calendar |
| 6.7 Reservations | `stays` with reserve, modify, check-in, checkout, cancel | Booking source and channel, no-show, refund requests, room assignment after booking (stays require a room today) |
| 7 Booking engine | Idempotency framework, transactions, RLS, audit, outbox | Inventory holds, atomic per-night inventory, pricing engine with an immutable snapshot, booking policies |
| 8 Payments and finance | Provider adapter (Sandbox, Stitch), webhook verification, append-only ledgers | Guest booking payments, refunds to travellers, commission engine, settlement ledger, payouts |
| 9 Guest services | Almost entirely built (tablet, kitchen, room service, requests, feedback) | Linking a marketplace booking to the stay is automatic once bookings become stays (see 3.2) |

## 3. Architecture decisions proposed

These follow the master prompt's own rules: no competing auth system, no second source of
truth, preserve existing apps, use migrations.

### 3.1 Keep the existing app layout; add only the marketplace

The master prompt's example layout is a recommendation ("adapt the existing directory
structure rather than blindly replacing it"). Mapping:

| Master prompt app | Existing app (kept, extended) |
|---|---|
| `apps/marketplace` | **new**: `apps/marketplace` (Next.js, Vercel, separately deployable) |
| `apps/property-portal` | `apps/merchant` (gains listing, inventory, rates, bookings and payouts screens) |
| `apps/guest-services` | `apps/guest`, `apps/room-service`, `apps/kitchen` (unchanged) |
| `apps/admin-portal` | `apps/admin` (gains verification cases, listing moderation, reviews, finance) |
| `apps/mobile` (Expo) | Not now. D58 made every app a mobile-first web app; the marketplace will be the same (installable PWA). Expo stays a later option |

`backend/` keeps its structure (`app/api/v1`, `services`, `repositories`, ...). Renaming it
to the prompt's layout would be churn with no gain.

### 3.2 One source of truth for reservations: `stays`

A marketplace booking **becomes a `stays` row in the hotel's tenant** (with a `guests` row),
so the merchant app, rack, folio, tablet, room service and checkout all work for it unchanged.
Additions:

- `bookings` (per hotel, RLS): the commercial wrapper. Confirmation number, channel
  (`marketplace` / `direct` / `walk_in`), customer account id, status (`held`,
  `pending_payment`, `confirmed`, `cancelled`, `no_show`, `completed`), policy and
  **immutable pricing snapshot**, payment summary. One booking has one or more stays (one per
  room).
- `stays.room_type_id` added, and `stays.room_id` becomes nullable **only while status is
  `reserved`** (CHECK constraint). That allows "assign the physical room later" without a
  second reservation table. Check-in still requires a room.

### 3.3 Inventory and concurrency

- `room_type_nights (hotel_id, room_type_id, night, total, sold, held, closed, min_stay,
  max_stay, closed_to_arrival, closed_to_departure)`. One row per room type per night,
  maintained by the backend and back-filled from existing stays.
- Booking or hold = one transaction that `SELECT ... FOR UPDATE`s the rows for the nights in
  ascending order (no deadlocks), checks `sold + held + qty <= total - out_of_order`, and
  increments. A CHECK constraint `sold + held <= total` is the last line of defence, so
  overselling is impossible even with a bug.
- Holds expire (default 15 min, configurable). The worker releases them. A payment that
  arrives after expiry tries to re-acquire the inventory. If it can't, the booking goes to
  `reconciliation_required` and is refunded automatically, never oversold.
- Idempotency-Key on hold, book, pay, cancel and refund (existing framework).

### 3.4 Customers are a third account kind, owned by FastAPI auth

Travellers get `kind = customer` accounts in the existing auth system (same JWT, refresh,
rate limits and lockouts), kept apart from hotel and platform accounts the way D75 already
does for the other two kinds. Supabase Auth is **not** introduced: the master prompt forbids
competing auth systems, and CLAUDE.md already decided this. Customer profiles are
platform-level. Each hotel gets only the guest details it needs for its booking, copied into
its own `guests` row (data minimisation, POPIA).

### 3.5 Public search across tenants without weakening RLS

RLS correctly hides every hotel from every other principal. Public search gets its data from
a **published listing projection**: `listing_properties` and `listing_room_types`
(control-plane tables, no personal data). The backend writes them when a verified hotel
publishes or changes its listing. Availability for a search comes from one definer function,
`app.search_availability(...)`, that returns only counts and prices. That's the same pattern
as D48.

Search runs on Postgres (`pg_trgm` for names and places, `earthdistance` or a bounding box for
maps, indexed filters, keyset pagination). It needs no external search engine until volume
demands one.

### 3.6 Money: who collects the traveller's payment is an owner decision (see 5.1)

The engine stays provider-independent. The existing `PaymentProvider` protocol is generalised
so subscription billing and booking payments share it (Sandbox, Stitch, then PayFast, Peach
and Paystack as adapters). Every money movement for bookings goes to new append-only tables:
`booking_payments`, `booking_refunds`, `commission_entries`, `settlement_ledger`,
`payouts`, `payout_items`. Commission is a basis-point rule resolved by precedence: agreement
→ property → category → plan → country → default 1500 (15%), stored on the booking snapshot.

## 4. Phased plan

Each phase ends with tests (tenant isolation, money, concurrency, permissions), Ruff, mypy,
`check_migrations.py` and browser checks, then stops for the owner's go-ahead, as CLAUDE.md
requires.

| Phase | Builds | Exit criteria |
|---|---|---|
| **E1 Listings and verification** | Business and representative details, verification documents (requirements configurable per country and type, private storage), verification cases in Admin (approve, reject, request info, all audited), the property's listing profile (description, photos, amenities, policies, check-in times, GPS), richer room types (adult and child capacity, beds, photos, description) | A hotel can complete its listing. Only an Admin-approved, verified hotel can publish |
| **E2 Inventory, rates and pricing engine** | `room_type_nights`, back-fill from stays, calendar API and merchant calendar (block, close, min and max stay, maintenance), rate plans (base, weekend, seasonal, extra guest), a pricing engine (nights, taxes, fees, discounts, promo codes) with a snapshot, and existing stays kept in sync | Calendar changes are reflected in availability at once. Pricing is unit-tested to the cent |
| **E3 Customer accounts and marketplace (read)** | `kind=customer` auth (register, verify email, sign in, reset, profile, favourites, delete request), `apps/marketplace` with home, search (all filters and sorts, pagination), property pages, SEO metadata, schema.org `LodgingBusiness` | Search shows only verified, published, actually available rooms |
| **E4 Booking engine (no online money yet)** | Holds, atomic booking → `bookings` and `stays`, confirmation numbers, policies shown before booking, **pay-at-property** bookings, emails to customer and property, merchant booking inbox (confirm, assign room, no-show, modify, cancel), customer dashboard (upcoming, past, cancelled, PDF confirmation) | Concurrency test: N parallel bookings for the last room give exactly one success. A launch is possible here without handling traveller money |
| **E5 Online booking payments** | Generalised adapters, booking checkout (Sandbox, then the chosen live provider), server-side confirmation only, late-payment reconciliation, refunds, receipts | A payment is never confirmed from the browser. Duplicate webhooks have no effect. Payments after expiry are refunded, never oversold |
| **E6 Commission, settlement and payouts** | Commission rules, per-booking financial breakdown, settlement ledger (pending, available, paid), verified payout accounts, payout runs, statements, failed payouts, reconciliation reports | The ledger balances to the cent against payments, refunds and payouts |
| **E7 Reviews and customer care** | Verified-stay reviews (one per completed stay, sub-ratings), moderation, reporting, property responses, cancellation and refund requests, support requests | No review is possible without a completed stay. Duplicates are refused |
| **E8 Dashboards and hardening** | Occupancy, ADR, RevPAR, booking revenue and cancellation KPIs, admin marketplace operations, load test of search and booking, security tests (IDOR across tenants and customers, enumeration, rate limits) | Performance and security test reports in `docs/qa` |

Rough size: E1 to E4 is about the same amount of work as everything built so far. E5 and E6
depend on the owner's money decision and on provider accounts.

## 5. Decisions needed from the owner before building

1. **Who collects the traveller's money (legal model).** (a) Diyneco collects as the
   marketplace and pays properties out. That needs a provider with marketplace or split
   payouts (for example Stitch payouts, Peach, or Paystack subaccounts), a legal review of
   acting as a collecting agent in South Africa, and the settlement ledger. (b) Each property
   collects through its own provider account and Diyneco invoices commission monthly through
   the existing subscription invoicing. (c) **Recommended first step:** launch with
   pay-at-property plus commission invoiced monthly (needs no payment licence), then add (a)
   once a provider contract and legal advice are in place.
2. **Live payment provider for bookings.** Stitch is already integrated for subscriptions
   (D73). Is it also the first for bookings?
3. **Marketplace domain** (for example `diyneco.com` for the marketplace and
   `www`/`business.` for the existing marketing site) and whether the marketing site and the
   marketplace become one app.
4. **Confirm the mapping in 3.1** (keep `merchant` and `admin`, add `marketplace`, no Expo
   now) and **3.4** (FastAPI customer accounts, not Supabase Auth).
5. **Verification documents per country.** The prompt makes them configurable. The South
   African starting list is CIPC registration, proof of address, ID of the representative,
   proof of authority, bank confirmation letter, and a grading or municipal licence where
   required. The owner confirms the list, or it is drafted in Admin and an attorney reviews
   it.
6. **The rest of the master prompt** (sections 10 onward).
7. **Infrastructure status**: are Railway, Supabase staging and GitHub Actions for this repo
   running and paid?

## 6. The brief's phases and where they stand

The brief (section 28) lists 13 phases. They map onto the slices above as follows. Verification
(E1) is built before the public marketplace because the marketplace may show only verified,
published properties: without E1 it would have nothing true to show.

| Brief phase | Slice | Status |
|---|---|---|
| 1 Audit and architecture | This document | Done 2026-12-12 |
| 2 Database and shared foundations | Each slice adds its own migration (0039 to 0048) | Done |
| 4 Property registration and verification | E1 | **Backend done 2026-12-12** (migration 0039, `/listing`, `/admin/verification`, 8 tests); merchant and admin screens next |
| 5 Property management portal | E1 screens, E2 calendar, E8 KPIs | E1 screens and **E2 rates & availability done 2026-12-13** (D103); KPIs in E8 |
| 3 Customer marketplace | E3 | Done 2026-12-14 (D106, D108) |
| 6 Booking engine and inventory | E2, E4 | Done: E2 (D103), E4 (D104), date changes and PDF confirmations (D112) |
| 7 Payments, commissions, settlements | E5, E6 | Commission done (D110), booking payments in test mode only (D111); live payments, settlement and payouts wait on decision 5.1 |
| 8 Guest services integration | E4 (bookings become stays) | Mostly built already (D93, D98); per-property activation to add |
| 9 Central administration | E1 desk, then support tickets, finance views | Done (D99, D109, D110); payout views wait on 5.1 |
| 10 Subscriptions, promotions, analytics | Subscriptions built (D72 to D89); promotions and marketplace analytics built (D110) | Done; the four suggested packages are the owner's pricing |
| 11 Mobile readiness | Same API for all clients; PWA marketplace | Planned |
| 12 Security, performance, E2E QA | Every slice adds tests | Load test and penetration test need staging |
| 13 Staging and production readiness | Needs infrastructure status (5.7) | Blocked on owner |

Sections 10 to 27 of the brief add these items to the slices above: admin roles (done in E1),
a support ticketing system (E7), notification preferences, SMS and push (E7; email exists,
SMS and push need provider credentials), plan entitlements and the four suggested packages
(E8, prices stay owner-set in Plans & Pricing), promotions and sponsored placements clearly
labelled and never bypassing verification (E8), destination pages, sitemaps and structured data
(E3), marketplace analytics separating gross booking value, commission, recognised revenue and
cash settled (E6, E8), currency conversion records (E5), documentation and diagrams (each slice,
then a handover pack).

