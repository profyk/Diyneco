"""Renders a booking confirmation to PDF from the booking's frozen price and policy (D112).

It is a confirmation, not a tax invoice: the property issues that at checkout."""

from __future__ import annotations

from typing import Any

from app.billing.invoice_pdf import GREY, NEXT_LINE, TINT, _address_lines, _brand_band, _Doc, _t, amount


def _row(pdf: _Doc, label: str, value: str, bold: bool = False) -> None:
    pdf.set_font("Helvetica", size=9)
    pdf.set_text_color(*GREY)
    pdf.cell(45, 6, _t(label))
    pdf.set_font("Helvetica", "B" if bold else "", 10)
    pdf.set_text_color(0, 0, 0)
    pdf.multi_cell(pdf.width - 45, 6, _t(value), **NEXT_LINE)


def _section(pdf: _Doc, title: str) -> None:
    pdf.ln(4)
    pdf.set_font("Helvetica", "B", 10)
    pdf.set_text_color(0, 0, 0)
    pdf.set_fill_color(*TINT)
    pdf.cell(pdf.width, 7, _t(title), fill=True, **NEXT_LINE)
    pdf.ln(1)


def render(b: dict[str, Any]) -> bytes:
    hotel, c, price = b["hotel"], b["price"]["currency"], b["price"]
    pdf = _Doc(format="A4")
    pdf.set_title(_t(f"Booking {b['reference']}"))
    pdf.set_creator("Diyneco")
    pdf.alias_nb_pages()
    pdf.set_auto_page_break(True, margin=20)
    pdf.add_page()
    _brand_band(pdf, {"supplier": {"name": hotel["name"]}, "title": "Booking confirmation"}, None)

    _row(pdf, "Reference", b["reference"], bold=True)
    _row(pdf, "Guest", b["guest_name"])
    guests = f"{b['adults']} adult{'s' if b['adults'] != 1 else ''}"
    if b["children"]:
        guests += f", {b['children']} child{'ren' if b['children'] != 1 else ''}"
    _row(pdf, "Guests", guests)
    _row(pdf, "Check-in", b["arrival_date"].strftime("%d %B %Y"), bold=True)
    _row(pdf, "Check-out", b["departure_date"].strftime("%d %B %Y"), bold=True)
    _row(pdf, "Room type", b["room_type"]["name"])
    if b["special_requests"]:
        _row(pdf, "Requests", b["special_requests"])

    _section(pdf, "Property")
    _row(pdf, "Supplied by", hotel["name"])
    if address := _address_lines(hotel["address"]):
        _row(pdf, "Address", ", ".join(address))
    if contact := " / ".join(p for p in (hotel["phone"], hotel["email"]) if p):
        _row(pdf, "Contact", contact)

    _section(pdf, "Price")
    for night in price["nights"]:
        _row(pdf, f"Night of {night['date']}", amount(int(night["gross_minor"]), c))
    for charge in price.get("charges", []):
        _row(pdf, str(charge["name"]), amount(int(charge["amount_minor"]), c))
    _row(pdf, "Total", amount(int(price["total_minor"]), c), bold=True)
    if b["payment_mode"] == "pay_at_property":
        _row(pdf, "Payment", "Pay at the property")
    else:
        _row(pdf, "Paid online", amount(int(b["paid"]["amount_minor"]), c))
        if b["refunded"]["amount_minor"]:
            _row(pdf, "Refunded", amount(int(b["refunded"]["amount_minor"]), c))

    _section(pdf, "Cancellation policy")
    pdf.set_font("Helvetica", size=9)
    pdf.multi_cell(pdf.width, 5, _t(b["policy"]["description"]), **NEXT_LINE)
    pdf.ln(3)
    pdf.set_text_color(*GREY)
    pdf.set_font("Helvetica", size=8)
    pdf.multi_cell(
        pdf.width, 4.5, "This is a booking confirmation, not a tax invoice. The property issues your invoice."
    )
    return bytes(pdf.output())
