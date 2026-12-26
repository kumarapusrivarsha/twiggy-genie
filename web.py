"""Genie web app: serves the page and streams the agent's steps."""
import asyncio
import json
import os
import queue
import threading

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import FileResponse, StreamingResponse
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

import genie
import orders
from models import engine
from search import current_user
from users import User

# The web agent reaches the MCP server the same way any other client does.
genie.SERVER = f"http://127.0.0.1:{os.getenv('PORT', '8000')}"

router = APIRouter()
bearer = HTTPBearer()
sessions = {}  # token -> (agent, lock); chat memory resets when the server restarts


class TracedMCP(genie.MCP):
    """Same MCP client, but reports tool status and successful orders to the page."""
    events = None

    def __init__(self, token):
        super().__init__(token)
        self.trace_count = 0

    def call(self, name, args):
        self.trace_count += 1
        call_id = self.trace_count
        if self.events:
            self.events.put({"type": "tool_start", "call_id": call_id,
                             "name": name, "args": args})
        try:
            result = super().call(name, args)
        except Exception as error:
            if self.events:
                self.events.put({"type": "tool_end", "call_id": call_id,
                                 "status": "failed", "error": str(error)})
            raise
        if self.events:
            self.events.put({
                "type": "tool_end",
                "call_id": call_id,
                "status": "failed" if "error" in result else "completed",
                "error": result.get("error"),
            })
        if self.events and name == "place_order" and "error" not in result:
            self.events.put({"type": "order_placed", "order_id": result["order_id"]})
        return result


class Message(BaseModel):
    message: str = Field(min_length=1, max_length=1000)


class TrackRequest(BaseModel):
    order_id: int = Field(gt=0)


def session_for(token):
    if token not in sessions:
        try:
            key = genie.env_key()
        except RuntimeError as error:
            raise HTTPException(503, str(error)) from error
        try:
            mcp = TracedMCP(token)  # fails if the token is wrong
        except Exception:
            raise HTTPException(401, "Please log in again")
        sessions[token] = (genie.Genie(mcp, key), threading.Lock())
    return sessions[token]


@router.get("/")
@router.get("/signup")
def page():
    return FileResponse(os.path.join(os.path.dirname(__file__), "index.html"))


@router.post("/genie/chat")
def chat(data: Message, cred: HTTPAuthorizationCredentials = Depends(bearer),
         _user: User = Depends(current_user)):
    agent, lock = session_for(cred.credentials)

    def stream():
        events = queue.Queue()

        def work():
            with lock:  # one message at a time for each user
                agent.mcp.events = events
                agent.on_reply_delta = lambda text: events.put(
                    {"type": "reply_delta", "text": text})
                try:
                    events.put({"type": "reply", "text": agent.chat(data.message)})
                except Exception as error:
                    print("Genie error:", error)
                    agent.history, agent.pending = [], None
                    text = "The free AI limit is used up. Please try later." if "429" in str(error) else "Something went wrong. Please try again."
                    events.put({"type": "reply", "text": text})
                finally:
                    agent.on_reply_delta = None
                    events.put(None)

        threading.Thread(target=work, daemon=True).start()
        while (event := events.get()) is not None:
            yield json.dumps(event) + "\n"  # one JSON object per line

    return StreamingResponse(stream(), media_type="application/x-ndjson")


@router.post("/genie/order-events")
async def order_events(
    data: TrackRequest,
    user: User = Depends(current_user),
):
    try:
        with Session(engine) as db:
            orders.track_order(db, user, data.order_id)
    except ValueError as error:
        raise HTTPException(404, str(error)) from error

    async def stream():
        last_status = None
        deadline = asyncio.get_running_loop().time() + 210
        while asyncio.get_running_loop().time() < deadline:
            with Session(engine) as db:
                status = orders.track_order(db, user, data.order_id)
            if status["status"] != last_status:
                yield "data: " + json.dumps({"type": "order_status", **status}) + "\n\n"
                last_status = status["status"]
            if status["status"] in ("DELIVERED", "CANCELLED"):
                return
            await asyncio.sleep(5)

    return StreamingResponse(stream(), media_type="text/event-stream")