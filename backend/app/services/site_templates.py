"""Curated starter designs for the site builder."""

from copy import deepcopy
from typing import Any

from fastapi import HTTPException, status

TEMPLATE_CATALOG: tuple[dict[str, str], ...] = (
    {"id": "community", "name": "Community & events", "description": "Warm, welcoming sections for clubs, causes, and gatherings.", "tone": "Warm and welcoming"},
    {"id": "storefront", "name": "Storefront", "description": "A clear product-first layout for makers, services, and small shops.", "tone": "Bold and practical"},
    {"id": "professional", "name": "Professional profile", "description": "A focused, editorial page for consultants, studios, and portfolios.", "tone": "Calm and credible"},
)


def _section(component_type: str, section_id: str, **props: Any) -> dict[str, Any]:
    return {"type": component_type, "props": {"id": section_id, **props}}


def _page(root: dict[str, str], content: list[dict[str, Any]]) -> dict[str, Any]:
    return {"root": {"props": {"logoUrl": "", **root}}, "content": content}


TEMPLATE_DATA: dict[str, dict[str, Any]] = {
    "community": _page(
        {"backgroundColor": "#fffaf5", "textColor": "#2d211b", "fontFamily": "sans", "pageWidth": "standard"},
        [
            _section("Hero", "community-hero", title="Bring good people together", subtitle="A simple home for your community, events, and shared purpose.", imageUrl="", backgroundColor="#f4dfcf", textColor="#2d211b", alignment="center", spacing="spacious", headingSize="large"),
            _section("ColumnsBlock", "community-details", leftTitle="What we do", leftBody="Share the work, people, or ideas your community cares about.", rightTitle="Join the next moment", rightBody="Give visitors a clear reason to show up, participate, or support you.", backgroundColor="#2d211b", textColor="#fffaf5"),
            _section("TextBlock", "community-about", title="A place to belong", body="Add your story here. Keep it human, specific, and easy to understand.", textColor="#2d211b", alignment="center", spacing="comfortable", textSize="medium"),
            _section("ButtonBlock", "community-action", label="Get involved", url="", backgroundColor="#c7633f", textColor="#ffffff", alignment="center"),
        ],
    ),
    "storefront": _page(
        {"backgroundColor": "#f7f7f5", "textColor": "#151515", "fontFamily": "sans", "pageWidth": "wide"},
        [
            _section("Hero", "storefront-hero", title="Made for everyday life", subtitle="Introduce your best work, products, or services with a page that gets to the point.", imageUrl="", backgroundColor="#151515", textColor="#ffffff", alignment="left", spacing="spacious", headingSize="large"),
            _section("ColumnsBlock", "storefront-offer", leftTitle="The essentials", leftBody="Describe your main offer and what makes it worth choosing.", rightTitle="Simple to start", rightBody="Tell people how to order, book, or make an enquiry.", backgroundColor="#e2e2dc", textColor="#151515"),
            _section("ImageBlock", "storefront-image", imageUrl="", alt="Featured work", caption="Add a product or project image in the editor.", width="large"),
            _section("ButtonBlock", "storefront-action", label="Shop or enquire", url="", backgroundColor="#d97745", textColor="#ffffff", alignment="left"),
        ],
    ),
    "professional": _page(
        {"backgroundColor": "#f8f6f1", "textColor": "#24231f", "fontFamily": "serif", "pageWidth": "narrow"},
        [
            _section("Hero", "professional-hero", title="Thoughtful work, clearly presented", subtitle="A refined starting point for your practice, studio, or independent work.", imageUrl="", backgroundColor="#dfe5df", textColor="#24231f", alignment="left", spacing="spacious", headingSize="medium"),
            _section("TextBlock", "professional-intro", title="A considered approach", body="Use this section for your point of view, your process, or the problem you help people solve.", textColor="#24231f", alignment="left", spacing="comfortable", textSize="large"),
            _section("ColumnsBlock", "professional-services", leftTitle="Services", leftBody="List the work you are best known for.", rightTitle="Selected work", rightBody="Point visitors toward a project, case study, or conversation.", backgroundColor="#24231f", textColor="#f8f6f1"),
            _section("ButtonBlock", "professional-action", label="Start a conversation", url="", backgroundColor="#24231f", textColor="#ffffff", alignment="left"),
        ],
    ),
}


def list_templates() -> list[dict[str, str]]:
    return [dict(template) for template in TEMPLATE_CATALOG]


def get_template_data(template_id: str) -> dict[str, Any]:
    if template_id not in TEMPLATE_DATA:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="Choose one of the available site templates.")
    return deepcopy(TEMPLATE_DATA[template_id])
