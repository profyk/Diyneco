"""Running a restaurant or bar inside a property: one file per job (D116).

floor_plans  the drawings, their levels and versions
live_floor   who is at each table now, and who is next
seating      walk-ins
waitlist     parties waiting for a table

Booking itself stays in app.services.reservations: one engine for everything that is reserved.
"""
