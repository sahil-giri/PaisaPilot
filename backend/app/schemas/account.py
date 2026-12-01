from uuid import UUID

from app.models.enums import AccountType
from app.schemas.common import ApiModel


class AccountOut(ApiModel):
    id: UUID
    name: str
    account_type: AccountType
    institution: str | None
    last4: str | None
    is_active: bool


class AccountList(ApiModel):
    items: list[AccountOut]
