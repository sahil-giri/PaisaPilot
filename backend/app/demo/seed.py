"""Load demo data into an EXISTING user's account from the command line (development only).

Usage (from backend/, with backend/.env configured):
    python -m app.demo.seed --email demo@paisapilot.local
    python -m app.demo.seed --email demo@paisapilot.local --reset

Register the user first (POST /api/v1/auth/register). --reset asks you to type the
confirmation phrase unless --confirm is given. Same safety rules as the API endpoint.
"""

import argparse
import sys

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.errors import AppError
from app.core.time import today_ist
from app.db.session import get_engine
from app.models.user import User
from app.services.demo import RESET_CONFIRMATION, load_demo_data


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--email", required=True, help="Email of an existing user")
    parser.add_argument("--reset", action="store_true", help="Replace existing demo data")
    parser.add_argument("--confirm", help=f'Confirmation phrase: "{RESET_CONFIRMATION}"')
    args = parser.parse_args(argv)

    if get_settings().environment != "development":
        print("Refusing: demo data can only be loaded when ENVIRONMENT=development.")
        return 2
    engine = get_engine()
    if engine is None:
        print("Refusing: DATABASE_URL is not configured in backend/.env.")
        return 2

    confirm = args.confirm
    if args.reset and confirm is None:
        confirm = input(f'Type "{RESET_CONFIRMATION}" to replace this user\'s demo data: ')

    with Session(engine) as db:
        user = db.scalar(select(User).where(User.email == args.email.lower()))
        if user is None:
            print(f"No user with email {args.email}. Register via the API first.")
            return 1
        try:
            result = load_demo_data(db, user.id, today_ist(), reset=args.reset, confirm=confirm)
        except AppError as exc:
            print(f"Not loaded ({exc.code}): {exc.message}")
            return 1

    print(
        f"Loaded demo data for {args.email}: {result.transactions} transactions "
        f"({result.date_from} to {result.date_to}), {result.accounts} accounts, "
        f"{result.recurring_payments} recurring payments, {result.goals} goals, "
        f"{result.budgets} budgets." + (" Previous demo data replaced." if result.reset else "")
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
