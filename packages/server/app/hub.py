import asyncio

from fastapi import WebSocket

class Hub:
    def __init__(self) -> None:
        self.connections: dict[int, dict[WebSocket, asyncio.AbstractEventLoop]] = {}
    
    def add(self, user_id: int, websocket: WebSocket) -> None:
        sockets = self.connections.setdefault(user_id, {})
        sockets[websocket] = asyncio.get_running_loop()
    
    def remove(self, user_id: int, websocket: WebSocket) -> None:
        sockets = self.connections.get(user_id, {})
        sockets.pop(websocket, None)
        if not sockets:
            self.connections.pop(user_id, None)
        

    def send(self, user_id: int, frame: dict) -> None:
        for websocket, loop in list(self.connections.get(user_id, {}).items()):
            asyncio.run_coroutine_threadsafe(websocket.send_json(frame), loop)

hub = Hub()