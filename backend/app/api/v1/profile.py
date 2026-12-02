from fastapi import APIRouter, Response, status

from app.api.deps import CurrentUser, DbSession
from app.schemas.common import error_responses
from app.schemas.profile import ProfileOut, ProfileUpdate
from app.services import profile as svc

router = APIRouter(prefix="/profile", tags=["profile"])


def upsert_status(inserted: bool) -> int:
    """201 when this request created the profile, 200 when it replaced an existing one."""
    return status.HTTP_201_CREATED if inserted else status.HTTP_200_OK


@router.get("", response_model=ProfileOut, responses=error_responses(401, 422, 503))
def get_profile(user: CurrentUser, db: DbSession) -> ProfileOut:
    """The logged-in user's financial profile. Before the first PUT this returns the defaults
    with `exists: false`; nothing is created."""
    return svc.get_profile(db, user.id)


@router.put(
    "",
    response_model=ProfileOut,
    responses={
        status.HTTP_201_CREATED: {"model": ProfileOut, "description": "Profile created"},
        **error_responses(401, 422, 503),
    },
)
def put_profile(
    body: ProfileUpdate, user: CurrentUser, db: DbSession, response: Response
) -> ProfileOut:
    """Create (201) or replace (200) the whole profile. Fields left out take their defaults.
    Safe to repeat and safe under concurrent first requests."""
    profile, inserted = svc.upsert_profile(db, user.id, body)
    response.status_code = upsert_status(inserted)
    return profile
