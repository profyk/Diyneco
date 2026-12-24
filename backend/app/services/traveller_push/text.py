"""The words of every notification. They show on a locked screen, so they name the property and
what happened, never a room number, an amount, a booking reference or what was ordered."""

# ruff: noqa: E501  (each notification reads better on one line)
from __future__ import annotations

WORDS: dict[str, dict[str, tuple[str, str]]] = {
    "en": {
        "order_accepted": ("Order accepted", "{h} has accepted your order."),
        "order_preparing": ("Being prepared", "{h} is preparing your order."),
        "order_on_its_way": ("On its way", "Your order from {h} is on its way to you."),
        "order_delivered": ("Delivered", "Your order from {h} was delivered. Enjoy."),
        "order_declined": ("Order not accepted", "{h} could not accept your order. Open the app to see why."),
        "order_cancelled": ("Order cancelled", "{h} cancelled your order. You were not charged for it."),
        "request_in_progress": ("On it", "{h} is working on your request."),
        "request_done": ("Done", "{h} has finished your request."),
        "stay_checked_in": ("Welcome", "You are checked in at {h}. Order, ask and see your bill in the app."),
        "booking_confirmed": ("Booking confirmed", "Your stay at {h} is confirmed."),
        "booking_cancelled": ("Booking cancelled", "Your stay at {h} is cancelled."),
        "reservation_confirmed": ("Table confirmed", "{h} has confirmed your reservation."),
        "reservation_declined": ("Not available", "{h} could not take your reservation."),
        "reservation_cancelled": ("Reservation cancelled", "Your reservation at {h} is cancelled."),
        "payment_received": ("Payment received", "{h} has received your payment. Thank you."),
        "support_reply": ("Diyneco support", "We have replied to your message."),
    },
    "pt": {
        "order_accepted": ("Pedido aceite", "{h} aceitou o seu pedido."),
        "order_preparing": ("Em preparação", "{h} está a preparar o seu pedido."),
        "order_on_its_way": ("A caminho", "O seu pedido de {h} está a caminho."),
        "order_delivered": ("Entregue", "O seu pedido de {h} foi entregue. Bom proveito."),
        "order_declined": (
            "Pedido não aceite",
            "{h} não pôde aceitar o seu pedido. Abra a app para ver porquê.",
        ),
        "order_cancelled": ("Pedido cancelado", "{h} cancelou o seu pedido. Não lhe foi cobrado."),
        "request_in_progress": ("A tratar", "{h} está a tratar do seu pedido."),
        "request_done": ("Concluído", "{h} concluiu o seu pedido."),
        "stay_checked_in": ("Bem-vindo", "O check-in em {h} está feito. Peça e veja a sua conta na app."),
        "booking_confirmed": ("Reserva confirmada", "A sua estadia em {h} está confirmada."),
        "booking_cancelled": ("Reserva cancelada", "A sua estadia em {h} foi cancelada."),
        "reservation_confirmed": ("Mesa confirmada", "{h} confirmou a sua reserva."),
        "reservation_declined": ("Indisponível", "{h} não pôde aceitar a sua reserva."),
        "reservation_cancelled": ("Reserva cancelada", "A sua reserva em {h} foi cancelada."),
        "payment_received": ("Pagamento recebido", "{h} recebeu o seu pagamento. Obrigado."),
        "support_reply": ("Apoio Diyneco", "Respondemos à sua mensagem."),
    },
    "fr": {
        "order_accepted": ("Commande acceptée", "{h} a accepté votre commande."),
        "order_preparing": ("En préparation", "{h} prépare votre commande."),
        "order_on_its_way": ("En route", "Votre commande de {h} est en route."),
        "order_delivered": ("Livrée", "Votre commande de {h} a été livrée. Bon appétit."),
        "order_declined": (
            "Commande refusée",
            "{h} n'a pas pu accepter votre commande. Voyez pourquoi dans l'app.",
        ),
        "order_cancelled": (
            "Commande annulée",
            "{h} a annulé votre commande. Elle ne vous est pas facturée.",
        ),
        "request_in_progress": ("En cours", "{h} s'occupe de votre demande."),
        "request_done": ("Terminé", "{h} a terminé votre demande."),
        "stay_checked_in": (
            "Bienvenue",
            "Vous êtes enregistré à {h}. Commandez et voyez votre note dans l'app.",
        ),
        "booking_confirmed": ("Réservation confirmée", "Votre séjour à {h} est confirmé."),
        "booking_cancelled": ("Réservation annulée", "Votre séjour à {h} est annulé."),
        "reservation_confirmed": ("Table confirmée", "{h} a confirmé votre réservation."),
        "reservation_declined": ("Indisponible", "{h} n'a pas pu prendre votre réservation."),
        "reservation_cancelled": ("Réservation annulée", "Votre réservation à {h} est annulée."),
        "payment_received": ("Paiement reçu", "{h} a reçu votre paiement. Merci."),
        "support_reply": ("Assistance Diyneco", "Nous avons répondu à votre message."),
    },
}


def words(kind: str, language: str | None, property_name: str = "") -> tuple[str, str]:
    title, body = WORDS.get(language or "en", WORDS["en"])[kind]
    return title, body.replace("{h}", property_name[:120])
