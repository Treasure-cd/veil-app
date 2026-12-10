"""Consistent customer-facing WhatsApp copy and interactive payloads."""

from typing import Any


class WhatsAppReply(str):
    """String reply that can also carry a Meta interactive payload without breaking str callers."""

    interactive: dict[str, Any] | None

    def __new__(cls, text: str, interactive: dict[str, Any] | None = None):
        obj = super().__new__(cls, text)
        obj.interactive = interactive
        return obj


HOME_TEXT = "What would you like to do?"
HOME_BUTTONS = [
    ("create_payment", "Create payment"),
    ("browse_sites", "Browse sites"),
    ("daily_summary", "Today’s summary"),
]


def home_message(*, name: str | None = None) -> tuple[str, dict[str, Any]]:
    greeting = f"Hi {name} 👋\n\n" if name else "Hi 👋\n\n"
    text = greeting + HOME_TEXT
    payload = {
        "type": "interactive",
        "interactive": {
            "type": "button",
            "body": {"text": text},
            "action": {
                "buttons": [
                    {"type": "reply", "reply": {"id": key, "title": label}}
                    for key, label in HOME_BUTTONS
                ]
            },
            "footer": {"text": "Veil · Reply `receipts`, `sites`, `recent`, or `notify`"},
        },
    }
    return text, payload


def payment_review(amount: str, memo: str | None) -> tuple[str, dict[str, Any]]:
    text = f"Review payment link\n\nAmount: {amount}\nDescription: {memo or 'Not specified'}\n\nCreate this payment link?"
    payload = {
        "type": "interactive",
        "interactive": {
            "type": "button",
            "body": {"text": text},
            "action": {"buttons": [
                {"type": "reply", "reply": {"id": "confirm_payment", "title": "Create link"}},
                {"type": "reply", "reply": {"id": "change_payment", "title": "Change details"}},
                {"type": "reply", "reply": {"id": "cancel", "title": "Cancel"}},
            ]},
        },
    }
    return text, payload


def payment_created(url: str, amount: str) -> tuple[str, dict[str, Any]]:
    text = f"Your payment link is ready ✅\n\nCheckout link: {url}\nAmount: {amount}\n\nShare this link with your customer:"
    return text, {
        "type": "interactive",
        "interactive": {"type": "button", "body": {"text": text}, "action": {"buttons": [
            {"type": "reply", "reply": {"id": "create_payment", "title": "Create another"}},
            {"type": "reply", "reply": {"id": "recent_payments", "title": "View payments"}},
        ]}},
    }


def button_to_command(button_id: str) -> str | None:
    return {
        "home": "help",
        "create_payment": "link",
        "recent_payments": "recent",
        "daily_summary": "today",
        "rate": "rate",
        "cancel": "cancel",
        "change_payment": "change",
        "confirm_payment": "confirm",
        "browse_sites": "sites",
        "my_receipts": "receipts",
        "my_subscriptions": "subscriptions",
        "notify_settings": "notify",
    }.get(button_id)
