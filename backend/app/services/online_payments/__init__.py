"""Guests paying a property online, into the property's own provider account (D121).

connections  the property's account at a provider: connect, switch uses on and off, disconnect
collect      opens a checkout for a stay's bill or a restaurant bill
settle       writes a payment the provider confirms on the bill; what the bill no longer needs
             goes straight back
refunds      money going back: asked for by one person, approved by another, sent by the worker
jobs         the worker's loop over everything still waiting for a provider's answer
"""
