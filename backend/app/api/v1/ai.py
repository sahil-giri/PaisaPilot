from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Query, Response
from sqlalchemy.exc import SQLAlchemyError

from app.api.deps import CurrentCalculation, CurrentUser, DbSession
from app.core.errors import AppError
from app.schemas.ai import ChatRequest, ChatResponse, ConversationDetail, ConversationList
from app.schemas.common import error_responses
from app.services import ai_chat

router = APIRouter(prefix="/ai", tags=["ai"])
Limit = Annotated[int, Query(ge=1, le=100)]


@router.post("/chat", responses=error_responses(401, 404, 409, 422, 500, 502, 503, 504))
def chat(
    body: ChatRequest, context: CurrentCalculation, db: DbSession, response: Response
) -> ChatResponse:
    response.headers["Cache-Control"] = "no-store"
    try:
        return ai_chat.chat(context.db, db, context.user_id, body)
    except SQLAlchemyError:
        # SQL errors can contain bind parameters, including private chat content.
        raise AppError(
            500, "AI_CHAT_STORAGE_ERROR", "The assistant could not save this turn"
        ) from None


@router.get("/conversations", responses=error_responses(401, 422, 503))
def conversations(
    user: CurrentUser,
    db: DbSession,
    response: Response,
    limit: Limit = 20,
    offset: Annotated[int, Query(ge=0, le=10000)] = 0,
) -> ConversationList:
    response.headers["Cache-Control"] = "no-store"
    return ai_chat.list_conversations(db, user.id, limit, offset)


@router.get("/conversations/{conversation_id}", responses=error_responses(401, 404, 422, 503))
def conversation(
    conversation_id: UUID,
    user: CurrentUser,
    db: DbSession,
    response: Response,
    limit: Limit = 50,
    after_sequence: Annotated[int, Query(alias="afterSequence", ge=0, le=2147483647)] = 0,
) -> ConversationDetail:
    response.headers["Cache-Control"] = "no-store"
    return ai_chat.detail(db, user.id, conversation_id, limit, after_sequence)


@router.delete(
    "/conversations/{conversation_id}",
    status_code=204,
    responses=error_responses(401, 404, 422, 503),
)
def delete(conversation_id: UUID, user: CurrentUser, db: DbSession) -> Response:
    ai_chat.delete(db, user.id, conversation_id)
    return Response(status_code=204, headers={"Cache-Control": "no-store"})
