"""Genie web app: serves the page and streams the agent's steps."""
import json
import os
import queue
import threading

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import FileResponse, StreamingResponse
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import BaseModel, Field

import genie

# The web agent reaches the MCP server the same way any other client does.
genie.SERVER = f"http://127.0.0.1:{os.getenv('PORT', '8000')}"

router = APIRouter()
bearer = HTTPBearer()
sessions = {}  # token -> (agent, lock); chat memory resets when the server restarts


class TracedMCP(genie.MCP):
    """Same MCP client, but reports every tool call to the page."""
    events = None

    def call(self, name, args):
        if self.events:
            self.events.put({"type": "tool", "name": name, "args": args})
        result = super().call(name, args)
        if self.events and "error" in result:
            self.events.put({"type": "tool_error", "text": result["error"]})
        return result


class Message(BaseModel):
    message: str = Field(min_length=1, max_length=1000)


def session_for(token):
    if token not in sessions:
        try:
            mcp = TracedMCP(token)  # fails if the token is wrong
        except Exception:
            raise HTTPException(401, "Please log in again")
        key = os.getenv("GEMINI_API_KEY") or genie.env_key()
        sessions[token] = (genie.Genie(mcp, key), threading.Lock())
    return sessions[token]


@router.get("/")
@router.get("/signup")
def page():
    return FileResponse(os.path.join(os.path.dirname(__file__), "index.html"))


@router.post("/genie/chat")
def chat(data: Message, cred: HTTPAuthorizationCredentials = Depends(bearer)):
    agent, lock = session_for(cred.credentials)

    def stream():
        events = queue.Queue()

        def work():
            with lock:  # one message at a time for each user
                agent.mcp.events = events
                try:
                    events.put({"type": "reply", "text": agent.chat(data.message)})
                except Exception as error:
                    print("Genie error:", error)
                    agent.history, agent.pending = [], None
                    text = "The free AI limit is used up. Please try later." if "429" in str(error) else "Something went wrong. Please try again."
                    events.put({"type": "reply", "text": text})
                finally:
                    events.put(None)

        threading.Thread(target=work, daemon=True).start()
        while (event := events.get()) is not None:
            yield json.dumps(event) + "\n"  # one JSON object per line

    return StreamingResponse(stream(), media_type="application/x-ndjson")