from datetime import date, datetime
from typing import Annotated, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator

from app.schemas.common import ApiModel, ApiRequest
from app.schemas.simulations import StressRequest, WhatIfRequest

Area = Literal[
    "spending",
    "accounts",
    "budgets",
    "recurring",
    "leaks",
    "forecast",
    "health",
    "stress_test",
    "digital_twin",
]
Role = Literal["user", "assistant"]
ReplySource = Literal["mock", "openai"]
Question = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=1200)]
MAX_ANSWER = 3000


class ChatRequest(ApiRequest):
    message: Question
    conversation_id: UUID | None = None
    areas: Annotated[list[Area], Field(min_length=1, max_length=9)] = Field(
        default_factory=lambda: ["spending"]
    )
    date_from: date | None = None
    date_to: date | None = None
    stress_test: StressRequest | None = None
    digital_twin: WhatIfRequest | None = None

    @model_validator(mode="after")
    def check_options(self):
        if "\x00" in self.message:
            raise ValueError("message must not contain NUL characters")
        if len(set(self.areas)) != len(self.areas):
            raise ValueError("areas must be unique")
        for area in ("stress_test", "digital_twin"):
            if (getattr(self, area) is not None) != (area in self.areas):
                raise ValueError(f"{area} requires both the area and its scenario input")
        if "spending" not in self.areas and (self.date_from or self.date_to):
            raise ValueError("dateFrom and dateTo require the spending area")
        return self


class ProviderAnswer(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    answer: str


class MessageOut(ApiModel):
    sequence: int
    role: Role
    content: str
    source: ReplySource | None = None
    created_at: datetime


class ConversationOut(ApiModel):
    id: UUID
    created_at: datetime
    updated_at: datetime


class ConversationList(ApiModel):
    items: list[ConversationOut]
    has_more: bool


class ConversationDetail(ApiModel):
    conversation: ConversationOut
    messages: list[MessageOut]
    has_more: bool


class ChatResponse(ApiModel):
    conversation: ConversationOut
    message: MessageOut
    areas: list[Area]
