"""Financial profile use-cases (M0 contract v0.2). Every statement is scoped to the
authenticated user's id, which always comes from the token, never from the request body."""

import uuid
from uuid import UUID

from sqlalchemy import Insert, func, literal_column, or_
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.orm import Session

from app.core.errors import AppError
from app.db.financial_scope import financial_select, has_real_finance
from app.models.profile import FinancialProfile
from app.schemas.profile import PROFILE_FIELDS, ProfileOut, ProfileUpdate

# The unique constraint on financial_profiles.user_id (created by migration 0002 through the
# naming convention). It is what makes one-profile-per-user safe under concurrency.
PROFILE_USER_CONSTRAINT = "uq_financial_profiles_user_id"

# Columns an update must never touch: identity, ownership, demo marker, creation time.
PRESERVED_ON_UPDATE = ("id", "user_id", "is_demo", "created_at")


def _to_out(row) -> ProfileOut:
    return ProfileOut(
        exists=True,
        **{field: getattr(row, field) for field in PROFILE_FIELDS},
        created_at=row.created_at,
        updated_at=row.updated_at,
    )


def get_profile(db: Session, user_id: UUID) -> ProfileOut:
    """Read-only. Returns the defaults with exists=false when there is no profile yet; it
    never inserts a row."""
    profile = db.scalar(financial_select(FinancialProfile, user_id))
    return _to_out(profile) if profile is not None else ProfileOut.defaults()


def upsert_statement(user_id: UUID, data: ProfileUpdate) -> Insert:
    """One atomic PostgreSQL statement: INSERT ... ON CONFLICT ON CONSTRAINT
    uq_financial_profiles_user_id DO UPDATE ... RETURNING ..., (xmax = 0) AS inserted.

    - A new row gets is_demo = false (profiles created through the API are real data).
    - On conflict only the eight profile fields and updated_at change; id, user_id, is_demo
      and created_at are never in the update list, so an existing (e.g. demo) profile keeps
      them.
    - updated_at is set explicitly to now(): the ORM's onupdate hook does not run for a core
      INSERT ... ON CONFLICT.
    - Two simultaneous first PUTs cannot create two rows: PostgreSQL resolves the conflict on
      the unique constraint, so one request inserts and the other updates.
    - xmax = 0 is true only for a row this statement freshly inserted (201 vs 200).
    """
    values = {field: getattr(data, field) for field in PROFILE_FIELDS}
    stmt = pg_insert(FinancialProfile).values(
        id=uuid.uuid4(), user_id=user_id, is_demo=False, **values
    )
    stmt = stmt.on_conflict_do_update(
        constraint=PROFILE_USER_CONSTRAINT,
        where=or_(FinancialProfile.is_demo.is_(False), ~has_real_finance(user_id)),
        set_={
            **{field: stmt.excluded[field] for field in PROFILE_FIELDS},
            "updated_at": func.now(),
        },
    )
    return stmt.returning(
        *FinancialProfile.__table__.c,
        literal_column("(xmax = 0)").label("inserted"),
    )


def upsert_profile(db: Session, user_id: UUID, data: ProfileUpdate) -> tuple[ProfileOut, bool]:
    """Create or replace the user's profile. Returns (profile, inserted)."""
    row = db.execute(upsert_statement(user_id, data)).one_or_none()
    if row is None:
        db.rollback()
        raise AppError(409, "DEMO_PROFILE_EXISTS", "This account already has a saved demo profile")
    db.commit()
    return _to_out(row), bool(row.inserted)
