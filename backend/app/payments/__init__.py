"""Payment provider plug-ins for guests paying a property (D121).

Each provider is one module with a `PLUGIN` (app.payments.base.Plugin) listed in
app.payments.registry. A plug-in says where it works, what it needs to connect and which
payment methods it offers; the screens are drawn from that, so adding a provider needs no new
screen, table or endpoint.
"""
