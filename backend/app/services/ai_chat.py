from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.errors import AppError
from app.db.scoping import owned_select
from app.models.ai import AIConversation, AIMessage
from app.schemas.ai import (
    ChatRequest,
    ChatResponse,
    ConversationDetail,
    ConversationList,
    ConversationOut,
    MessageOut,
)
from app.services import ai_context, ai_provider
from app.services.auth_service import get_active_user


def _conversation(
    db: Session, user_id: UUID, conversation_id: UUID, *, lock: bool = False
) -> AIConversation:
    statement = owned_select(AIConversation, user_id).where(AIConversation.id == conversation_id)
    if lock:
        statement = statement.with_for_update()
    conversation = db.scalar(statement)
    if conversation is None:
        raise AppError(404, "AI_CONVERSATION_NOT_FOUND", "Conversation not found")
    return conversation


def _messages(db: Session, user_id: UUID, conversation_id: UUID):
    return (
        select(AIMessage)
        .join(AIConversation, AIMessage.conversation_id == AIConversation.id)
        .where(AIConversation.user_id == user_id, AIMessage.conversation_id == conversation_id)
    )


def list_conversations(db: Session, user_id: UUID, limit: int, offset: int) -> ConversationList:
    rows = list(
        db.scalars(
            owned_select(AIConversation, user_id)
            .order_by(AIConversation.updated_at.desc(), AIConversation.id.desc())
            .offset(offset)
            .limit(limit + 1)
        )
    )
    return ConversationList(
        items=[ConversationOut.model_validate(row) for row in rows[:limit]],
        has_more=len(rows) > limit,
    )


def detail(
    db: Session, user_id: UUID, conversation_id: UUID, limit: int, after_sequence: int
) -> ConversationDetail:
    conversation = _conversation(db, user_id, conversation_id)
    rows = list(
        db.scalars(
            _messages(db, user_id, conversation_id)
            .where(AIMessage.sequence > after_sequence)
            .order_by(AIMessage.sequence)
            .limit(limit + 1)
        )
    )
    return ConversationDetail(
        conversation=ConversationOut.model_validate(conversation),
        messages=[MessageOut.model_validate(row) for row in rows[:limit]],
        has_more=len(rows) > limit,
    )


def delete(db: Session, user_id: UUID, conversation_id: UUID) -> None:
    db.delete(_conversation(db, user_id, conversation_id, lock=True))
    db.commit()


def chat(read_db: Session, write_db: Session, user_id: UUID, body: ChatRequest) -> ChatResponse:
    conversation_id = body.conversation_id
    expected_count = 0
    history = []
    try:
        if conversation_id is not None:
            expected_count = _conversation(read_db, user_id, conversation_id).message_count
            rows = list(
                read_db.scalars(
                    _messages(read_db, user_id, conversation_id)
                    .order_by(AIMessage.sequence.desc())
                    .limit(6)
                )
            )
            history = [
                {"role": row.role, "content": row.content[:600], "source": row.source}
                for row in reversed(rows)
            ]
        facts = ai_context.collect(read_db, user_id, body)
    finally:
        # Release the reporting connection before the external call. write_db is still unused.
        read_db.rollback()

    reply = ai_provider.generate(body.message, history, facts)
    # Re-check before making any writes. The owner can delete or append during the provider call.
    if get_active_user(write_db, user_id) is None:
        raise AppError(
            401,
            "NOT_AUTHENTICATED",
            "Invalid or expired token",
            headers={"WWW-Authenticate": "Bearer"},
        )
    if conversation_id is None:
        conversation = AIConversation(user_id=user_id)
        write_db.add(conversation)
        write_db.flush()
    else:
        conversation = _conversation(write_db, user_id, conversation_id, lock=True)
        if conversation.message_count != expected_count:
            raise AppError(409, "AI_CONVERSATION_CHANGED", "Conversation changed; retry the turn")

    assistant = AIMessage(
        conversation_id=conversation.id,
        sequence=expected_count + 2,
        role="assistant",
        content=reply.content,
        source=reply.source,
    )
    write_db.add_all(
        [
            AIMessage(
                conversation_id=conversation.id,
                sequence=expected_count + 1,
                role="user",
                content=body.message,
            ),
            assistant,
        ]
    )
    conversation.message_count = expected_count + 2
    write_db.flush()
    write_db.refresh(conversation)
    result = ChatResponse(
        conversation=ConversationOut.model_validate(conversation),
        message=MessageOut.model_validate(assistant),
        areas=body.areas,
    )
    write_db.commit()
    return result
