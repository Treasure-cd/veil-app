"""Curated starter designs for the site builder."""

from copy import deepcopy
from typing import Any

from fastapi import HTTPException, status

TEMPLATE_CATALOG: tuple[dict[str, str], ...] = (
    {"id": "community", "name": "Community & events", "description": "Warm, welcoming sections for clubs, causes, and gatherings.", "tone": "Warm and welcoming"},
    {"id": "storefront", "name": "Storefront", "description": "A clear product-first layout for makers, services, and small shops.", "tone": "Bold and practical"},
    {"id": "professional", "name": "Professional profile", "description": "A focused, editorial page for consultants, studios, and portfolios.", "tone": "Calm and credible"},
    {"id": "faculty", "name": "School faculty", "description": "A structured academic home for departments, dues, notices, and student services.", "tone": "Clear and academic"},
)


def _section(component_type: str, section_id: str, **props: Any) -> dict[str, Any]:
    return {"type": component_type, "props": {"id": section_id, **props}}


def _page(root: dict[str, str], content: list[dict[str, Any]]) -> dict[str, Any]:
    return {"root": {"props": {"logoUrl": "", **root}}, "content": content}


TEMPLATE_DATA: dict[str, dict[str, Any]] = {
    "community": _page(
        {"backgroundColor": "#fffaf5", "textColor": "#2d211b", "fontFamily": "sans", "pageWidth": "standard"},
        [
            _section("Hero", "community-hero", title="Find the right collection", subtitle="One clear home for dues, tickets, contributions, and everything your community is collecting for.", imageUrl="", backgroundColor="#f4dfcf", textColor="#2d211b", alignment="center", spacing="spacious", headingSize="large"),
            _section("ColumnsBlock", "community-details", leftTitle="Pay with context", leftBody="Each collection explains what your payment supports, who it is for, and what happens next.", rightTitle="Keep every record", rightBody="Complete a collection once and keep the receipt for your records.", backgroundColor="#2d211b", textColor="#fffaf5"),
            _section("TextBlock", "community-about", title="Open collections, made simple", body="Publish a collection whenever your community needs to gather payments. Visitors can choose one below and complete it in a few steps.", textColor="#2d211b", alignment="center", spacing="comfortable", textSize="medium"),
            _section("ButtonBlock", "community-action", label="View collections", url="#collections-heading", backgroundColor="#c7633f", textColor="#ffffff", alignment="center"),
        ],
    ),
    "storefront": _page(
        {"backgroundColor": "#f7f7f5", "textColor": "#151515", "fontFamily": "sans", "pageWidth": "wide"},
        [
            _section("Hero", "storefront-hero", title="Choose what you need", subtitle="A focused collection page for products, services, orders, and customer requests.", imageUrl="", backgroundColor="#151515", textColor="#ffffff", alignment="left", spacing="spacious", headingSize="large"),
            _section("ColumnsBlock", "storefront-offer", leftTitle="Clear amounts", leftBody="Every collection shows its amount and what it covers before checkout.", rightTitle="Ready when you are", rightBody="Choose a collection, provide the requested details, and pay securely.", backgroundColor="#e2e2dc", textColor="#151515"),
            _section("TextBlock", "storefront-about", title="Your requests, in one place", body="Use the collections below to place an order, book a service, or support a product you care about.", textColor="#151515", alignment="left", spacing="comfortable", textSize="medium"),
            _section("ButtonBlock", "storefront-action", label="Browse collections", url="#collections-heading", backgroundColor="#d97745", textColor="#ffffff", alignment="left"),
        ],
    ),
    "professional": _page(
        {"backgroundColor": "#f8f6f1", "textColor": "#24231f", "fontFamily": "serif", "pageWidth": "narrow"},
        [
            _section("Hero", "professional-hero", title="Work with us", subtitle="A calm, credible place to choose a service, reserve a place, or make a professional payment.", imageUrl="", backgroundColor="#dfe5df", textColor="#24231f", alignment="left", spacing="spacious", headingSize="medium"),
            _section("TextBlock", "professional-intro", title="Choose a service or payment", body="Each collection below is a clear next step. Read the details, complete the short form, and keep your receipt.", textColor="#24231f", alignment="left", spacing="comfortable", textSize="large"),
            _section("ColumnsBlock", "professional-services", leftTitle="What you need", leftBody="Publish one collection per service, booking, membership, or invoice.", rightTitle="What you receive", rightBody="Give every payer a clear confirmation and a record of their payment.", backgroundColor="#24231f", textColor="#f8f6f1"),
            _section("ButtonBlock", "professional-action", label="See available collections", url="#collections-heading", backgroundColor="#24231f", textColor="#ffffff", alignment="left"),
        ],
    ),
    "faculty": _page(
        {"backgroundColor": "#f5f7fb", "textColor": "#17233c", "fontFamily": "sans", "pageWidth": "wide"},
        [
            _section("Hero", "faculty-hero", title="Faculty collections", subtitle="One clear place for tuition support, dues, events, applications, and student services.", imageUrl="", backgroundColor="#17233c", textColor="#ffffff", alignment="left", spacing="spacious", headingSize="large"),
            _section("ColumnsBlock", "faculty-services", leftTitle="For students", leftBody="Find the payment or registration collection you need and see the amount before you begin.", rightTitle="For departments", rightBody="Give every faculty collection a clear purpose, deadline, and receipt trail.", backgroundColor="#dce7f5", textColor="#17233c"),
            _section("TextBlock", "faculty-about", title="Start with the collection", body="Choose an open collection below. Your form responses are saved with the payment so the faculty can match every submission.", textColor="#17233c", alignment="left", spacing="comfortable", textSize="medium"),
            _section("ButtonBlock", "faculty-action", label="View faculty collections", url="#collections-heading", backgroundColor="#b88928", textColor="#ffffff", alignment="left"),
        ],
    ),
}


def list_templates() -> list[dict[str, str]]:
    return [dict(template) for template in TEMPLATE_CATALOG]


def get_template_data(template_id: str) -> dict[str, Any]:
    if template_id not in TEMPLATE_DATA:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="Choose one of the available site templates.")
    return deepcopy(TEMPLATE_DATA[template_id])
