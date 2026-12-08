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
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
