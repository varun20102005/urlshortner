
from datetime import datetime, timezone, timedelta
from uuid import uuid4
from pathlib import Path
from sqlalchemy.exc import IntegrityError
from fastapi import Query

from fastapi import FastAPI, Depends, Request, HTTPException, status
from fastapi.staticfiles import StaticFiles
from fastapi.responses import FileResponse, RedirectResponse
from fastapi.security import OAuth2PasswordRequestForm

from sqlalchemy.orm import Session
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy import select, text, func

from app.database import get_db
from app.models import URL, DailyClick, User
from app.schemas import (
    URLCreate,
    URLResponse,
    URLDetailResponse,
    URLAnalyticsResponse,
    URLDashboardItem,
    AdvancedAnalyticsResponse,
    DailyClickItem,
    UserCreate,
    UserResponse,
    TokenResponse,
)
from app.utils import encode_base62
from app.cache import redis_client
from app.logger import logger
from app.rate_limit import check_rate_limit
from app.auth import (
    hash_password,
    verify_password,
    create_access_token,
    get_current_user,
)

app = FastAPI(
    title="vkurl API",
    description="URL shortener with analytics and rate limiting.",
    version="2.0.0"
)

STATIC_DIR = Path(__file__).parent / "static"

from app.manage import router, matching, public_base, LinkState, filter_state
from fastapi import Response
from app.google_login import google_router
from app.schemas import normalize_email
app.include_router(google_router)
app.include_router(router)
app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")


# -------------------------
# DASHBOARD
# -------------------------

@app.get("/favicon.ico", include_in_schema=False)
def favicon():
    return FileResponse(STATIC_DIR / "favicon.svg", media_type="image/svg+xml")


@app.get("/dashboard", include_in_schema=False)
def dashboard():
    return FileResponse(STATIC_DIR / "dashboard.html")


# -------------------------
# AUTHENTICATION
# -------------------------

@app.post(
    "/api/auth/register",
    response_model=UserResponse,
    status_code=201
)
def register_user(
    request: Request,
    data: UserCreate,
    db: Session = Depends(get_db)
):
    if not check_rate_limit(f"auth:register_user:{request.client.host if request.client else 'unknown'}", 15, 60):
        raise HTTPException(429, "Try again later", headers={"Retry-After": "60"})


    existing_user = db.query(User).filter(
        User.email == data.email
    ).first()

    if existing_user:
        raise HTTPException(
            status_code=409,
            detail="Email already registered"
        )

    user = User(
        email=data.email,
        hashed_password=hash_password(data.password)
    )

    db.add(user)

    try:
        db.commit()
        db.refresh(user)

    except IntegrityError:
        db.rollback()
        raise HTTPException(409, "Email already registered")
    except SQLAlchemyError:
        db.rollback()
        logger.exception("DATABASE ERROR | Registration failed")

        raise HTTPException(
            status_code=500,
            detail="Registration failed"
        )

    return user


@app.post(
    "/api/auth/login",
    response_model=TokenResponse
)
def login_user(
    request: Request,
    form_data: OAuth2PasswordRequestForm = Depends(),
    db: Session = Depends(get_db)
):
    if not check_rate_limit(f"auth:login_user:{request.client.host if request.client else 'unknown'}", 15, 60):
        raise HTTPException(429, "Try again later", headers={"Retry-After": "60"})


    try:
        email = normalize_email(form_data.username)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc

    user = db.query(User).filter(
        User.email == email
    ).first()

    if (
        user is None
        or not user.hashed_password
        or not verify_password(
            form_data.password,
            user.hashed_password
        )
    ):
        raise HTTPException(
            status_code=401,
            detail="Incorrect email or password",
            headers={"WWW-Authenticate": "Bearer"}
        )

    return TokenResponse(
        access_token=create_access_token(user.id),
        token_type="bearer"
    )


@app.get(
    "/api/auth/me",
    response_model=UserResponse
)
def get_me(
    current_user: User = Depends(get_current_user)
):
    return current_user


# -------------------------
# BASIC HEALTH CHECK
# -------------------------

@app.head("/", include_in_schema=False)
@app.get("/")
def home(request: Request):
    if "text/html" in request.headers.get("accept", ""):
        return RedirectResponse("/dashboard", status_code=302)
    return {
        "message": "vkurl API is running"
    }


# -------------------------
# INFRASTRUCTURE HEALTH
# -------------------------

@app.head("/health", include_in_schema=False)
@app.get("/health")
def health_check(
    db: Session = Depends(get_db)
):

    checks = {
        "api": "ok",
        "database": "unknown",
        "redis": "unknown"
    }

    try:
        db.execute(text("SELECT 1"))
        checks["database"] = "ok"

    except SQLAlchemyError:
        checks["database"] = "unavailable"
        logger.exception("HEALTH CHECK | DATABASE FAILURE")

    try:
        redis_client.ping()
        checks["redis"] = "ok"

    except Exception:
        checks["redis"] = "unavailable"
        logger.exception("HEALTH CHECK | REDIS FAILURE")

    healthy = (
        checks["database"] == "ok"
        and checks["redis"] == "ok"
    )

    if not healthy:
        raise HTTPException(
            status_code=503,
            detail=checks
        )

    return {
        "status": "healthy",
        "checks": checks
    }


# -------------------------
# LIST URLS
# -------------------------

@app.get(
    "/api/urls",
    response_model=list[URLDashboardItem]
)
def list_urls(
    response: Response,
    q: str = "",
    state: LinkState = "all",
    cursor: int | None = Query(None, gt=0, le=2**63 - 1),
    offset: int = Query(0, ge=0),
    limit: int = Query(25, ge=1, le=100),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):

    if cursor is not None and offset:
        raise HTTPException(422, "Use a cursor or an offset, not both")

    account = db.query(URL).filter(URL.user_id == current_user.id)
    searched = matching(account, q)
    count, clicks, paused, expired = searched.with_entities(
        func.count(URL.id), func.sum(URL.click_count),
        func.count(URL.id).filter(~URL.enabled),
        func.count(URL.id).filter(URL.enabled, URL.expires_at <= func.now()),
    ).one()
    total = count
    if q.strip():
        total, clicks = account.with_entities(func.count(URL.id), func.sum(URL.click_count)).one()
    counts = {"all": count, "active": count - paused - expired, "paused": paused, "expired": expired}
    for key, value in counts.items():
        response.headers["X-Count-" + key] = str(value)
    results = filter_state(searched, state)
    response.headers["X-Account-Links"] = str(total)
    response.headers["X-Account-Clicks"] = str(clicks or 0)
    response.headers["X-Matching-Links"] = str(counts[state])
    if cursor is not None:
        results = results.filter(URL.id < cursor)
    results = results.order_by(URL.id.desc())
    if offset:  # Compatibility with existing clients.
        results = results.offset(offset)
    records = results.limit(limit + 1).all()
    if len(records) > limit:
        records.pop()
        response.headers["X-Next-Cursor"] = str(records[-1].id)

    start = datetime.now(timezone.utc).date() - timedelta(days=6)
    week = {url.id: [0] * 7 for url in records}
    if records:
        rows = db.query(DailyClick).filter(
            DailyClick.url_id.in_(list(week)),
            DailyClick.click_date.between(start, start + timedelta(days=6)),
        )
        for row in rows:
            week[row.url_id][(row.click_date - start).days] = row.clicks

    return [
        URLDashboardItem(enabled=url.enabled, week=week[url.id],
            short_code=url.short_code,
            original_url=url.original_url,
            total_clicks=url.click_count,
            created_at=url.created_at,
            expires_at=url.expires_at
        )
        for url in records
    ]


# -------------------------
# CREATE SHORT URL
# -------------------------

@app.post(
    "/api/shorten",
    response_model=URLResponse,
    status_code=status.HTTP_201_CREATED
)
def shorten_url(
    data: URLCreate,
    request: Request,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):

    if data.alias and data.alias.lower() in {"docs","redoc","dashboard","health","static","api"}:
        raise HTTPException(409, "Reserved alias")
    client_ip = request.client.host if request.client else "unknown"

    rate_limit_key = f"rate_limit:shorten:{client_ip}"

    if not check_rate_limit(
        rate_limit_key,
        limit=5,
        window=60
    ):
        logger.warning(
            "RATE LIMIT EXCEEDED | client=%s",
            client_ip
        )

        raise HTTPException(
            status_code=429,
            detail="Too many URL creation requests. Please try again later."
        )

    try:

        new_url = URL(
            short_code="p" + uuid4().hex[:19],
            original_url=str(data.url),
            expires_at=data.expires_at,
            user_id=current_user.id
        )

        db.add(new_url)
        db.flush()

        code = encode_base62(new_url.id)
        # Preserve the Base62 default while avoiding previously claimed aliases.
        if code in {"docs","redoc","dashboard","health","static","api"} or db.query(URL.id).filter_by(short_code=code).first():
            code = "_" + code
        new_url.short_code = data.alias or code

        db.commit()
        db.refresh(new_url)

        short_url = (
            f"{public_base(request)}/"
            f"{new_url.short_code}"
        )

        logger.info(
            "URL CREATED | short_code=%s",
            new_url.short_code
        )

        return URLResponse(
            short_code=new_url.short_code,
            short_url=short_url
        )

    except IntegrityError:
        db.rollback()
        raise HTTPException(409, "Code unavailable, retry or choose another alias")
    except SQLAlchemyError:
        db.rollback()

        logger.exception(
            "DATABASE ERROR | URL creation failed"
        )

        raise HTTPException(
            status_code=500,
            detail="Database operation failed"
        )


# -------------------------
# REDIRECT WITH CLICK TRACKING
# -------------------------

# The event trigger updates the UTC daily total in the same transaction.
RECORD_REDIRECT = text("""
    WITH clicked AS (
        UPDATE urls
        SET click_count = click_count + 1
        WHERE short_code = :code AND enabled
          AND (expires_at IS NULL OR expires_at > clock_timestamp())
        RETURNING id, original_url
    ), logged AS (
        INSERT INTO click_events (url_id, clicked_at)
        SELECT id, clock_timestamp() AT TIME ZONE 'UTC' FROM clicked
    )
    SELECT original_url FROM clicked
""")


@app.get("/{short_code}")
def redirect_url(short_code: str, db: Session = Depends(get_db)):
    with db.begin():
        destination = db.scalar(RECORD_REDIRECT, {"code": short_code})
        if destination is None:
            enabled = db.scalar(select(URL.enabled).where(URL.short_code == short_code))
            if not enabled:
                raise HTTPException(404, "Short URL not found")
            raise HTTPException(410, "This short URL has expired")

    return RedirectResponse(destination, status_code=302)


# URL DETAILS
# -------------------------

@app.get(
    "/api/urls/{short_code}",
    response_model=URLDetailResponse
)
def get_url_details(
    short_code: str,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):

    record = db.query(URL).filter(
        URL.short_code == short_code,
        URL.user_id == current_user.id
    ).first()

    if record is None:
        raise HTTPException(
            status_code=404,
            detail="Short URL not found"
        )

    return URLDetailResponse(
        short_code=record.short_code,
        original_url=record.original_url,
        created_at=record.created_at
    )


# -------------------------
# BASIC ANALYTICS
# -------------------------

@app.get(
    "/api/analytics/{short_code}",
    response_model=URLAnalyticsResponse
)
def get_url_analytics(
    short_code: str,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):

    record = db.query(URL).filter(
        URL.short_code == short_code,
        URL.user_id == current_user.id
    ).first()

    if record is None:
        raise HTTPException(
            status_code=404,
            detail="Short URL not found"
        )

    return URLAnalyticsResponse(
        short_code=record.short_code,
        original_url=record.original_url,
        total_clicks=record.click_count,
        created_at=record.created_at
    )


# -------------------------
# ADVANCED ANALYTICS
# -------------------------

@app.get(
    "/api/analytics/{short_code}/advanced",
    response_model=AdvancedAnalyticsResponse
)
def get_advanced_analytics(
    short_code: str,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):

    record = db.query(URL).filter(
        URL.short_code == short_code,
        URL.user_id == current_user.id
    ).first()

    if record is None:
        raise HTTPException(
            status_code=404,
            detail="Short URL not found"
        )

    today = datetime.now(timezone.utc).date()

    start_date = today - timedelta(days=29)

    click_rows = db.query(DailyClick.click_date, DailyClick.clicks).filter(
        DailyClick.url_id == record.id,
        DailyClick.click_date.between(start_date, today),
    )
    clicks_by_date = dict(click_rows.all())

    daily_clicks = []

    for i in range(30):

        date_value = start_date + timedelta(days=i)

        daily_clicks.append(
            DailyClickItem(
                date=date_value.isoformat(),
                clicks=clicks_by_date.get(date_value, 0)
            )
        )

    return AdvancedAnalyticsResponse(
        short_code=record.short_code,
        original_url=record.original_url,
        total_clicks=record.click_count,
        created_at=record.created_at,
        expires_at=record.expires_at,
        daily_clicks=daily_clicks
    )


# -------------------------
# DELETE URL
# -------------------------

@app.delete("/api/urls/{short_code}")
def delete_url(
    short_code: str,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):

    record = db.query(URL).filter(
        URL.short_code == short_code,
        URL.user_id == current_user.id
    ).first()

    if record is None:
        raise HTTPException(
            status_code=404,
            detail="Short URL not found"
        )

    db.delete(record)
    db.commit()

    logger.info(
        "URL DELETED | short_code=%s",
        short_code
    )

    return {
        "message": "URL deleted successfully",
        "short_code": short_code
    }
