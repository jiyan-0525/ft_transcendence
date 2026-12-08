"""Single-process WebSocket transport; domain code persists and authorizes events."""
import asyncio
import anyio
from dataclasses import dataclass, field
from datetime import UTC, datetime
from hashlib import sha256
import json
from typing import Any

from fastapi import APIRouter, WebSocket, WebSocketDisconnect
from sqlalchemy import select
from starlette.concurrency import run_in_threadpool

from app.config import settings
from app.database import SessionLocal
from app.models import AuthSession, User

router = APIRouter()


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
        else:
            # No arbitrary user subscriptions or client-controlled recipient IDs.
            connection.enqueue({'type': 'ws:error', 'payload': {'code': 'UNSUPPORTED_EVENT', 'message': 'This event is not implemented.'}})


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
    await socket.accept()
    connection = Connection(socket, user_id, token)
    hub.add(connection)
    connection.enqueue({'type': 'ws:ready', 'payload': {'userId': user_id}})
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
