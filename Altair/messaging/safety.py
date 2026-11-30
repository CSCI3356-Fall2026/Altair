"""Inline safety notices for marketplace chats.

The common campus scam is a "seller" asking to be paid up front (Venmo, Zelle, gift cards, a deposit)
or sending a link to a payment or sign-in page. We don't block these messages, since plenty of honest
students say "I'll Venmo you when we meet". The recipient just sees a short reminder under the message.
"""
import re

PAYMENT_PATTERN = re.compile(
    r"\b(?:venmo|zelle|cash\s?app|paypal|apple\s?pay|google\s?pay|gift\s?cards?|bitcoin|btc|crypto"
    r"|wire\s+(?:transfer|the\s+money)|western\s+union|moneygram|deposit"
    r"|pay\s+(?:me\s+|you\s+)?(?:first|up\s?front|up\s+front|in\s+advance|ahead))\b",
    re.IGNORECASE,
)
# Full URLs, www. addresses and bare domains on common TLDs (deliberately not .edu)
LINK_PATTERN = re.compile(
    r"https?://|\bwww\.|\b[a-z0-9-]+\.(?:com|net|org|io|co|me|ly|app|link|xyz|info|shop|site)\b",
    re.IGNORECASE,
)

PAYMENT_WARNING = ("Safety tip: pay when you meet and get the item. Never send money, gift cards "
                   "or a deposit before the handoff.")
LINK_WARNING = "Safety tip: be careful with links. Never sign in or pay through a link someone sends you."


def safety_warning(text):
    """The notice to show under a marketplace message, or "" if it looks fine."""
    if PAYMENT_PATTERN.search(text or ""):
        return PAYMENT_WARNING
    if LINK_PATTERN.search(text or ""):
        return LINK_WARNING
    return ""


def warning_for(message, viewer, is_marketplace_chat):
    """Only the recipient of a marketplace chat message sees the notice; regular DMs between friends don't."""
    if not is_marketplace_chat or message.sender_id == viewer.pk or message.is_listing_card:
        return ""
    return safety_warning(message.content)
