"""Running a restaurant or bar inside a property: one file per job (D116, D117).

Floor     floor_plans, live_floor, seating, waitlist
Service   checks (bills and bar tabs), tickets (kitchen and bar), takings (payments)
Money     cash_up (tills), tips, sales (figures)
Stock     stock (items, suppliers, deliveries, counts, recipes)
People    team

Booking itself stays in app.services.reservations: one engine for everything that is reserved.
"""
