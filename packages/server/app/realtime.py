import json

from fastapi import APIRouter, HTTPException, WebSocket, WebSocketDisconnect

from app.auth import COOKIE_NAME, DbSession, get_current_user, require_trusted_origin
from app.hub import hub

router = APIRouter()

def error(code: str, message: str) -> dict:
    return({"type": "ws:error", "payload": {"code": code, "message": message}})

@router.websocket("/ws")
async def websocket_endpoint(websocket: WebSocket, db: DbSession) -> None:
    try:
        require_trusted_origin(websocket)
        user = get_current_user(db, websocket.cookies.get(COOKIE_NAME))
    except HTTPException:
        await websocket.close(code=1008)
        return
    user_id = user.id
    db.rollback()
    await websocket.accept()
    hub.add(user_id, websocket)
    try:
        while True:
            text = await websocket.receive_text()
            try:
                frame = json.loads(text)
            except json.JSONDecodeError:
                frame = None
            if not isinstance(frame, dict):
                await websocket.send_json(error("INVALID_FRAME", "Frames must be JSON objects."))
                continue
            kind = frame.get("type")
            if kind == "ping":
                await websocket.send_json({"type": "pong"})
            else:
                await websocket.send_json(error("UNKnOWN_TYPE", f"Unknown frame type: {kind}"))
    except WebSocketDisconnect:
        pass
    finally:
        hub.remove(user_id, websocket)

            