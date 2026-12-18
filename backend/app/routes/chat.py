"""Chat streaming (SSE) and local thread history endpoints."""

import asyncio
import json
import logging
from typing import Any, Optional

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field

from app.agent import maybe_compact_thread, run_agent_stream
from app.auth import require_owner
from app.db import DatabaseProtocol

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api", tags=["chat"], dependencies=[Depends(require_owner)])


class ChatRequest(BaseModel):
    message: str = Field(..., min_length=1, max_length=4000)
    thread_id: Optional[str] = None
    timezone: Optional[str] = None


def _sse(event: str, data: dict[str, Any]) -> str:
    return f"event: {event}\ndata: {json.dumps(data)}\n\n"


def _derive_title(text: str) -> str:
    clean = " ".join(text.split())
    return clean[:45] + ("…" if len(clean) > 45 else "")


@router.get("/threads")
async def list_threads(request: Request, limit: int = 50):
    db: DatabaseProtocol = request.app.state.db
    return {"threads": await db.list_threads(limit=max(1, min(limit, 100)))}


@router.get("/threads/{thread_id}")
async def get_thread(thread_id: str, request: Request):
    db: DatabaseProtocol = request.app.state.db
    thread = await db.get_thread(thread_id)
    if thread is None:
        raise HTTPException(status_code=404, detail="Thread not found")
    return thread


@router.delete("/threads/{thread_id}")
async def delete_thread(thread_id: str, request: Request):
    db: DatabaseProtocol = request.app.state.db
    deleted = await db.delete_thread(thread_id)
    if not deleted:
        raise HTTPException(status_code=404, detail="Thread not found")
    return {"deleted": True}


@router.post("/chat")
async def chat_stream(payload: ChatRequest, request: Request):
    db: DatabaseProtocol = request.app.state.db
    user_client = getattr(request.app.state, "user_client", None)
    if user_client is None:
        raise HTTPException(status_code=503, detail="Telegram user client is not connected yet")

    history: list[dict[str, Any]] = []
    summary = ""
    if payload.thread_id:
        thread = await db.get_thread(payload.thread_id)
        if thread is None:
            raise HTTPException(status_code=404, detail="Thread not found")
        stored_summary = await db.get_thread_summary(thread["id"])
        if stored_summary:
            summary = str(stored_summary.get("summary") or "")
            upto = int(stored_summary.get("upto_message_id") or 0)
            history = [m for m in thread["messages"] if int(m["id"]) > upto]
        else:
            history = thread["messages"]
    else:
        thread = await db.create_thread(title=_derive_title(payload.message), source="chat")

    await db.add_message(thread["id"], "user", payload.message)
    groq_client = getattr(request.app.state, "groq_client", None)

    async def event_generator():
        yield _sse("thread", {"thread": thread})
        partial_tokens: list[str] = []
        tool_events_done: list[dict[str, Any]] = []
        try:
            async for event in run_agent_stream(
                user_client=user_client,
                db=db,
                user_message=payload.message,
                history=history,
                user_timezone=payload.timezone,
                groq_client=groq_client,
                summary=summary,
            ):
                if event["event"] == "done":
                    content = event["data"]["content"]
                    tool_events = event["data"]["tool_events"]
                    saved = await db.add_message(
                        thread["id"], "assistant", content, tool_events=tool_events
                    )
                    asyncio.create_task(
                        maybe_compact_thread(db, thread["id"], groq_client=groq_client)
                    )
                    yield _sse(
                        "done",
                        {
                            "thread_id": thread["id"],
                            "message": saved,
                            "content": content,
                            "tool_events": tool_events,
                        },
                    )
                else:
                    if event["event"] == "token":
                        partial_tokens.append(str(event["data"].get("text", "")))
                    elif event["event"] == "tool_done":
                        tool_events_done.append(event["data"])
                    yield _sse(event["event"], event["data"])
        except (asyncio.CancelledError, GeneratorExit):
            content = "".join(partial_tokens).strip()
            if content:
                try:
                    await asyncio.shield(
                        db.add_message(
                            thread["id"], "assistant", content, tool_events=tool_events_done
                        )
                    )
                except Exception:
                    logger.exception("Failed to save partial assistant message")
            raise
        except Exception as exc:
            logger.exception("Error during chat SSE stream")
            yield _sse("error", {"message": str(exc)})

    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )
