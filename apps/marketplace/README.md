# Diyneco marketplace

Travellers find and book verified hotels, guest houses, lodges, safari camps and self-catering
stays (DECISIONS D106, D108). Server-rendered Next.js; every price and availability comes from
the API's pricing engine, so the price shown is the price booked.

- Home: search (destination suggestions, dates, guests, "near me"), categories, popular destinations.
- `/search`: country, city, type, price (one currency), amenities, children, pets, sort, near me.
- `/stay/[slug]`: gallery, room offers with real totals, policy, house rules, supplier (ECTA s43), schema.org data.
- `/book`: review, accept the policy, confirm (pay at the property).
- `/account`: sign in and up with an emailed code, bookings, cancel, delete account.
- `/destinations/[country]/[city]`, `sitemap.xml`, `robots.txt`.
- English, Portuguese and French (cookie `dy_lang`, chosen in the header).

## Run locally

```
cp .env.example .env.local
pnpm dev          # http://localhost:3007, with the API on http://localhost:8000
```

## Deploy (Vercel)

New project, Root Directory `apps/marketplace`, framework Next.js (settings come from
`vercel.json`). Environment: `NEXT_PUBLIC_API_URL`, `NEXT_PUBLIC_SITE_URL`,
`NEXT_PUBLIC_MERCHANT_URL`, `NEXT_PUBLIC_WEBSITE_URL`. Add the site's origin to the API's
`CORS_ALLOWED_ORIGINS` so traveller sign-in can use its HttpOnly refresh cookie.
