"""SQLAlchemy models for every table in schema app (see base.py for the drift rule)."""

from app.models import (
    care,
    customers,
    domain,
    events,
    gratuity,
    listings,
    online_payments,
    phones,
    rates,
    reservations,
    restaurant,
    site,
    tenancy,
    traveller_push,
)
from app.models.base import Base

__all__ = [
    "Base",
    "care",
    "customers",
    "domain",
    "events",
    "gratuity",
    "listings",
    "online_payments",
    "phones",
    "rates",
    "reservations",
    "restaurant",
    "site",
    "tenancy",
    "traveller_push",
]
