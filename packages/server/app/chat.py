from datetime   import datetime
from typing     import Annotated
from fastapi    import APIRouter, Depends, HTTPException
from pydantic   import BaseModel, ConfigDict, StringConstraints
from sqlalchemy import select, func, tuple_

from app.auth       import DbSession, get_current_user, require_trusted_origin
from app.models     import Conversation, ConversationMember, Message, User, Friendship
from app.realtime   import hub

router = APIRouter(prefix="/api/conversations", tags=["chat"])
CurrentUser = Annotated[User, Depends(get_current_user)]

class ConversationInput(BaseModel):
    model_config = ConfigDict(extra='forbid')
    user_id: int

class ConversationResponse(BaseModel):
    id: int
    other_user_id: int
    other_username: str
    created_at: datetime
    unread_count: int

MessageBody = Annotated[str, StringConstraints(strip_whitespace = True, min_length = 1, max_length = 2000)]

class MessageInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    body: MessageBody

class MessageResponse(BaseModel):
    id: int
    conversation_id: int
    sender_id: int
    body: str
    created_at: datetime


def find_membership(db: DbSession, conversation_id: int, user_id: int) -> ConversationMember:
    member = db.get(ConversationMember, (conversation_id, user_id))
    if member is None:
        raise HTTPException(404, "Conversation not found")
    return(member)

def find_other_member(db: DbSession, conversation_id: int, user_id: int) -> int | None:
    return db.scalar(
        select(ConversationMember.user_id).where(
            ConversationMember.conversation_id == conversation_id,
            ConversationMember.user_id != user_id,
        )
    )
def lock_friendship(db: DbSession, first_id: int, second_id: int) -> Friendship:
    user_a_id, user_b_id = sorted((first_id, second_id))
    return(db.scalar(select(Friendship).where(Friendship.user_a_id == user_a_id, 
    Friendship.user_b_id == user_b_id).with_for_update())
    )
    

def count_unread(db: DbSession, conversation_id: int, user_id: int) -> int:
    member = find_membership(db, conversation_id, user_id)
    query = select(func.count()).select_from(Message).where(
        Message.conversation_id == conversation_id, Message.sender_id != user_id,
    )
    if member.last_read_at is not None:
        query = query.where(Message.created_at > member.last_read_at)
    return(db.scalar(query))

def find_conversation(db: DbSession, first_id: int, second_id: int) -> Conversation | None:
    mine = select(ConversationMember.conversation_id).where(ConversationMember.user_id == first_id)
    conversation_id = db.scalar(
        select(ConversationMember.conversation_id).where(ConversationMember.user_id == second_id, ConversationMember.conversation_id.in_(mine),
        )
    )
    if conversation_id is None:
        return(None)
    return (db.get(Conversation, conversation_id))

@router.post("", status_code = 201, dependencies = [Depends(require_trusted_origin)])
def start_conversation(body: ConversationInput, db: DbSession, user: CurrentUser) -> ConversationResponse:
    if body.user_id == user.id:
        raise HTTPException(422, "You can't chat with yourself.")
    other = db.get(User, body.user_id)
    if other is None:
        raise HTTPException(404, "User not found.")
    if lock_friendship(db, user.id, body.user_id) is None:
        raise HTTPException(403, "You can only chat with friends.")

    conv = find_conversation(db, user.id, body.user_id)
    if conv is None:
        conv = Conversation()
        db.add(conv)
        db.flush()
        db.add_all([
            ConversationMember(conversation_id = conv.id, user_id = user.id),
            ConversationMember(conversation_id = conv.id, user_id = body.user_id)
        ])
        db.commit()
        db.refresh(conv)
    return(ConversationResponse(id = conv.id,
                                other_user_id = other.id,
                                other_username = other.username,
                                created_at = conv.created_at,
                                unread_count = count_unread(db, conv.id, user.id)
                                ))


@router.post("/{conversation_id}/messages", status_code = 201, dependencies = [Depends(require_trusted_origin)])
def send_message(conversation_id: int, body: MessageInput, db: DbSession, user: CurrentUser, ) -> MessageResponse:
    find_membership(db, conversation_id, user.id)
    other_id = find_other_member(db, conversation_id, user.id)
    if other_id is None:
        raise HTTPException(404, "Conversation not found")
    if lock_friendship(db, user.id, other_id) is None:
        raise HTTPException(403, "You can only message your friends.")
    msg = Message(conversation_id=conversation_id, sender_id=user.id, body=body.body)
    db.add(msg)
    db.commit()
    db.refresh(msg)
    response = message_response(msg)
    payload = {"conversationId": conversation_id, "message": response.model_dump(mode="json")}
    hub.publish(user.id, "chat:message", payload)
    hub.publish(other_id, "chat:message", payload)
    return response

def message_response(msg: Message) -> MessageResponse:
    return(MessageResponse(
        id = msg.id,
        conversation_id = msg.conversation_id,
        sender_id = msg.sender_id,
        body = msg.body,
        created_at = msg.created_at,

    )
    )


@router.get("/{conversation_id}/messages")
def list_messages(conversation_id: int, user: CurrentUser, db: DbSession, before: int | None = None, after: int | None = None) -> list[MessageResponse]:
    find_membership(db, conversation_id, user.id)
    if before is not None and after is not None:
        raise HTTPException(400, "Use either before or after, not both.")
    query = select(Message).where(Message.conversation_id == conversation_id)

    if before is not None:
        cursor = db.get(Message, before)
        if cursor is None or cursor.conversation_id != conversation_id:
            raise HTTPException(404, "Message not found.")
        query = query.where(tuple_(Message.created_at, Message.id) < (cursor.created_at, cursor.id))
    if after is not None:
        cursor = db.get(Message, after)
        if cursor is None or cursor.conversation_id != conversation_id:
            raise HTTPException(404, "Message not found.")
        query = query.where(tuple_(Message.created_at, Message.id) > (cursor.created_at, cursor.id))
        order = (Message.created_at.asc(), Message.id.asc())
    else:
        order = (Message.created_at.desc(), Message.id.desc())
    messages = db.scalars(query.order_by(*order).limit(50))

    result = []
    for m in messages:
        result.append(message_response(m))
    return result

@router.get("")
def list_conversations(db: DbSession, user: CurrentUser) -> list[ConversationResponse]:
    conversation_ids = db.scalars(
        select(ConversationMember.conversation_id).where(ConversationMember.user_id == user.id)
    )

    result = []
    for conversation_id in conversation_ids:
        conv = db.get(Conversation, conversation_id)
        other_id = find_other_member(db, conversation_id, user.id)
        other = db.get(User, other_id) if other_id is not None else None
        if other is None:
            continue        
        result.append(ConversationResponse(
            id = conv.id,
            other_user_id = other.id,
            other_username = other.username,
            created_at = conv.created_at,
            unread_count = count_unread(db, conversation_id, user.id),
        ))
    return(result)

@router.post("/{conversation_id}/read", status_code = 204, dependencies=[Depends(require_trusted_origin)])
def mark_read(conversation_id: int, db: DbSession, user: CurrentUser) -> None:
    member = find_membership(db, conversation_id, user.id)
    member.last_read_at = func.now()
    db.commit()
