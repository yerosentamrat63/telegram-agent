"""CRUD and manual trigger endpoints for user-configured digest schedules."""

import re
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field, field_validator

from app.auth import require_owner
from app.db import DatabaseProtocol
from app.scheduler import execute_schedule

router = APIRouter(prefix="/api", tags=["schedules"], dependencies=[Depends(require_owner)])

_TIME_RE = re.compile(r"^(?:[01]?\d|2[0-3]):[0-5]\d$")


class ScheduleCreateIn(BaseModel):
    name: str = Field(..., min_length=1, max_length=120)
    time_hhmm: str
    days_of_week: str = "daily"
    timezone: str = "UTC"
    prompt: str = Field(default="Summarize what I missed.", min_length=1, max_length=1000)
    chat_ids: list[int] = Field(default_factory=list)
    enabled: bool = True

    @field_validator("time_hhmm")
    @classmethod
    def validate_time(cls, value: str) -> str:
        cleaned = value.strip()
        if not _TIME_RE.match(cleaned):
            raise ValueError("time_hhmm must be 24-hour HH:MM")
        hh, mm = cleaned.split(":")
        return f"{int(hh):02d}:{int(mm):02d}"


class SchedulePatchIn(BaseModel):
    name: Optional[str] = Field(default=None, min_length=1, max_length=120)
    time_hhmm: Optional[str] = None
    days_of_week: Optional[str] = None
    timezone: Optional[str] = None
    prompt: Optional[str] = Field(default=None, min_length=1, max_length=1000)
    chat_ids: Optional[list[int]] = None
    enabled: Optional[bool] = None

    @field_validator("time_hhmm")
    @classmethod
    def validate_time(cls, value: Optional[str]) -> Optional[str]:
        if value is None:
            return None
        cleaned = value.strip()
        if not _TIME_RE.match(cleaned):
            raise ValueError("time_hhmm must be 24-hour HH:MM")
        hh, mm = cleaned.split(":")
        return f"{int(hh):02d}:{int(mm):02d}"


@router.get("/schedules")
async def list_schedules(request: Request):
    db: DatabaseProtocol = request.app.state.db
    return {"schedules": await db.list_schedules()}


@router.post("/schedules")
async def create_schedule(payload: ScheduleCreateIn, request: Request):
    db: DatabaseProtocol = request.app.state.db
    schedule = await db.upsert_schedule(
        name=payload.name,
        time_hhmm=payload.time_hhmm,
        days_of_week=payload.days_of_week.lower(),
        timezone_name=payload.timezone,
        prompt=payload.prompt,
        chat_ids=payload.chat_ids,
        enabled=payload.enabled,
    )
    return {"schedule": schedule}


@router.patch("/schedules/{schedule_id}")
async def update_schedule(schedule_id: str, payload: SchedulePatchIn, request: Request):
    db: DatabaseProtocol = request.app.state.db
    existing = await db.get_schedule(schedule_id)
    if existing is None:
        raise HTTPException(status_code=404, detail="Schedule not found")

    updated = await db.upsert_schedule(
        name=payload.name if payload.name is not None else existing["name"],
        time_hhmm=payload.time_hhmm if payload.time_hhmm is not None else existing["time_hhmm"],
        days_of_week=(
            payload.days_of_week.lower()
            if payload.days_of_week is not None
            else existing["days_of_week"]
        ),
        timezone_name=payload.timezone if payload.timezone is not None else existing["timezone"],
        prompt=payload.prompt if payload.prompt is not None else existing["prompt"],
        chat_ids=payload.chat_ids if payload.chat_ids is not None else existing["chat_ids"],
        enabled=payload.enabled if payload.enabled is not None else existing["enabled"],
        schedule_id=schedule_id,
    )
    return {"schedule": updated}


@router.delete("/schedules/{schedule_id}")
async def delete_schedule(schedule_id: str, request: Request):
    db: DatabaseProtocol = request.app.state.db
    deleted = await db.delete_schedule(schedule_id)
    if not deleted:
        raise HTTPException(status_code=404, detail="Schedule not found")
    return {"deleted": True}


@router.post("/schedules/{schedule_id}/run")
async def run_schedule_now(schedule_id: str, request: Request):
    db: DatabaseProtocol = request.app.state.db
    schedule = await db.get_schedule(schedule_id)
    if schedule is None:
        raise HTTPException(status_code=404, detail="Schedule not found")

    user_client = getattr(request.app.state, "user_client", None)
    if user_client is None:
        raise HTTPException(status_code=503, detail="Telegram user client is not connected yet")

    bot = getattr(request.app.state, "bot", None)
    groq_client = getattr(request.app.state, "groq_client", None)
    result = await execute_schedule(schedule, db, user_client, bot=bot, groq_client=groq_client)
    return result
