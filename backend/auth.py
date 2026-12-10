"""Administrator login and short-lived, revocable sessions for one backend worker."""
import hashlib
import os
import secrets
import time
from collections import deque
from getpass import getpass

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, Field
from sqlalchemy import text, update
from sqlalchemy.orm import Session

from database import get_db
from models import StudentAccount

router = APIRouter(prefix="/api/auth")
sessions: dict[str, float] = {}
librarian_sessions: dict[str, tuple[float, str]] = {}
student_sessions: dict[str, tuple[str, float, str]] = {}
attempts: deque[float] = deque(maxlen=25)
student_attempts: deque[float] = deque(maxlen=25)

DEMO_STUDENT_USERNAME = "student"
_DEMO_STUDENT_SALT = secrets.token_bytes(16)
_DEMO_STUDENT_DIGEST = hashlib.scrypt(
    (os.getenv("DEMO_STUDENT_PASSWORD") or secrets.token_urlsafe(32)).encode(), salt=_DEMO_STUDENT_SALT, n=16384, r=8, p=1
).hex()


def hash_password(password: str, salt: bytes) -> str:
    return hashlib.scrypt(password.encode(), salt=salt, n=16384, r=8, p=1).hex()


def valid_session(token: str | None) -> bool:
    return sessions.get(token or "", 0) > time.monotonic()


def require_admin(request: Request) -> None:
    if not valid_session(request.cookies.get("lv_admin")):
        raise HTTPException(401, "Sign in to access library administration.")


def require_operator(request: Request, db: Session = Depends(get_db)) -> str:
    token = request.cookies.get("lv_admin", "")
    if valid_session(token):
        return "administrator"
    expiry, uid = librarian_sessions.get(token, (0, ""))
    if expiry > time.monotonic() and db.scalar(text(
            "select active from libravoice_private.staff_access where auth_user_id=:uid and role='librarian'"),
            {"uid":uid}):
        return "librarian"
    raise HTTPException(401, "An active staff session is required.")


def student_identity(request: Request, db: Session = Depends(get_db)) -> tuple[str, StudentAccount | None]:
    username, expiry, salt = student_sessions.get(request.cookies.get("lv_student", ""), ("", 0, ""))
    if expiry <= time.monotonic():
        raise HTTPException(401, "Student sign-in required.")
    if username == DEMO_STUDENT_USERNAME:
        return username, None
    account = db.get(StudentAccount, username)
    if not account or not account.is_active or account.password_salt != salt:
        raise HTTPException(401, "Student sign-in required.")
    if db.get_bind().dialect.name == "postgresql" and not db.scalar(text(
            "select exists(select 1 from libravoice_private.roster r join auth.users u "
            "on u.id=r.auth_user_id where r.registration_number=:roll and r.active "
            "and lower(u.email)=r.email and u.email_confirmed_at is not null "
            "and (u.banned_until is null or u.banned_until <= now()))"), {"roll": username}):
        raise HTTPException(401, "Institutional access is unavailable.")
    return username, account


def require_student(identity=Depends(student_identity)) -> str:
    username, account = identity
    if account and account.must_change_password:
        raise HTTPException(403, "Change your temporary password before continuing.")
    return username


def require_registered_student(identity=Depends(student_identity)) -> str:
    username, account = identity
    if account is None:
        raise HTTPException(403, "Sign in with your registration number to use book suggestions.")
    return require_student(identity)


def password_fields(password: str) -> tuple[str, str]:
    salt = secrets.token_bytes(16)
    return salt.hex(), hash_password(password, salt)


def issue_student_session(request: Request, response: Response, username: str, salt: str) -> None:
    now = time.monotonic()
    for key, (_, expiry, _) in list(student_sessions.items()):
        if expiry <= now:
            student_sessions.pop(key, None)
    student_sessions.pop(request.cookies.get("lv_student", ""), None)
    token = secrets.token_urlsafe(32)
    student_sessions[token] = (username, now + 7200, salt)
    production = os.getenv("APP_ENV") == "production"
    response.set_cookie("lv_student", token, max_age=7200, httponly=True, secure=production,
                        samesite="none" if production else "lax", path="/")


class StudentPasswordChange(BaseModel):
    current_password: str = Field(min_length=1, max_length=256)
    new_password: str = Field(min_length=12, max_length=256)


class StudentCredentials(BaseModel):
    username: str = Field(min_length=1, max_length=254)
    password: str = Field(min_length=1, max_length=256)


class Credentials(BaseModel):
    password: str = Field(min_length=1, max_length=256)
    email: str | None = Field(default=None, max_length=254)


@router.post("/login")
async def login(data: Credentials, response: Response, db: Session = Depends(get_db)):
    now = time.monotonic()
    while attempts and attempts[0] <= now - 60:
        attempts.popleft()
    if len(attempts) >= 25:
        raise HTTPException(429, "Too many login attempts. Try again in one minute.")
    attempts.append(now)
    if data.email:
        from institutional_auth import verify_password
        if db.get_bind().dialect.name != "postgresql":
            raise HTTPException(503, "Institutional staff sign-in requires the institutional database.")
        uid = await verify_password(data.email.strip().lower(), data.password)
        role = db.scalar(text("select role from libravoice_private.staff_access where auth_user_id=:uid "
                              "and active"), {"uid":uid})
        if role != "librarian":
            raise HTTPException(403, "An active librarian account is required.")
        for stale, (expiry, _) in list(librarian_sessions.items()):
            if expiry <= now:
                librarian_sessions.pop(stale, None)
        token = secrets.token_urlsafe(32)
        librarian_sessions[token] = (now + 3600, uid)
        production = os.getenv("APP_ENV") == "production"
        response.set_cookie("lv_admin", token, max_age=3600, httponly=True, secure=production,
                            samesite="none" if production else "lax", path="/")
        return {"authenticated": True, "role":role}
    stored = os.getenv("ADMIN_PASSWORD_HASH", "")
    try:
        salt, digest = stored.split("$")
        matches = secrets.compare_digest(hash_password(data.password, bytes.fromhex(salt)), digest)
    except ValueError:
        raise HTTPException(503, "Administrator access has not been configured.") from None
    if not matches:
        raise HTTPException(401, "Incorrect password.")
    for key in list(sessions):
        if sessions.get(key, 0) <= now:
            sessions.pop(key, None)
    token = secrets.token_urlsafe(32)
    sessions[token] = now + 3600
    production = os.getenv("APP_ENV") == "production"
    response.set_cookie("lv_admin", token, max_age=3600, httponly=True, secure=production,
                        samesite="none" if production else "lax", path="/")
    return {"authenticated": True}


@router.get("/session")
def session(role: str = Depends(require_operator)):
    return {"authenticated": True, "role":role}


@router.post("/logout")
async def logout(request: Request, response: Response):
    librarian_sessions.pop(request.cookies.get("lv_admin", ""), None)
    sessions.pop(request.cookies.get("lv_admin", ""), None)
    response.delete_cookie("lv_admin", path="/")
    return {"authenticated": False}


@router.post("/student/login")
async def student_login(data: StudentCredentials, request: Request, response: Response,
                        db: Session = Depends(get_db)):
    now = time.monotonic()
    while student_attempts and student_attempts[0] <= now - 60:
        student_attempts.popleft()
    if len(student_attempts) >= 25:
        raise HTTPException(429, "Too many student login attempts. Try again in one minute.")
    student_attempts.append(now)

    if db.get_bind().dialect.name == "postgresql":
        from institutional_auth import institutional_account
        account = await institutional_account(db, data.username, data.password)
        issue_student_session(request, response, account.registration_number, account.password_salt)
        return {"authenticated": True, "username": account.registration_number,
                "demo": False, "must_change_password": False}
    username = data.username.strip().upper()
    demo = username.lower() == DEMO_STUDENT_USERNAME and os.getenv("APP_ENV") != "production"
    account = db.get(StudentAccount, username) if not demo else None
    salt = bytes.fromhex(account.password_salt) if account else _DEMO_STUDENT_SALT
    expected = account.password_hash if account else _DEMO_STUDENT_DIGEST
    matches = secrets.compare_digest(hash_password(data.password, salt), expected)
    if not matches or not (demo or (account and account.is_active)):
        raise HTTPException(401, "Invalid registration number or password.")
    if demo:
        username = DEMO_STUDENT_USERNAME
    issue_student_session(request, response, username, account.password_salt if account else "")
    return {"authenticated": True, "username": username, "demo": demo,
            "must_change_password": bool(account and account.must_change_password)}


@router.get("/student/session")
def student_session(identity=Depends(student_identity)):
    username, account = identity
    return {"authenticated": True, "username": username, "demo": account is None,
            "must_change_password": bool(account and account.must_change_password)}


@router.post("/student/change-password")
async def student_change_password(data: StudentPasswordChange, request: Request, response: Response,
                                  identity=Depends(student_identity), db: Session = Depends(get_db)):
    username, account = identity
    if account is None:
        raise HTTPException(403, "A registered student account is required.")
    digest = hash_password(data.current_password, bytes.fromhex(account.password_salt))
    if not secrets.compare_digest(digest, account.password_hash):
        raise HTTPException(400, "Current password is incorrect.")
    if data.current_password == data.new_password:
        raise HTTPException(400, "Choose a different password.")
    salt, password_hash = password_fields(data.new_password)
    result = db.execute(update(StudentAccount).where(
        StudentAccount.registration_number == username,
        StudentAccount.password_salt == account.password_salt,
        StudentAccount.is_active.is_(True),
    ).values(password_salt=salt, password_hash=password_hash, must_change_password=False))
    if not result.rowcount:
        raise HTTPException(409, "The account changed. Sign in again.")
    db.commit()
    issue_student_session(request, response, username, salt)
    return {"updated": True, "must_change_password": False}


@router.post("/student/logout")
async def student_logout(request: Request, response: Response):
    student_sessions.pop(request.cookies.get("lv_student", ""), None)
    production = os.getenv("APP_ENV") == "production"
    response.delete_cookie("lv_student", path="/", secure=production, httponly=True,
                           samesite="none" if production else "lax")
    return {"authenticated": False}


if __name__ == "__main__":
    password = getpass("New administrator password (at least 16 characters): ")
    if len(password) < 16:
        raise SystemExit("Choose a longer password.")
    salt = secrets.token_bytes(16)
    print(salt.hex() + "$" + hash_password(password, salt))
