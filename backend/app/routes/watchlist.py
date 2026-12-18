"""Watchlist endpoints for default 'what did I miss?' briefings."""

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel

from app.auth import require_owner
from app.db import DatabaseProtocol

router = APIRouter(prefix="/api", tags=["watchlist"], dependencies=[Depends(require_owner)])


class WatchlistItemIn(BaseModel):
    chat_id: int
    chat_title: str
    chat_type: str = "channel"


class WatchlistReplaceIn(BaseModel):
    items: list[WatchlistItemIn]


@router.get("/watchlist")
async def get_watchlist(request: Request):
    db: DatabaseProtocol = request.app.state.db
    return {"watchlist": await db.list_watchlist()}


@router.put("/watchlist")
async def replace_watchlist(payload: WatchlistReplaceIn, request: Request):
    db: DatabaseProtocol = request.app.state.db
    saved = await db.set_watchlist([item.model_dump() for item in payload.items])
    return {"watchlist": saved}


@router.post("/watchlist")
async def add_watchlist_item(payload: WatchlistItemIn, request: Request):
    db: DatabaseProtocol = request.app.state.db
    await db.add_watchlist_item(payload.chat_id, payload.chat_title, payload.chat_type)
    return {"watchlist": await db.list_watchlist()}


@router.delete("/watchlist/{chat_id}")
async def delete_watchlist_item(chat_id: int, request: Request):
    db: DatabaseProtocol = request.app.state.db
    removed = await db.remove_watchlist_item(chat_id)
    return {"removed": removed, "watchlist": await db.list_watchlist()}
