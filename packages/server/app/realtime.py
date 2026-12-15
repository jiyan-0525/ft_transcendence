"""Single-process WebSocket transport; domain code persists and authorizes events."""
import asyncio
import anyio
from dataclasses import dataclass, field
from datetime import UTC, datetime
from hashlib import sha256
import json
from typing import Any
import logging

from fastapi import APIRouter, WebSocket, WebSocketDisconnect
from sqlalchemy import select, event, or_
from sqlalchemy.orm import Session
from starlette.concurrency import run_in_threadpool

from app.config import settings
from app.database import SessionLocal
from app.models import AuthSession, User, ConversationMember, Friendship
from app.friends import find_friendship

router = APIRouter()
logger = logging.getLogger(__name__)

def session_user(token: str) -> int | None:
    # A fresh short-lived transaction for each check; no DB session per socket.
    with SessionLocal() as db:
        return db.scalar(select(User.id).join(AuthSession, AuthSession.user_id == User.id).where(
            AuthSession.token_hash == sha256(token.encode()).hexdigest(),
            AuthSession.revoked_at.is_(None), AuthSession.expires_at > datetime.now(UTC),
            User.is_active.is_(True), User.email_verified.is_(True),
        ))


def trusted_origin(origin: str | None) -> bool:
    allowed = {settings.auth_allowed_origin} if settings.auth_allowed_origin else set()
    if settings.app_env != 'production':
        allowed.update(f'http://{host}:{port}' for host in ('localhost', '127.0.0.1') for port in (5173, 8000))
    # Unlike REST scripts, browser socket handshakes must always supply Origin.
    return origin is not None and origin in allowed


@dataclass(eq=False)
class Connection:
    socket: WebSocket
    user_id: int
    token: str = field(repr=False)
    queue: asyncio.Queue = field(default_factory=lambda: asyncio.Queue(maxsize=64))
    loop: asyncio.AbstractEventLoop = field(default_factory=asyncio.get_running_loop)

    closing: bool = False

    def enqueue(self, frame: dict[str, Any] | int) -> None:
        if self.closing:
            return
        if isinstance(frame, int):
            self.closing = True
        try:
            self.queue.put_nowait(frame)
        except asyncio.QueueFull:
            # Replace queued events with a close signal; slow peers must reconnect
            # and fetch persisted history rather than block other users.
            while not self.queue.empty():
                self.queue.get_nowait()
            self.closing = True
            self.queue.put_nowait(1013)


class ConnectionHub:
    def __init__(self):
        self.connections: dict[int, set[Connection]] = {}

    def add(self, connection: Connection) -> None:
        self.connections.setdefault(connection.user_id, set()).add(connection)

    def remove(self, connection: Connection) -> None:
        sockets = self.connections.get(connection.user_id)
        if sockets is not None:
            sockets.discard(connection)
            if not sockets:
                self.connections.pop(connection.user_id, None)

    def connection_count(self, user_id: int) -> int:
        return len(self.connections.get(user_id, ()))

    async def deliver(self, connection: Connection, event_type: str, payload: Any) -> None:
        if await run_in_threadpool(session_user, connection.token) == connection.user_id:
            connection.enqueue({'type': event_type, 'payload': payload})
        else:
            connection.enqueue(4401)

    async def send_user(self, user_id: int, event_type: str, payload: Any) -> None:
        """Server-only: caller must authorize recipients and commit domain data first."""
        for connection in tuple(self.connections.get(user_id, ())):
            await self.deliver(connection, event_type, payload)

    def publish(self, user_id: int, event_type: str, payload: Any) -> None:
        """Like send_user, but callable from sync route handlers. Does not wait."""
        for connection in tuple(self.connections.get(user_id, ())):
            asyncio.run_coroutine_threadsafe(self.deliver(connection, event_type, payload), connection.loop)


hub = ConnectionHub()

def friend_ids(user_id: int) -> list[int]:
    with SessionLocal() as db:
        rows = db.execute(select(Friendship.user_a_id, Friendship.user_b_id).where(
            or_(Friendship.user_a_id == user_id, Friendship.user_b_id == user_id)
        ))
        return([b if a == user_id else a for a, b in rows])

def announce(user_id: int, friends: list[int], online: bool) -> None:
    for friend_id in friends:
        hub.publish(friend_id, 'presence:update', {'userId': user_id, 'online': online})

async def writer(connection: Connection) -> None:
    while True:
        frame = await connection.queue.get()
        if isinstance(frame, int):
            await connection.socket.close(code=frame)
            return
        await asyncio.wait_for(connection.socket.send_json(frame), timeout=5)


async def watch_session(connection: Connection) -> None:
    while True:
        await asyncio.sleep(settings.ws_session_check_seconds)
        if await run_in_threadpool(session_user, connection.token) != connection.user_id:
            connection.enqueue(4401)
            await asyncio.Future()


async def reader(connection: Connection) -> None:
    while True:
        raw = await asyncio.wait_for(connection.socket.receive(), timeout=settings.ws_idle_seconds)
        if raw['type'] == 'websocket.disconnect':
            return
        if await run_in_threadpool(session_user, connection.token) != connection.user_id:
            connection.enqueue(4401)
            # Let the writer deliver the close, rather than cancelling it here.
            await asyncio.Future()
        text = raw.get('text')
        if text is None or len(text.encode('utf-8')) > settings.ws_max_message_bytes:
            connection.enqueue(1009 if text is not None else 1003)
            await asyncio.Future()
        try:
            frame = json.loads(text)
            valid = isinstance(frame, dict) and isinstance(frame.get('type'), str) and set(frame) <= {'type', 'payload'}
        except (ValueError, RecursionError):
            valid = False
        if not valid:
            connection.enqueue({'type': 'ws:error', 'payload': {'code': 'INVALID_PAYLOAD', 'message': 'Use a JSON frame with type and optional payload.'}})
        elif frame['type'] == 'ping':
            connection.enqueue({'type': 'pong'})
        elif frame['type'] in ('typing:start', 'typing:stop'):
            await handle_typing(connection, frame)
        else:
            # No arbitrary user subscriptions or client-controlled recipient IDs.
            connection.enqueue({'type': 'ws:error', 'payload': {'code': 'UNSUPPORTED_EVENT', 'message': 'This event is not implemented.'}})

def typing_peer(user_id: int, conversation_id: int) -> int | None:
    """The other member of the conversation, if user_id may send typing events."""
    with SessionLocal() as db:
        member_ids = set(db.scalars(
            select(ConversationMember.user_id).where(ConversationMember.conversation_id == conversation_id
            )
        ))
        if user_id not in member_ids or len(member_ids) != 2:
            return (None)
        other_id = (member_ids - {user_id}).pop()
        if find_friendship(db, user_id, other_id) is None:
            return(None)
        return(other_id)

async def handle_typing(connection: Connection, frame: dict) -> None:
    payload = frame.get('payload')
    conversation_id = payload.get('conversationId') if isinstance(payload, dict) else None
    # Reject before querying: ids are SERIAL (int4), and an out-of-range int
    # raises a database DataError that would tear down the socket instead.
    if type(conversation_id) is not int or not 1 <= conversation_id <= 2_147_483_647:
        connection.enqueue({'type': 'ws:error', 'payload': {'code': 'INVALID_PAYLOAD', 'message': 'conversationId must be a number.'}})
        return
    other_id = await run_in_threadpool(typing_peer, connection.user_id, conversation_id)
    if other_id is None:
        connection.enqueue({'type': 'ws:error', 'payload': {'code': 'FORBIDDEN', 'message': 'You cannot type in this conversation.'}})
        return
    hub.publish(other_id, frame['type'], {'conversationId': conversation_id, 'userId': connection.user_id})


@event.listens_for(Session, 'after_commit')
def push_new_notification(db: Session) -> None:
    pending = db.info.get('new_notifications', {})
    transaction = db.get_nested_transaction() or db.get_transaction()
    notifications = pending.pop(transaction, [])
    if transaction.nested:
        # A savepoint committed: the outer transaction can still roll back.
        pending.setdefault(transaction.parent, []).extend(notifications)
        return
    for n in notifications:
        try:
            hub.publish(n.recipient_id, 'notification:new', {'id': n.id, 'kind': n.kind, 'actorId': n.actor_id, 'resourceId': n.resource_id})
        except Exception:
            # Already saved; the client still gets it from GET /api/notifications.
            logger.exception('Could not push notification %s', n.id)


@event.listens_for(Session, 'after_rollback')
def drop_new_notification(db: Session) -> None:
    transaction = db.get_nested_transaction() or db.get_transaction()
    db.info.get('new_notifications', {}).pop(transaction, None)


@event.listens_for(Session, 'after_transaction_end')
def forget_new_notifications(db: Session, transaction) -> None:
    if transaction.parent is None:
        db.info.pop('new_notifications', None)

@router.websocket('/ws')
async def websocket_endpoint(socket: WebSocket):
    if not trusted_origin(socket.headers.get('origin')):
        await socket.close(code=4403)
        return
    token = socket.cookies.get('session', '')
    user_id = await run_in_threadpool(session_user, token) if token else None
    if user_id is None:
        await socket.close(code=4401)
        return
    friends = await run_in_threadpool(friend_ids, user_id)
    await socket.accept()
    connection = Connection(socket, user_id, token)
    hub.add(connection)
    connection.enqueue({'type': 'ws:ready', 'payload': {'userId': user_id}})
    for friend_id in friends:
        if hub.connection_count(friend_id) > 0:
            connection.enqueue({'type': 'presence:update', 'payload': {'userId': friend_id, 'online': True}})
    if hub.connection_count(user_id) == 1:
        announce(user_id, friends, True)
    async def serve(worker) -> None:
        try:
            await worker(connection)
        except asyncio.TimeoutError:
            # Bound and shield the close handshake during task-group shutdown.
            with anyio.move_on_after(5, shield=True):
                try:
                    await socket.close(code=1001)
                except (RuntimeError, OSError):
                    pass
        except (WebSocketDisconnect, OSError, RuntimeError):
            pass
        finally:
            group.cancel_scope.cancel()

    try:
        # All connection tasks live inside the ASGI request's cancellation scope.
        # Returning/disconnecting one worker cancels and joins its siblings.
        async with anyio.create_task_group() as group:
            for worker in (writer, reader, watch_session):
                group.start_soon(serve, worker)
    except asyncio.CancelledError:
        # Client/ASGI shutdown is normal here; the group has drained all workers.
        pass
    finally:
        hub.remove(connection)
        if hub.connection_count(user_id) == 0:
            with anyio.CancelScope(shield=True):
                friends = await run_in_threadpool(friend_ids, user_id)
            announce(user_id, friends, False)
