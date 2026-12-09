"""Production-safe provisioning and local showcase seeder for the UNIUYO Dept. of Computer Science site."""

import argparse
import asyncio
import sys
from datetime import datetime, timezone
from pathlib import Path
from uuid import UUID

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from sqlalchemy import func
from sqlalchemy.ext.asyncio import AsyncSession
from sqlmodel import select

import app.models  # noqa: F401
from app.models.site import Site
from app.models.site_collection import SiteCollection, SiteMembership
from app.models.user import User
from app.services.sites import normalize_site_slug, validate_page_data
from core.session import AsyncSessionLocal

UNIUYO_CSC_SLUG = "uniuyo-csc"
UNIUYO_CSC_NAME = "Department of Computer Science, University of Uyo"
UNIUYO_CREST_URL = "/brands/uniuyo-csc-crest.svg"


def build_uniuyo_csc_page_data(logo_url: str = UNIUYO_CREST_URL) -> dict:
    data = {
        "root": {
            "props": {
                "logoUrl": logo_url.strip() if logo_url else "",
                "brandName": "Department of Computer Science",
                "brandTagline": "University of Uyo · Faculty of Computing",
                "backgroundColor": "#F7FAF8",
                "surfaceColor": "#FFFFFF",
                "textColor": "#0C1F16",
                "primaryColor": "#0B4F32",
                "accentColor": "#D4A017",
                "fontFamily": "editorial",
                "pageWidth": "wide",
                "buttonRadius": "rounded",
                "headerStyle": "glass",
                "announcementText": "2025/2026 Academic Session — Departmental Dues, Socials Night & Tech Week Passes Now Open",
                "announcementHref": "#collections-heading",
                "navCtaLabel": "Pay Dues",
                "navCtaUrl": "#collections-heading",
            }
        },
        "content": [
            {
                "type": "Hero",
                "props": {
                    "id": "uniuyo-hero",
                    "eyebrow": "University of Uyo · Faculty of Computing",
                    "title": "Department of Computer Science, University of Uyo",
                    "subtitle": "The official digital hub for departmental dues, student socials, Tech Week passes, and instant verified PDF receipts — upholding Unity, Learning, and Service.",
                    "badgeText": "Official UNIUYO CSC Portal · Instant numbered PDF receipts",
                    "primaryCtaLabel": "Pay Dues & Tickets",
                    "primaryCtaUrl": "#collections-heading",
                    "secondaryCtaLabel": "Socials & Events Calendar",
                    "secondaryCtaUrl": "#schedule",
                    "imageUrl": "",
                    "backgroundColor": "#0B4F32",
                    "textColor": "#F8FAF8",
                    "accentColor": "#D4A017",
                    "alignment": "left",
                    "layout": "split",
                    "surfaceStyle": "grid",
                    "spacing": "spacious",
                    "headingSize": "large",
                },
            },
            {
                "type": "StatsStrip",
                "props": {
                    "id": "uniuyo-stats",
                    "stat1Value": "1,400+",
                    "stat1Label": "Computing Students",
                    "stat2Value": "100L–400L",
                    "stat2Label": "Undergraduate Levels",
                    "stat3Value": "Instant",
                    "stat3Label": "Verified PDF Receipts",
                    "stat4Value": "Web & WA",
                    "stat4Label": "Bank Transfer Checkout",
                    "backgroundColor": "#FFFFFF",
                    "textColor": "#0C1F16",
                    "accentColor": "#0B4F32",
                },
            },
            {
                "type": "FeatureGrid",
                "props": {
                    "id": "uniuyo-pillars",
                    "eyebrow": "Departmental Life & Governance",
                    "title": "Built for Tuskers in Computing",
                    "subtitle": "From semester dues clearance to flagship campus socials and hackathons — every collection is transparent, fast, and backed by verifiable records.",
                    "card1Tag": "01 · DUES & CLEARANCE",
                    "card1Title": "Zero-queue departmental dues",
                    "card1Body": "Settle your annual session dues via Naira bank transfer or WhatsApp and receive an official numbered PDF receipt mapped directly to your matric number.",
                    "card2Tag": "02 · DIRECTOR OF SOCIALS",
                    "card2Title": "Unforgettable socials & dinner night",
                    "card2Body": "Curated by the Office of the Director of Socials — freshers' mixers, jersey day, cultural showcases, and the flagship Annual Dinner & Awards Night.",
                    "card3Tag": "03 · TECH & INNOVATION",
                    "card3Title": "Tech Week, hackathons & labs",
                    "card3Body": "Join hands-on engineering sprints, open-source showcases, and career clinics connecting UNIUYO Computer Science students with alumni builders.",
                    "backgroundColor": "#F7FAF8",
                    "textColor": "#0C1F16",
                    "accentColor": "#0B4F32",
                },
            },
            {
                "type": "ScheduleBlock",
                "props": {
                    "id": "uniuyo-schedule",
                    "eyebrow": "2025/2026 Session Calendar",
                    "title": "Upcoming Socials, Tech Week & Deadlines",
                    "subtitle": "Key dates coordinated by the Department of Computer Science and the Office of the Director of Socials.",
                    "event1Date": "OCT 24",
                    "event1Title": "Freshers' Welcome & Computing Orientation Mixer",
                    "event1Meta": "Main Campus Auditorium · 11:00 AM",
                    "event1Body": "Official welcome for 100L & Direct Entry students — meet lecturers, senior mentors, and the executive council.",
                    "event2Date": "NOV 14",
                    "event2Title": "2025/2026 Departmental Dues Clearance Window",
                    "event2Meta": "Online Portal & WhatsApp · All Levels",
                    "event2Body": "Complete annual departmental dues and download your verified clearance PDF before course registration closes.",
                    "event3Date": "NOV 28",
                    "event3Title": "UNIUYO CSC Tech Week & 48-Hour Code Jam",
                    "event3Meta": "Faculty of Computing Complex · 9:00 AM",
                    "event3Body": "Keynotes, product showcases, hands-on workshops, and inter-level software hackathon.",
                    "event4Date": "DEC 12",
                    "event4Title": "Annual CSC Dinner, Cultural & Awards Night",
                    "event4Meta": "Civic Banquet Hall, Uyo · 6:00 PM",
                    "event4Body": "Black-tie flagship evening hosted by the Office of the Director of Socials — honoring excellence and graduating seniors.",
                    "backgroundColor": "#FFFFFF",
                    "textColor": "#0C1F16",
                    "accentColor": "#D4A017",
                },
            },
            {
                "type": "TeamBlock",
                "props": {
                    "id": "uniuyo-leadership",
                    "eyebrow": "Departmental Leadership",
                    "title": "Executive Council & Administration",
                    "subtitle": "Serving students across the Department of Computer Science, University of Uyo.",
                    "member1Name": "Head of Department",
                    "member1Role": "Faculty of Computing",
                    "member1Bio": "Academic leadership, curriculum excellence, and departmental research oversight.",
                    "member1ImageUrl": "",
                    "member2Name": "Chapter President",
                    "member2Role": "NACOS UNIUYO",
                    "member2Bio": "Student advocacy, institutional partnerships, and chapter-wide representation.",
                    "member2ImageUrl": "",
                    "member3Name": "Director of Socials",
                    "member3Role": "Events, Culture & Welfare",
                    "member3Bio": "Leading departmental socials, Annual Dinner & Awards Night, mixers, and vibrant student culture.",
                    "member3ImageUrl": "",
                    "member4Name": "Financial Secretary",
                    "member4Role": "Treasury & Receipts",
                    "member4Bio": "Transparent dues reconciliation, official PDF receipts, and historical teller verification.",
                    "member4ImageUrl": "",
                    "backgroundColor": "#F7FAF8",
                    "textColor": "#0C1F16",
                    "accentColor": "#0B4F32",
                },
            },
            {
                "type": "FaqBlock",
                "props": {
                    "id": "uniuyo-faq",
                    "eyebrow": "Student Help Desk",
                    "title": "Frequently asked questions",
                    "subtitle": "Clear answers on dues, event tickets, receipts, and legacy tellers.",
                    "faq1Question": "How quickly do I get my official receipt after paying dues?",
                    "faq1Answer": "Immediately after your Naira bank transfer confirms via FossaPay, Veil generates a unique numbered PDF receipt with your name and matric number.",
                    "faq2Question": "Can I pay my dues or buy a Dinner ticket on WhatsApp?",
                    "faq2Answer": "Yes. Open any collection below, copy the WhatsApp pay command, and message Veil on WhatsApp to fill your details and receive a virtual bank account right in chat.",
                    "faq3Question": "What if I already paid my dues with a paper bank teller earlier?",
                    "faq3Answer": "Open the 2025/2026 Departmental Dues collection and select the 'Paid earlier? Submit historical teller' tab to upload your slip (PNG/JPEG/PDF, max 2 MB) for executive review.",
                    "faq4Question": "Where can I re-download my receipt for clearance later?",
                    "faq4Answer": "Click 'Receipts' in the header or footer anytime to open My Collections and download your verified PDF receipts.",
                    "backgroundColor": "#FFFFFF",
                    "textColor": "#0C1F16",
                    "accentColor": "#0B4F32",
                },
            },
            {
                "type": "ContactBanner",
                "props": {
                    "id": "uniuyo-contact",
                    "eyebrow": "Departmental Secretariat · Uyo",
                    "title": "Questions about clearance, tickets, or socials?",
                    "subtitle": "Visit the Department of Computer Science secretariat on campus or proceed directly to open collections.",
                    "email": "csc.socials@uniuyo.edu.ng",
                    "location": "Faculty of Computing, University of Uyo, Akwa Ibom State",
                    "hours": "Mon – Fri · 9:00 AM – 4:00 PM WAT",
                    "primaryCtaLabel": "View Open Collections",
                    "primaryCtaUrl": "#collections-heading",
                    "secondaryCtaLabel": "View Session Calendar",
                    "secondaryCtaUrl": "#schedule",
                    "backgroundColor": "#07291A",
                    "textColor": "#F8FAF8",
                    "accentColor": "#D4A017",
                },
            },
        ],
    }
    return validate_page_data(data)


UNIUYO_STARTER_COLLECTIONS = (
    {
        "slug": "dues-2025-2026",
        "name": "2025/2026 Departmental Dues",
        "description": "Mandatory annual departmental dues for 100L–400L Computer Science students. Includes instant verified PDF receipt for clearance and historical teller backfill.",
        "amount_ngn": 5000,
        "fee_bearer": "customer",
        "historical_teller_enabled": True,
        "form_fields": [
            {"id": "full_name", "label": "Full name", "type": "text", "required": True, "options": []},
            {"id": "email", "label": "Email address", "type": "email", "required": True, "options": []},
            {"id": "matric_number", "label": "Matriculation number", "type": "text", "required": True, "options": []},
            {"id": "level", "label": "Academic level", "type": "select", "required": True, "options": ["100L", "200L", "300L", "400L"]},
        ],
    },
    {
        "slug": "dinner-awards-night",
        "name": "CSC Dinner & Awards Night Pass",
        "description": "Reserve your seat for the flagship Annual Departmental Dinner, Cultural Showcase & Awards Night hosted by the Office of the Director of Socials.",
        "amount_ngn": 8500,
        "fee_bearer": "customer",
        "historical_teller_enabled": False,
        "form_fields": [
            {"id": "full_name", "label": "Full name", "type": "text", "required": True, "options": []},
            {"id": "email", "label": "Email address", "type": "email", "required": True, "options": []},
            {"id": "ticket_tier", "label": "Ticket tier", "type": "select", "required": True, "options": ["Regular Seat", "VIP Front Row", "Couple Pass"]},
            {"id": "dietary_note", "label": "Table / dietary preference", "type": "text", "required": False, "options": []},
        ],
    },
    {
        "slug": "tech-week-pass",
        "name": "Tech Week & Hackathon Merch Pass",
        "description": "Direct checkout for the 3-day UNIUYO CSC Tech Week wristband, hackathon entry, and official departmental lapel badge. Checkout fee covered by the department.",
        "amount_ngn": 4000,
        "fee_bearer": "merchant",
        "historical_teller_enabled": False,
        "form_fields": [],
    },
)


async def resolve_owner_user(
    db: AsyncSession,
    *,
    owner_id: str | None = None,
    owner_email: str | None = None,
    owner_wallet: str | None = None,
    create_if_missing: bool = False,
) -> User:
    if owner_id:
        user = await db.get(User, UUID(owner_id))
        if user is None:
            raise ValueError(f"No Veil user found with id={owner_id}.")
        return user
    if owner_email:
        normalized = owner_email.strip().lower()
        user = (
            await db.execute(select(User).where(func.lower(User.email) == normalized))
        ).scalars().first()
        if user is not None:
            return user
        if not owner_wallet:
            raise ValueError(
                f"No Veil user found with email={normalized}. Have the owner sign into Veil once first, or pass --owner-wallet with --create-owner-if-missing."
            )
    if owner_wallet:
        wallet = owner_wallet.strip()
        user = (
            await db.execute(select(User).where(User.address == wallet))
        ).scalars().first()
        if user is not None:
            return user
        if create_if_missing:
            user = User(address=wallet, email=owner_email.strip().lower() if owner_email else None)
            db.add(user)
            await db.flush()
            return user
        raise ValueError(
            f"No Veil user found with wallet={wallet}. Have the owner sign into Veil once, or re-run with --create-owner-if-missing."
        )
    raise ValueError("Specify the target owner via --owner-email, --owner-wallet, or --owner-id.")


async def provision_uniuyo_csc_site(
    db: AsyncSession,
    *,
    owner: User,
    slug: str = UNIUYO_CSC_SLUG,
    name: str = UNIUYO_CSC_NAME,
    logo_url: str = UNIUYO_CREST_URL,
    publish_site: bool = False,
    with_draft_collections: bool = True,
    demo_wallet: bool = False,
    overwrite_content: bool = False,
    admin_identifiers: list[str] | None = None,
) -> tuple[Site, list[SiteCollection], list[str]]:
    """Create or safely update the UNIUYO CSC site assigned to an existing owner.

    In production (demo_wallet=False):
    - Never creates fake FossaPay wallet/split IDs.
    - Creates starter collections as drafts so the owner sets up their real FossaPay wallet and publishes when ready.
    - Does not overwrite existing draft/published content unless overwrite_content=True.
    """
    now = datetime.now(timezone.utc).replace(tzinfo=None)
    normalized_slug = normalize_site_slug(slug)
    page_data = build_uniuyo_csc_page_data(logo_url=logo_url)

    site = (await db.execute(select(Site).where(Site.slug == normalized_slug))).scalars().first()
    if site is None:
        site = Site(
            owner_id=owner.id,
            name=name.strip(),
            slug=normalized_slug,
            logo_url=logo_url.strip() or None,
            status="published" if publish_site else "draft",
            slug_locked=publish_site,
            draft_data=page_data,
            published_data=page_data if publish_site else None,
            published_at=now if publish_site else None,
        )
        db.add(site)
        await db.flush()
    else:
        if site.owner_id != owner.id:
            raise ValueError(
                f"Site '/{normalized_slug}' already exists and belongs to another owner ({site.owner_id}). Refusing to reassign."
            )
        if overwrite_content:
            site.name = name.strip()
            site.logo_url = logo_url.strip() or None
            site.draft_data = page_data
            if publish_site or site.status == "published":
                site.published_data = page_data
                site.status = "published"
                site.slug_locked = True
                site.published_at = site.published_at or now
        elif publish_site and site.status != "published":
            site.published_data = validate_page_data(site.draft_data)
            site.status = "published"
            site.slug_locked = True
            site.published_at = now
        site.updated_at = now
        db.add(site)
        await db.flush()

    if demo_wallet and site.fossapay_setup_status != "ready":
        site.fossapay_setup_status = "ready"
        site.fossapay_wallet_id = f"wlt_{normalized_slug}_demo"
        site.fossapay_split_code = f"SPL_{normalized_slug.upper()[:12]}_DEMO"
        site.fossapay_bank_name = "SafeHaven Microfinance Bank"
        site.fossapay_bank_code = "090286"
        site.fossapay_account_number = "8094512026"
        db.add(site)
        await db.flush()

    persisted: list[SiteCollection] = []
    if with_draft_collections:
        publish_collections = demo_wallet and site.fossapay_setup_status == "ready"
        for item in UNIUYO_STARTER_COLLECTIONS:
            existing = (
                await db.execute(
                    select(SiteCollection).where(
                        SiteCollection.site_id == site.id,
                        SiteCollection.slug == item["slug"],
                    )
                )
            ).scalars().first()
            if existing is None:
                col = SiteCollection(
                    site_id=site.id,
                    name=item["name"],
                    slug=item["slug"],
                    description=item["description"],
                    amount_ngn=item["amount_ngn"],
                    fee_bearer=item["fee_bearer"],
                    historical_teller_enabled=item["historical_teller_enabled"],
                    form_fields=item["form_fields"],
                    status="published" if publish_collections else "draft",
                    published_at=now if publish_collections else None,
                )
                db.add(col)
                persisted.append(col)
            else:
                persisted.append(existing)

    added_admins: list[str] = []
    for raw_ident in admin_identifiers or []:
        ident = raw_ident.strip()
        if not ident:
            continue
        target = (
            await db.execute(
                select(User).where(
                    (func.lower(User.email) == ident.lower()) | (User.address == ident)
                )
            )
        ).scalars().first()
        if target is None or target.id == owner.id:
            continue
        existing_mem = (
            await db.execute(
                select(SiteMembership).where(
                    SiteMembership.site_id == site.id,
                    SiteMembership.user_id == target.id,
                )
            )
        ).scalars().first()
        if existing_mem is None:
            db.add(
                SiteMembership(
                    site_id=site.id,
                    user_id=target.id,
                    role="site_admin",
                    invited_by_user_id=owner.id,
                )
            )
            added_admins.append(target.email or target.address)

    await db.commit()
    await db.refresh(site)
    return site, persisted, added_admins


async def seed_uniuyo_csc(db: AsyncSession, owner: User | None = None) -> tuple[Site, list[SiteCollection]]:
    """Local demo helper (sets demo wallet + publishes everything for local preview)."""
    if owner is None:
        owner = (await db.execute(select(User).order_by(User.created_at.asc()))).scalars().first()
        if owner is None:
            owner = User(
                address="11111111111111111111111111111111",
                email="socials@uniuyo-csc.edu.ng",
            )
            db.add(owner)
            await db.flush()
    site, collections, _ = await provision_uniuyo_csc_site(
        db,
        owner=owner,
        publish_site=True,
        with_draft_collections=True,
        demo_wallet=True,
        overwrite_content=True,
    )
    return site, collections


async def _run_cli(args: argparse.Namespace) -> int:
    async with AsyncSessionLocal() as db:
        owner = await resolve_owner_user(
            db,
            owner_id=args.owner_id,
            owner_email=args.owner_email,
            owner_wallet=args.owner_wallet,
            create_if_missing=args.create_owner_if_missing,
        )
        admins = [a.strip() for a in (args.admins or "").split(",") if a.strip()]
        site, collections, added_admins = await provision_uniuyo_csc_site(
            db,
            owner=owner,
            slug=args.slug,
            name=args.name,
            logo_url=args.logo_url,
            publish_site=args.publish,
            with_draft_collections=not args.no_collections,
            demo_wallet=args.demo_wallet,
            overwrite_content=args.overwrite_content,
            admin_identifiers=admins,
        )
        print(
            f"Provisioned site '{site.name}' (id={site.id}, slug=/{site.slug}, status={site.status}, "
            f"owner={owner.email or owner.address}, collections={len(collections)}, "
            f"wallet={site.fossapay_setup_status}, added_admins={len(added_admins)})"
        )
        return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Provision UNIUYO Dept. of Computer Science site")
    parser.add_argument("--owner-email", default=None, help="Existing Veil user email to own the site")
    parser.add_argument("--owner-wallet", default=None, help="Existing Veil Solana wallet address to own the site")
    parser.add_argument("--owner-id", default=None, help="Existing Veil user UUID to own the site")
    parser.add_argument("--create-owner-if-missing", action="store_true", help="Create user record when --owner-wallet is not yet in DB")
    parser.add_argument("--slug", default=UNIUYO_CSC_SLUG)
    parser.add_argument("--name", default=UNIUYO_CSC_NAME)
    parser.add_argument("--logo-url", default=UNIUYO_CREST_URL)
    parser.add_argument("--publish", action="store_true", help="Publish the site immediately")
    parser.add_argument("--no-collections", action="store_true", help="Skip creating starter draft collections")
    parser.add_argument("--overwrite-content", action="store_true", help="Overwrite existing page content if site already exists")
    parser.add_argument("--admins", default=None, help="Comma-separated existing user emails/wallets to add as Site Admins")
    parser.add_argument("--demo-wallet", action="store_true", help="LOCAL DEV ONLY: attach mock FossaPay wallet and publish collections")
    args = parser.parse_args(argv)
    return asyncio.run(_run_cli(args))


if __name__ == "__main__":
    raise SystemExit(main())
