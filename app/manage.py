import os
from io import BytesIO
import qrcode
from qrcode.image.svg import SvgPathImage
from fastapi import APIRouter, Depends, Request, HTTPException, Response
from pydantic import BaseModel, HttpUrl, field_validator

from app import streams
from app.cache import redis_client
from app.auth import get_current_user
from app.database import get_db
from app.models import DailyClick, URL
from app.schemas import URLCreate

router = APIRouter()


def public_base(request):
    return (os.getenv("PUBLIC_BASE_URL") or os.getenv("RENDER_EXTERNAL_URL") or str(request.base_url)).rstrip("/")


class Change(BaseModel):
    url: HttpUrl | None = None
    enabled: bool | None = None

    @field_validator("url")
    @classmethod
    def valid(cls, value):
        return URLCreate.validate_url(value) if value else None


def owned(short_code: str, request: Request, db=Depends(get_db), user=Depends(get_current_user)):
    query = db.query(URL).filter_by(user_id=user.id, short_code=short_code)
    if request.method == "PATCH" and os.getenv("CLICK_MODE") == "streams":
        query = query.with_for_update()
    record = query.first()
    if not record:
        raise HTTPException(404, "Short URL not found")
    return record


@router.patch("/api/urls/{short_code}")
def change(data: Change, record=Depends(owned), db=Depends(get_db)):
    if os.getenv("CLICK_MODE") == "streams":
        streams.invalidate(redis_client, record.short_code)
    if data.url is not None:
        record.original_url = str(data.url)
    if data.enabled is not None:
        record.enabled = data.enabled
    code = record.short_code
    db.commit()
    return {"short_code": code}


@router.get("/api/urls/{short_code}/qr")
def qr(request: Request, record=Depends(owned)):
    output = BytesIO()
    qrcode.make(public_base(request) + "/" + record.short_code, image_factory=SvgPathImage).save(output)
    return Response(output.getvalue(), media_type="image/svg+xml",
                    headers={"Content-Disposition": "attachment; filename=link.svg"})

from datetime import datetime, timezone, timedelta
from sqlalchemy import func, or_


from typing import Literal

LinkState = Literal["all", "active", "paused", "expired"]


def filter_state(query, state):
    if state == "paused":
        return query.filter(~URL.enabled)
    if state == "expired":
        return query.filter(URL.enabled, URL.expires_at <= func.now())
    if state == "active":
        return query.filter(URL.enabled, or_(URL.expires_at.is_(None), URL.expires_at > func.now()))
    return query


def matching(query, q):
    term = q.strip().lower()
    if not term:
        return query
    return query.filter(or_(
        func.lower(URL.short_code).contains(term, autoescape=True),
        func.lower(URL.original_url).contains(term, autoescape=True),
    ))


@router.get("/api/export.csv")
def export_clicks(state: LinkState = "all", q: str = "", days: int = 30, db=Depends(get_db), user=Depends(get_current_user)):
    if days not in (7, 14, 30):
        raise HTTPException(422, "Choose 7, 14 or 30 days")
    end = datetime.now(timezone.utc).date() + timedelta(days=1)
    start = end - timedelta(days=days)
    links = filter_state(matching(db.query(URL.id, URL.short_code).filter(URL.user_id == user.id), q), state).subquery()
    rows = db.query(links.c.short_code, DailyClick.click_date, DailyClick.clicks).outerjoin(
        DailyClick, (DailyClick.url_id == links.c.id) &
        (DailyClick.click_date >= start) & (DailyClick.click_date < end)
    ).order_by(links.c.short_code)
    from itertools import groupby
    from fastapi.responses import StreamingResponse

    def generate():
        yield "short_code,date_utc,clicks\r\n"
        for code, group in groupby(rows.yield_per(500), key=lambda row: row[0]):
            counts = {date: count for _, date, count in group}
            for i in range(days):
                date = start + timedelta(days=i)
                yield f"{code},{date},{counts.get(date, 0)}\r\n"

    return StreamingResponse(generate(), media_type="text/csv", headers={
        "Content-Disposition": f"attachment; filename=clicks-{days}d.csv",
        "Cache-Control": "no-store",
    })
