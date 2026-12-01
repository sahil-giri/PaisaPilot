from fastapi import APIRouter

from app.api.deps import CurrentUser, DbSession
from app.models.enums import TxnType
from app.schemas.account import AccountList, AccountOut
from app.schemas.category import CategoryList, CategoryOut
from app.schemas.common import error_responses
from app.services import reference_data as svc

router = APIRouter(tags=["reference data"])


@router.get("/categories", response_model=CategoryList, responses=error_responses(401, 422))
def list_categories(user: CurrentUser, db: DbSession, kind: TxnType | None = None):
    """System categories plus the user's own. Filter with ?kind=expense etc."""
    return CategoryList(
        items=[
            CategoryOut(
                id=c.id,
                slug=c.slug,
                name=c.name,
                kind=c.kind,
                group=c.group,
                is_essential=c.is_essential,
                is_system=c.user_id is None,
            )
            for c in svc.list_categories(db, user.id, kind)
        ]
    )


@router.get("/accounts", response_model=AccountList, responses=error_responses(401))
def list_accounts(user: CurrentUser, db: DbSession):
    return AccountList(items=[AccountOut.model_validate(a) for a in svc.list_accounts(db, user.id)])
