# Diyneco as a global company: expansion architecture

Status: **adopted 2026-12-12** (owner: "build Diyneco as a global company"). Extends
`docs/ARCHITECTURE-GLOBAL.md` (D69) from hotel operations to the whole ecosystem. **Built**
marks what is in the code today; the rest is assigned to a plan slice.

## 1. Principles

1. **A country is configuration, never code.** Opening one means data in the admin panel
   (market, checklist, documents, taxes, payment route, legal texts), not a release.
2. **Compliance gates come before revenue.** A country's marketplace goes live only when a
   named person has confirmed every launch check (D102; `01-compliance-register.md`).
3. **Data stays where the law wants it.** Guests' and hotels' personal and financial data live in
   the regional cell of the property's country; the control plane holds no guest data.
4. **Money is exact and never silently converted.** Amounts are integer minor units with their
   ISO 4217 currency; a property is paid in its own currency; any conversion is recorded with
   its rate, source and time.
5. **Every rule that varies by country is data with an owner and a date**: tax rates and
   levies, document lists, cancellation defaults, payment providers, legal documents.

## 2. What is global already

| Capability | Status |
|---|---|
| 242 countries with currency, dial code, time zones, locale, data region; 3,581 first-level regions | **Built** (D84, D85) |
| Hotel signups opened per country | **Built** (D84) |
| Per-hotel currency, tax label, rate and number pattern; ISO minor units 0, 2 or 3 | **Built** (D57, D69) |
| Locale-aware money, date and time formatting in every app | **Built** (D69) |
| Legal documents versioned per country, with acceptance records | **Built** (D70) |
| UUID v7 ids, `data_region` on every hotel, envelope encryption per hotel | **Built** (D69) |
| Verification document lists per country and property type (ZA and ZW drafts) | **Built** (D99) |
| **Markets**: marketplace status per country (closed, listing, live) with launch checklist and editable document lists | **Built** (D102) |

## 3. What this design adds

### 3.1 Markets (D102, built)

`markets` + `market_checks` (control plane). Status:
- **closed**: no marketplace activity (hotels may still use the operations software if signups
  are open);
- **listing**: properties can be verified and prepare listings; travellers cannot book;
- **live**: travellers can find and book. Requires all seven checks (data protection
  registration, lawful data location, legal documents, consumer law, taxes and levies, payment
  route, local legal review), each with a note and the person who confirmed it, and a confirmed
  document list. Withdrawing a check or editing the document list drops a live market to
  listing at once.

Admin panel: Growth > Markets. Verification submissions are refused where the market is
closed, and the public projection holds only properties in listing or live markets (the
marketplace app will show only live ones).

### 3.2 Country rules for pricing (E2, built: D103)

`country_charges` (control plane): per country and optionally region, effective-dated charges
added to accommodation, e.g. Zimbabwe's 2 % tourism levy on the gross charge excluding taxes,
municipal or city taxes elsewhere. Each charge says whether it is a percentage or a fixed amount per
night, per person or per stay, what it is calculated on, whether VAT applies to it, and who it
is collected for. The pricing engine applies them and freezes them in the booking's price
snapshot.

### 3.3 Travellers anywhere, properties paid locally (E3, E5)

- Travellers are global accounts in the control plane (no country of their own); their name,
  email and phone (E.164) are Unicode and format-free.
- A property's price is always in its own currency. The marketplace may **show** an approximate
  amount in the traveller's currency, labelled as such, from `fx_rates` (control plane: base,
  quote, rate as a decimal string, source, fetched_at), never more than 24 hours old.
- The **charge** is made in the property's currency by default. If a provider charges in
  another currency, the payment row records `charged_currency`, `charged_minor`, `fx_rate`,
  `fx_source`, `fx_at`. Settlement to the property is always in its currency (brief section 21).

### 3.4 Payment routes per country (E5)

`market_payment_routes`: for each live market, which provider adapters may take bookings
(for example `pay_at_property` everywhere; Stitch or Peach in South Africa; Paystack in Nigeria,
Ghana and Kenya; a local provider in Zimbabwe), their currencies and test or live mode. The
adapter interface already exists (`billing/providers.py`, D79); bookings reuse it. A market's
`payment_route` check is confirmed only when its route is lawful there (NPS Act in South
Africa, compliance register 5.1).

### 3.5 Languages (E3 onward)

- Marketplace (`apps/marketplace`): internationalised from its first line with message
  catalogues per language (English first; then French and Portuguese for African expansion,
  Afrikaans and isiZulu by demand), locale in the URL (`/en-za/...`, `/fr-...`), `hreflang`
  tags, and translated destination pages.
- Staff apps: text moves into catalogues screen by screen; formatting is already per locale.
- Property content (descriptions, room names) stays in the language the property writes;
  `listing_profiles` gains optional translations per language later.

### 3.6 Data residency and cells

As in `ARCHITECTURE-GLOBAL.md` section 7: one cell today. A market's `data_region` (from its
country) decides the cell its properties and their bookings live in. Traveller accounts live in
the control plane; a booking copies only what the stay needs into the property's cell. The
staging database is in AWS `eu-west-1`; production's location is an owner decision (compliance
register 1.9).

### 3.7 Time

All timestamps UTC; stays use the property's local calendar dates and IANA time zone; the
marketplace shows check-in times in the property's local time and says so.

## 4. How a new country opens (runbook)

1. Admin > Countries: open hotel signups (optional; the operations software can run before the
   marketplace).
2. Admin > Markets: open the country; add its verification documents in local terms; move to
   **listing** to start verifying properties.
3. Add its country charges (levies, city taxes) and payment routes (E2, E5).
4. Publish its legal documents (Admin > Legal documents), translated where required.
5. Work through the launch checklist with local advisers; record how each item was confirmed.
6. Confirm the document list; move to **live**.

## 5. Decisions recorded

- D102: markets with launch gates (this document, section 3.1).
- Later decisions as each part is built: country charges (E2), FX and payment routes (E5),
  internationalisation (E3).
