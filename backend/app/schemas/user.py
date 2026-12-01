from datetime import datetime
from uuid import UUID

from app.schemas.common import ApiModel


class UserOut(ApiModel):
    id: UUID
    email: str
    full_name: str
    created_at: datetime
