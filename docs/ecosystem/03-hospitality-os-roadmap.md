# Diyneco Hospitality OS: audit, gap analysis, strategy and roadmap

Status: **adopted 2026-12-22.** The owner sent two briefs and asked for the best possible
end-to-end input towards a world-class global company:

- *Diyneco Master Build Prompt* (12 web apps, 2 mobile apps, Digital Guest Passport, central
  order engine, finance, GRC, SOC, AI, scale).
- *Unified Reservations, Interactive Floor Plans & Space Management* (one reservation engine
  for tables, meeting rooms, venues, spas and experiences).

Both briefs start with an audit of what exists, then build in phases without rewriting working
parts. This document is that audit and plan. It extends `00-assessment-and-plan.md` (the
marketplace slices E1 to E8), `01-compliance-register.md` and `02-global-expansion.md`.
Progress is tracked in the feature matrix (section 6) and in `docs/PROGRESS.md`.

## 1. What exists (inspected 2026-12-22)

One FastAPI backend (modular: `api/v1`, services, repositories, worker), one Postgres with 120
tables in schema `app`, RLS on every tenant table, money in minor units, append-only financial
tables, an outbox for realtime events, idempotency keys, FastAPI-owned authentication (staff,
platform, device and traveller accounts kept apart), 48 migrations (0048 latest), and 7
independently deployable Next.js apps:

| Brief's app | What exists today | Verdict |
|---|---|---|
| 01 Corporate website | `apps/website` with CMS from Admin (D83, D88) | Reuse |
| 02 Stays | `apps/marketplace`: search, property pages, booking, accounts, reviews, three languages (D106 to D112) | Reuse, rename later to Stays |
| 03 Guest Web | Traveller account inside the marketplace; room tablet `apps/guest` | Extend: active stay, orders and requests for signed-in travellers |
| 04 Property PMS | `apps/merchant`: rooms, rack, stays, folios, invoices, daily close, rates, availability, bookings, reports, KPIs | Reuse (it is the PMS) |
| 05 Operations | Service requests (D93) only | Build: housekeeping, maintenance, inspections, shifts, lost and found |
| 06 Room Service Provider | `apps/room-service` (hotel staff delivery), menu management in merchant | Extend to standalone restaurants |
| 07 KDS | `apps/kitchen`: live board, buzzer, stations table, reconnect | Extend: per-station routing, timers, replay audit |
| 08 Bar | Not built | Build on the same order engine (bar tickets, tabs, stock) |
| 09 Experiences | Not built | Build on the shared reservation engine (R5) |
| 10 Provider Portal | Not built | Build |
| 11 Global Super Admin | `apps/admin`: hotels, owners, verification, markets, plans, billing, legal, website, support, reviews, marketplace finance | Reuse; add GRC and SOC screens |
| 12 Local Office Portal | Not built; platform roles exist (D71, D99) | Build with country-scoped roles |
| 13 Guest app (Expo) | Not built (D58 chose installable web apps) | Build after the web flows stabilise |
| 14 Staff app (Expo) | Not built | Build after Operations |

Orders, kitchen, room service, folios, payments, invoices, tips, adjustments, subscriptions,
markets with launch gates, verification, commission and reviews are working and tested (526
backend tests before this roadmap, plus browser tests in CI).

## 2. Gaps that matter most

1. **No general reservation engine.** Room bookings use a night-based engine (D104). Tables,
   meeting rooms, spas and experiences need time-interval resources.
2. **One order engine, not yet split by department.** Orders go to one kitchen board; a
   parent order with separate kitchen and bar tickets does not exist.
3. **No Digital Guest Passport.** Traveller accounts exist; signed QR credentials, sharing
   permissions and active-stay linking do not.
4. **Money collection.** Booking payments run in sandbox only. Live collection, settlement,
   payouts and FX records wait on the owner's decision on who collects travellers' money
   (plan 5.1) and on PSP contracts.
5. **Mobile apps, Operations, Bar, Experiences, Provider and Local Office portals** are absent.
6. **GRC and SOC** exist only as documents, audit logs and security checks, not as Admin modules.
7. **Infrastructure.** Production KMS, email domain, production Supabase project, custom
   domains, load tests and a penetration test are open (PROGRESS.md).

## 3. Strategy: how Diyneco can beat Booking.com and Airbnb

These are recommendations for the owner. Market and legal claims need verification before
they are used publicly.

1. **Win the property, then the traveller.** Booking.com and Airbnb sell rooms they do not run.
   Diyneco runs the property: PMS, kitchen, bar, room service, housekeeping. A hotel that runs
   on Diyneco publishes true availability with no channel manager and no overbooking, because
   the marketplace reads the same inventory the front desk uses. Software makes the supply
   loyal; the marketplace then has inventory competitors cannot match.
2. **Sell the whole trip, not only the bed.** One account for the room, the dinner table, the
   spa, the safari and the meeting room. The shared reservation engine (R1) is the asset that
   makes this possible; neither competitor runs restaurants or venues.
3. **Africa-first money.** Mobile money (M-Pesa, MTN MoMo, Airtel Money, EcoCash), bank
   transfer, pay at property and local currencies, through licensed PSPs per country. This is
   where global platforms are weakest. It depends on the owner's collection model.
4. **Fair commission and free direct bookings.** A transparent rate set in Admin, and zero
   commission on bookings from the property's own booking link. Properties keep their direct
   guests, which competitors discourage (parity clauses are banned in South Africa, D101).
5. **Trust as a product.** Verified properties only (built), prices that include every levy
   (built), reviews only from real stays (built), honest sponsored labels (built).
6. **Connectivity, not isolation.** Offer a channel manager so a hotel can keep selling on
   Booking.com while running on Diyneco. Adoption first; the marketplace earns share over time.
7. **Built for real conditions.** Low bandwidth, intermittent power, shared tablets, WhatsApp
   and SMS notifications, multiple languages, offline-tolerant staff apps.
8. **B2B demand.** Corporate travel, conferences and events (MICE), tour operators and travel
   agents, using the venue engine (R4) and group bookings.

## 4. Architecture decisions

- **Keep one modular backend** with clear domains. No microservices until a measured need.
- **One reservation engine for time-based resources** (R1): `bookable_resources`
  (tables, meeting rooms, desks, treatment rooms, therapists, activity sessions) and
  `reservations` with one row per resource per interval in `reservation_resources`. Postgres
  enforces "no overlap for an exclusive resource" with a trigger that locks the resource row and
  refuses any active overlap (D115: an EXCLUDE constraint cannot ignore lapsed holds). Overlap is then impossible
  even under concurrency or a code bug. Holds are rows with an expiry that the same constraint
  counts until a worker releases them. Accommodation keeps its night-based engine (D104);
  both share policies, payments, customers and notifications.
- **Floor plans are versioned geometry** (`floor_plans`, `floor_plan_versions`, objects keyed
  by stable resource ids), separate from background images in Supabase Storage. A reservation
  keeps the version it was made on.
- **Parent orders with department tickets** (R3): `order_tickets` per department (kitchen,
  bar, station) under one order and one financial record.
- **Passport = the traveller account plus signed credentials** (R6), not a second identity.
- **Apps follow audiences, not the brief's count.** New apps are added only for a distinct
  audience (Operations, Bar, Experiences, Provider, Local Office); others extend existing apps.
  Each stays independently deployable on Vercel.

## 5. Delivery sequence

Each phase ends with migrations, tests (including concurrency and tenant isolation), Ruff,
mypy, type checks, builds, DECISIONS and PROGRESS updates.

| Phase | Builds | Depends on |
|---|---|---|
| R1 Shared reservation foundation | Outlets and venues, resources and types, operating hours, blackouts, holds, reservations, status history, policies, EXCLUDE constraint, API, concurrency tests | — |
| R2 Restaurant tables | Floor-plan designer in merchant, customer table selection with list alternative, deposits via the booking-payment adapter, host view (arrivals, seat, move, combine, walk-ins, waitlist) | R1 |
| R3 Dining and order integration | Reservation linked to orders; parent order with kitchen and bar tickets; KDS station routing; room charge only for verified active stays | R2 |
| R4 Meeting and event spaces | Layout modes of one room, equipment, buffers, quotes and request-to-book, event checklist | R1 |
| R5 Spa and experiences | Multi-resource appointments (room plus therapist), sessions with capacity, operator cancellation, Experiences app and Provider Portal | R1 |
| R6 Guest Passport and Guest Web | Signed short-lived QR credentials, check-in scan, sharing permissions, unified booking history | R2 |
| R7 Operations and Bar | Housekeeping, maintenance, inspections, shifts; Bar POS, tabs, stock, legal-age controls | R3 |
| R8 Local Office, GRC, SOC | Country-scoped office portal; GRC registers; SOC views over security events | — |
| R9 Mobile apps | Expo Guest and Staff apps on the same API | R6, R7 |
| R10 Scale and launch | Load tests (1k, 10k, 100k targets), penetration test, DR drill, domains, store submissions | Staging |

## 6. Feature matrix

Status words follow the briefs: Not started, In progress, Implemented, Tested, Verified,
Blocked by external dependency. "Tested" means automated tests pass locally; "Verified" needs
evidence from a deployed environment.

| Capability | Status |
|---|---|
| Accommodation search, booking, changes, PDF confirmations | Tested |
| Reviews, support, commission, KPIs, promotions | Tested |
| Online booking payments | Tested in sandbox; live: Blocked (owner decision 5.1, PSP contract) |
| Settlement, payouts, FX records | Blocked (owner decision 5.1) |
| Room service, kitchen display, folios, invoices | Tested |
| Shared reservation engine (R1) | Tested |
| Restaurant tables and floor plans (R2) | Not started |
| Kitchen and bar ticket split (R3) | Not started |
| Meeting and event spaces (R4) | Not started |
| Spa and experiences (R5) | Not started |
| Guest Passport and QR credentials (R6) | Not started |
| Operations and Bar apps (R7) | Not started |
| Local Office, GRC, SOC (R8) | Not started |
| Expo Guest and Staff apps (R9) | Not started |
| Load test, penetration test, DR drill (R10) | Blocked (needs staging) |

## 7. Decisions needed from the owner

1. Who collects travellers' money, and with which PSPs per country (unblocks live payments,
   deposits, settlement and payouts).
2. Commission rates, plan prices (the brief suggests $29, $59, $119 and Enterprise) and
   whether direct bookings carry zero commission.
3. Domains: the brief proposes `stays.`, `guest.`, `pms.` and so on under `diyneco.com`.
4. Whether to integrate a channel manager so hotels can also sell on other platforms.
5. Legal entities per country and the advisers who review payments, tax and privacy.
