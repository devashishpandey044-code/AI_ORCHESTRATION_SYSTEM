from datetime import UTC, datetime

from fastapi import APIRouter, HTTPException, Request
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError

from app.api.deps import CurrentUser, DbSession
from app.core import ratelimit
from app.core.config import get_settings
from app.core.security import create_access_token, hash_password, verify_password
from app.db.models import User
from app.schemas.user import LoginRequest, TokenOut, UserCreate, UserOut

router = APIRouter(prefix="/auth", tags=["auth"])

# Verified against when the email is unknown, so response time doesn't reveal which emails exist.
_DUMMY_HASH = hash_password("not-a-real-password")


def _address(request: Request) -> str:
    peer = request.client.host if request.client else None
    return ratelimit.client_ip(request.headers, peer, get_settings().trusted_proxy_hops)


def _too_many(wait: int, detail: str) -> HTTPException:
    return HTTPException(status_code=429, detail=detail, headers={"Retry-After": str(wait)})


@router.post("/register", response_model=UserOut, status_code=201)
def register(payload: UserCreate, request: Request, db: DbSession) -> User:
    wait = ratelimit.AUTH.register_per_ip.hit(_address(request))
    if wait is not None:
        raise _too_many(wait, "Too many sign-ups from this address. Try again later.")
    email = payload.email.lower()
    if db.scalar(select(User).where(User.email == email)) is not None:
        raise HTTPException(status_code=409, detail="Email already registered")
    limit = get_settings().max_users
    if limit and db.scalar(select(func.count(User.id))) >= limit:
        raise HTTPException(status_code=403, detail="Sign-ups are closed: this demo is full.")
    user = User(
        email=email,
        password_hash=hash_password(payload.password),
        consent_at=datetime.now(UTC),
    )
    db.add(user)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(status_code=409, detail="Email already registered") from None
    db.refresh(user)
    return user


@router.post("/login", response_model=TokenOut)
def login(payload: LoginRequest, request: Request, db: DbSession) -> TokenOut:
    limits = ratelimit.AUTH
    wait = limits.login_per_ip.hit(_address(request))
    if wait is not None:
        raise _too_many(wait, "Too many sign-in attempts. Try again in a few minutes.")
    email = payload.email.lower()
    # Checked before the password, so a locked email costs no hashing. The lock applies to
    # unknown emails too, so it does not reveal which emails have accounts.
    wait = limits.failures_per_email.retry_after(email)
    if wait is not None:
        raise _too_many(wait, "Too many failed sign-ins for this email. Try again later.")
    user = db.scalar(select(User).where(User.email == email))
    password_ok = verify_password(payload.password, user.password_hash if user else _DUMMY_HASH)
    if user is None or not password_ok or not user.is_active:
        limits.failures_per_email.record(email)
        raise HTTPException(status_code=401, detail="Invalid credentials")
    limits.failures_per_email.reset(email)
    return TokenOut(access_token=create_access_token(str(user.id)))


@router.get("/me", response_model=UserOut)
def me(user: CurrentUser) -> User:
    return user
