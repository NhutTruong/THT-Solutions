import asyncio
from typing import Dict, List
from fastapi import APIRouter, WebSocket, WebSocketDisconnect

class ConnectionManager:
    def __init__(self):
        # Maps user_id -> list of active connections
        self.active_connections: Dict[int, List[WebSocket]] = {}

    async def connect(self, websocket: WebSocket, user_id: int):
        await websocket.accept()
        if user_id not in self.active_connections:
            self.active_connections[user_id] = []
        self.active_connections[user_id].append(websocket)

    def disconnect(self, websocket: WebSocket, user_id: int):
        if user_id in self.active_connections:
            if websocket in self.active_connections[user_id]:
                self.active_connections[user_id].remove(websocket)
            if not self.active_connections[user_id]:
                del self.active_connections[user_id]

    async def send_personal_message(self, message: dict, user_id: int):
        if user_id in self.active_connections:
            for connection in list(self.active_connections[user_id]):
                try:
                    await connection.send_json(message)
                except Exception:
                    self.disconnect(connection, user_id)

    async def broadcast(self, message: dict):
        for user_id, connections in self.active_connections.items():
            for connection in list(connections):
                try:
                    await connection.send_json(message)
                except Exception:
                    self.disconnect(connection, user_id)

manager = ConnectionManager()
loop_tracker: list[asyncio.AbstractEventLoop] = []

def send_ws_sync(user_id: int, message: dict):
    if loop_tracker:
        loop = loop_tracker[0]
        asyncio.run_coroutine_threadsafe(manager.send_personal_message(message, user_id), loop)

router = APIRouter(prefix="/ws", tags=["Websocket"])

@router.websocket("/{user_id}")
async def websocket_endpoint(websocket: WebSocket, user_id: int):
    # Store the main running loop globally on first connect if not already
    if not loop_tracker:
        try:
            loop_tracker.append(asyncio.get_running_loop())
        except Exception:
            pass

    await manager.connect(websocket, user_id)
    try:
        while True:
            # Keep alive mechanism or client input
            data = await websocket.receive_text()
            # We can respond to ping if needed
            if data == "ping":
                await websocket.send_text("pong")
    except WebSocketDisconnect:
        manager.disconnect(websocket, user_id)
