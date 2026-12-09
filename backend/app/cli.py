import argparse
import asyncio
import sys

from sqlmodel import select

import app.models  # noqa: F401
from app.models.admin import AdminRole, AdminUser
from app.services.admin_auth import create_or_update_admin_user, seed_admin_wallets
from core.config import settings
from core.session import AsyncSessionLocal


async def _cmd_seed_wallets(wallets_arg: str | None, role: str) -> int:
    wallets = (
        [w.strip() for w in wallets_arg.split(",") if w.strip()]
        if wallets_arg
        else settings.admin_seed_wallets_list
    )
    if not wallets:
        print("No wallets provided via --wallets or ADMIN_SEED_WALLETS.", file=sys.stderr)
        return 1
    async with AsyncSessionLocal() as db:
        seeded = await seed_admin_wallets(db, wallets, role=role)
    for admin in seeded:
        print(
            f"Seeded admin {admin.id} wallet={admin.wallet_address} "
            f"role={admin.role} setup_complete={not admin.must_complete_setup}"
        )
    return 0


async def _cmd_create_admin(
    email: str | None,
    password: str | None,
    full_name: str | None,
    wallet: str | None,
    role: str,
) -> int:
    async with AsyncSessionLocal() as db:
        admin = await create_or_update_admin_user(
            db,
            email=email,
            password=password,
            full_name=full_name,
            wallet_address=wallet,
            role=role,
        )
    print(
        f"Admin ready: id={admin.id} email={admin.email or '-'} "
        f"wallet={admin.wallet_address or '-'} role={admin.role} "
        f"setup_complete={not admin.must_complete_setup}"
    )
    return 0


async def _cmd_list_admins() -> int:
    async with AsyncSessionLocal() as db:
        admins = (
            await db.execute(select(AdminUser).order_by(AdminUser.created_at.asc()))
        ).scalars().all()
    if not admins:
        print("No admin_users records found.")
        return 0
    for admin in admins:
        print(
            f"{admin.id} | role={admin.role} | email={admin.email or '-'} "
            f"| wallet={admin.wallet_address or '-'} | active={admin.is_active} "
            f"| setup_done={not admin.must_complete_setup} | 2fa={admin.totp_enabled}"
        )
    return 0


async def _cmd_provision_uniuyo_csc(args: argparse.Namespace) -> int:
    from scripts.seed_uniuyo_csc_showcase import provision_uniuyo_csc_site, resolve_owner_user

    async with AsyncSessionLocal() as db:
        try:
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
                demo_wallet=False,
                overwrite_content=args.overwrite_content,
                admin_identifiers=admins,
            )
        except ValueError as exc:
            print(str(exc), file=sys.stderr)
            return 1
    print(
        f"Provisioned site '{site.name}' (id={site.id}, slug=/{site.slug}, status={site.status}, "
        f"owner={owner.email or owner.address}, collections={len(collections)}, "
        f"wallet={site.fossapay_setup_status}, added_admins={len(added_admins)})"
    )
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="python -m app.cli", description="Veil Admin CLI")
    sub = parser.add_subparsers(dest="command", required=True)

    seed_p = sub.add_parser(
        "seed-wallets",
        help="Seed admin_users from ADMIN_SEED_WALLETS env var or --wallets",
    )
    seed_p.add_argument("--wallets", default=None, help="Comma-separated Solana wallet addresses")
    seed_p.add_argument(
        "--role",
        default=AdminRole.SUPER_ADMIN.value,
        choices=[r.value for r in AdminRole],
    )

    create_p = sub.add_parser("create-admin", help="Create or update an admin user")
    create_p.add_argument("--email", default=None)
    create_p.add_argument("--password", default=None)
    create_p.add_argument("--name", default=None)
    create_p.add_argument("--wallet", default=None)
    create_p.add_argument(
        "--role",
        default=AdminRole.SUPER_ADMIN.value,
        choices=[r.value for r in AdminRole],
    )

    sub.add_parser("list-admins", help="List all admin_users")

    uniuyo_p = sub.add_parser(
        "provision-uniuyo-csc",
        help="Provision the Department of Computer Science, University of Uyo site for a real owner (production-safe)",
    )
    uniuyo_p.add_argument("--owner-email", default=None, help="Existing Veil user email")
    uniuyo_p.add_argument("--owner-wallet", default=None, help="Existing Veil Solana wallet address")
    uniuyo_p.add_argument("--owner-id", default=None, help="Existing Veil user UUID")
    uniuyo_p.add_argument(
        "--create-owner-if-missing",
        action="store_true",
        help="Create user record when --owner-wallet is not yet in DB",
    )
    uniuyo_p.add_argument("--slug", default="uniuyo-csc")
    uniuyo_p.add_argument("--name", default="Department of Computer Science, University of Uyo")
    uniuyo_p.add_argument("--logo-url", default="/brands/uniuyo-csc-crest.svg")
    uniuyo_p.add_argument("--publish", action="store_true", help="Publish the site immediately")
    uniuyo_p.add_argument("--no-collections", action="store_true", help="Skip starter draft collections")
    uniuyo_p.add_argument("--overwrite-content", action="store_true", help="Overwrite page content if site exists")
    uniuyo_p.add_argument("--admins", default=None, help="Comma-separated emails/wallets to invite as Site Admins")
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    if args.command == "seed-wallets":
        return asyncio.run(_cmd_seed_wallets(args.wallets, args.role))
    if args.command == "create-admin":
        return asyncio.run(
            _cmd_create_admin(args.email, args.password, args.name, args.wallet, args.role)
        )
    if args.command == "list-admins":
        return asyncio.run(_cmd_list_admins())
    if args.command == "provision-uniuyo-csc":
        return asyncio.run(_cmd_provision_uniuyo_csc(args))
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
