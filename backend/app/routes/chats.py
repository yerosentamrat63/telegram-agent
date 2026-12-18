"""Dialog & folder discovery endpoints for the Mini App picker."""

from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Request

from app.auth import require_owner
from app.tg_source import list_dialogs, list_folders

router = APIRouter(prefix="/api", tags=["chats"], dependencies=[Depends(require_owner)])


@router.get("/chats")
async def get_chats(
    request: Request,
    q: Optional[str] = None,
    unread_only: bool = False,
    chat_type: Optional[str] = None,
    limit: int = 80,
):
    user_client = getattr(request.app.state, "user_client", None)
    if user_client is None:
        raise HTTPException(status_code=503, detail="Telegram user client is not connected yet")

    chats = await list_dialogs(
        user_client,
        unread_only=unread_only,
        query=q,
        chat_type=chat_type,
        limit=limit,
    )
    return {
        "chats": [
            {
                "id": c.id,
                "name": c.name,
                "chat_type": c.chat_type,
                "unread": c.unread or 0,
                "username": c.username,
            }
            for c in chats
        ]
    }


@router.get("/folders")
async def get_folders(request: Request):
    user_client = getattr(request.app.state, "user_client", None)
    if user_client is None:
        raise HTTPException(status_code=503, detail="Telegram user client is not connected yet")

    folders = await list_folders(user_client)
    return {
        "folders": [
            {"id": f.id, "title": f.title, "chat_ids": f.include_peer_ids} for f in folders
        ]
    }
