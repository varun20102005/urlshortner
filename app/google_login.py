"""Sign in with Google via the GIS popup. No Google client secret required."""
import os
import secrets
from fastapi import APIRouter, Depends, HTTPException, Request, Response
from google.auth.exceptions import GoogleAuthError, TransportError
from google.auth.transport.requests import Request as GoogleRequest
from google.oauth2 import id_token
from pydantic import BaseModel, Field
from sqlalchemy.exc import IntegrityError
from app.auth import require_dashboard, set_session, create_access_token, verify_password
from app.database import get_db
from app.models import User
from app.rate_limit import check_rate_limit
from app.schemas import TokenResponse, normalize_email

google_router = APIRouter(prefix="/api/auth/google", tags=["Google"])
CLIENT_ID = os.getenv("GOOGLE_CLIENT_ID", "747168818149-vbc94rk1jqllcdtfajhfk1skpb0hdoj6.apps.googleusercontent.com")
COOKIE = "vkurl_google_nonce"


class GoogleLogin(BaseModel):
    credential: str = Field(min_length=1, max_length=8192)
    password: str | None = None


@google_router.get("/config")
def configuration(request: Request, response: Response):
    response.headers["Cache-Control"] = "no-store"
    if not CLIENT_ID or (request.url.hostname != "vkurl.onrender.com" and not os.getenv("GOOGLE_CLIENT_ID")):
        return {"client_id": None}
    nonce = secrets.token_urlsafe(32)
    response.set_cookie(COOKIE, nonce, httponly=True, secure=request.url.hostname not in
                        ("localhost", "127.0.0.1"), samesite="strict", max_age=900, path="/api/auth/google")
    return {"client_id": CLIENT_ID, "nonce": nonce}


@google_router.post("", response_model=TokenResponse)
def google_login(data: GoogleLogin, request: Request, response: Response, db=Depends(get_db)):
    ip = request.client.host if request.client else "unknown"
    if not check_rate_limit(f"auth:google:{ip}", 15, 60):
        raise HTTPException(429, "Try again later.", headers={"Retry-After": "60"})
    nonce = request.cookies.get(COOKIE)
    if not CLIENT_ID or not nonce:
        raise HTTPException(401, "Refresh the page to sign in with Google.")
    try:
        claims = id_token.verify_oauth2_token(data.credential, GoogleRequest(), CLIENT_ID)
        subject = claims.get("sub")
        if (not isinstance(subject, str) or not subject or len(subject) > 255
                or claims.get("email_verified") is not True
                or not isinstance(claims.get("email"), str)
                or not secrets.compare_digest(nonce, claims.get("nonce", ""))):
            raise ValueError()
        email = normalize_email(claims["email"])
    except TransportError:
        raise HTTPException(503, "Google is temporarily unavailable. Try again later.") from None
    except (GoogleAuthError, ValueError, TypeError):
        raise HTTPException(401, "Google verification failed. Refresh and try again.") from None

    user = db.query(User).filter_by(google_sub=subject).first()
    if user is None:
        user = db.query(User).filter_by(email=email).with_for_update().first()
        if user is None:
            user = User(email=email, google_sub=subject)
            db.add(user)
        elif user.google_sub is not None or not user.hashed_password:
            raise HTTPException(409, "This email is already associated with another Google account.")
        elif not data.password:
            raise HTTPException(409, "Confirm your existing vkurl password to link this Google account.",
                                headers={"X-Link-Required": "true"})
        elif not verify_password(data.password, user.hashed_password):
            raise HTTPException(401, "Incorrect vkurl password.")
        else:
            user.google_sub = subject
        try:
            db.commit()
        except IntegrityError:
            db.rollback()
            raise HTTPException(409, "Account changed. Try signing in again.") from None
    response.delete_cookie(COOKIE, path="/api/auth/google")
    response.headers["Cache-Control"] = "no-store"
    return TokenResponse(access_token=create_access_token(user.id), token_type="bearer")


@google_router.post("/session", dependencies=[Depends(require_dashboard)])
def google_session(request: Request, response: Response, token: TokenResponse = Depends(google_login)):
    return set_session(request, response, token.access_token)
