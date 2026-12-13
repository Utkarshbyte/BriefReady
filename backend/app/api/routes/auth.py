import os
from fastapi import APIRouter, Depends, HTTPException, Request, Response
from jwt import PyJWTError
from sqlalchemy.orm import Session
from app.core.security import (
    AUTH_COOKIE_NAME,
    create_access_token,
    decode_access_token,
    get_jwt_expire_minutes,
    hash_password,
    verify_password,
)
from app.db.database import get_db
from app.models.entities import User
from app.schemas.auth import AuthLoginIn, AuthRegisterIn, AuthResponse, UserOut
from app.services.demo_seed import seed_demo_workspace

router = APIRouter(prefix="/api/auth", tags=["Authentication"])

DEMO_USER_EMAIL = "judge-demo@briefready.app"
DEMO_USER_PASSWORD = "BriefReadyDemo!2026"


def _set_session_cookie(response: Response, request: Request, token: str) -> None:
    is_https = bool(os.getenv("VERCEL")) or request.url.scheme == "https"
    response.set_cookie(
        key=AUTH_COOKIE_NAME,
        value=token,
        httponly=True,
        samesite="lax",
        secure=is_https,
        max_age=get_jwt_expire_minutes() * 60,
        path="/",
    )


def _extract_token(request: Request) -> str | None:
    auth_header = request.headers.get("Authorization", "")
    if auth_header.lower().startswith("bearer "):
        token = auth_header[7:].strip()
        if token:
            return token
    cookie_token = request.cookies.get(AUTH_COOKIE_NAME)
    return cookie_token.strip() if cookie_token else None


def get_current_user(request: Request, db: Session = Depends(get_db)) -> User:
    token = _extract_token(request)
    if not token:
        raise HTTPException(
            status_code=401,
            detail={"error": {"code": "UNAUTHORIZED", "message": "Authentication required."}},
        )
    try:
        payload = decode_access_token(token)
        user_id = payload.get("sub")
    except PyJWTError as exc:
        raise HTTPException(
            status_code=401,
            detail={"error": {"code": "INVALID_TOKEN", "message": "Session expired or invalid. Please log in again."}},
        ) from exc

    if not user_id:
        raise HTTPException(
            status_code=401,
            detail={"error": {"code": "INVALID_TOKEN", "message": "Invalid authentication token."}},
        )

    user = db.query(User).filter(User.id == user_id).first()
    if not user:
        raise HTTPException(
            status_code=401,
            detail={"error": {"code": "UNAUTHORIZED", "message": "User account not found."}},
        )
    return user


@router.post("/register", response_model=AuthResponse, status_code=201)
def register_user(
    payload: AuthRegisterIn,
    request: Request,
    response: Response,
    db: Session = Depends(get_db),
):
    existing = db.query(User).filter(User.email == payload.email).first()
    if existing:
        raise HTTPException(
            status_code=409,
            detail={"error": {"code": "EMAIL_ALREADY_REGISTERED", "message": "An account with this email already exists."}},
        )

    user = User(
        email=payload.email,
        password_hash=hash_password(payload.password),
    )
    db.add(user)
    db.commit()
    db.refresh(user)

    token = create_access_token(user.id, user.email)
    _set_session_cookie(response, request, token)
    return AuthResponse(
        user=UserOut(id=user.id, email=user.email, created_at=user.created_at),
        access_token=token,
    )


@router.post("/login", response_model=AuthResponse)
def login_user(
    payload: AuthLoginIn,
    request: Request,
    response: Response,
    db: Session = Depends(get_db),
):
    user = db.query(User).filter(User.email == payload.email).first()
    if not user or not verify_password(payload.password, user.password_hash):
        raise HTTPException(
            status_code=401,
            detail={"error": {"code": "INVALID_CREDENTIALS", "message": "Invalid email or password."}},
        )

    token = create_access_token(user.id, user.email)
    _set_session_cookie(response, request, token)
    return AuthResponse(
        user=UserOut(id=user.id, email=user.email, created_at=user.created_at),
        access_token=token,
    )


@router.post("/demo", response_model=AuthResponse)
def demo_login(
    request: Request,
    response: Response,
    db: Session = Depends(get_db),
):
    """Sign into a preconfigured demo account with sample projects for instant evaluation."""
    user = db.query(User).filter(User.email == DEMO_USER_EMAIL).first()
    if not user:
        user = User(
            email=DEMO_USER_EMAIL,
            password_hash=hash_password(DEMO_USER_PASSWORD),
        )
        db.add(user)
        db.commit()
        db.refresh(user)

    seed_demo_workspace(db, user)

    token = create_access_token(user.id, user.email)
    _set_session_cookie(response, request, token)
    return AuthResponse(
        user=UserOut(id=user.id, email=user.email, created_at=user.created_at),
        access_token=token,
    )


@router.post("/logout")
def logout_user(request: Request, response: Response):
    is_https = bool(os.getenv("VERCEL")) or request.url.scheme == "https"
    response.delete_cookie(
        key=AUTH_COOKIE_NAME,
        path="/",
        httponly=True,
        samesite="lax",
        secure=is_https,
    )
    return {"logged_out": True}


@router.get("/me", response_model=UserOut)
def get_me(current_user: User = Depends(get_current_user)):
    return UserOut(
        id=current_user.id,
        email=current_user.email,
        created_at=current_user.created_at,
    )
