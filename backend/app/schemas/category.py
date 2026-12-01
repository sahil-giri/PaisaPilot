from uuid import UUID

from app.models.enums import TxnType
from app.schemas.common import ApiModel


class CategorySummary(ApiModel):
    """Embedded in transactions."""

    id: UUID
    slug: str
    name: str
    kind: TxnType
    group: str


class CategoryOut(CategorySummary):
    is_essential: bool
    is_system: bool


class CategoryList(ApiModel):
    items: list[CategoryOut]
