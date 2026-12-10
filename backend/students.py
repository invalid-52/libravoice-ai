"""Provision the institutional roster and expose account status to staff."""
import secrets
import os
import httpx

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pathlib import Path
from tempfile import TemporaryDirectory
from starlette.concurrency import run_in_threadpool
from pydantic import BaseModel, Field
from sqlalchemy import select, text
from sqlalchemy.dialects.sqlite import insert
from sqlalchemy.orm import Session

from auth import password_fields, require_admin, student_sessions
from database import SessionLocal, get_db
from models import StudentAccount

router = APIRouter(prefix="/api/admin/students", tags=["Student accounts"],
                   dependencies=[Depends(require_admin)])



def provision_students(password: str, registrations: tuple[str, ...]) -> int:
    if not 12 <= len(password) <= 256:
        raise ValueError("The temporary password must be 12 to 256 characters.")
    with SessionLocal.begin() as db:
        existing = set(db.scalars(select(StudentAccount.registration_number)))
        created = 0
        for registration in registrations:
            if registration in existing:
                continue
            salt, digest = password_fields(password)
            result = db.execute(insert(StudentAccount).values(
                registration_number=registration, password_salt=salt, password_hash=digest,
            ).on_conflict_do_nothing(index_elements=["registration_number"]))
            created += result.rowcount
        return created


def account_status(account: StudentAccount) -> dict:
    return {"registration_number": account.registration_number, "is_active": account.is_active,
            "must_change_password": account.must_change_password}


class StudentStatusUpdate(BaseModel):
    is_active: bool


class InvitationRequest(BaseModel):
    confirm: bool = False


class ClassroomAssignment(BaseModel):
    department: str | None = Field(max_length=120)
    classroom: str | None = Field(max_length=120)
    section: str | None = Field(max_length=120)


@router.put("/{registration}/classroom")
def assign_classroom(registration: str, assignment: ClassroomAssignment, db: Session = Depends(get_db)):
    if db.get_bind().dialect.name != "postgresql":
        raise HTTPException(409, "Classroom assignment requires the institutional roster.")
    values = {key:(value or "").strip() or None for key,value in assignment.model_dump().items()}
    result = db.execute(text("update libravoice_private.roster set department=:department, "
        "classroom=:classroom, section=:section where registration_number=:registration"),
        {**values, "registration":registration})
    if not result.rowcount:
        raise HTTPException(404, "Student roster record not found.")
    db.commit()
    return values


@router.post("/{registration}/invitation")
def invite_student(registration: str, payload: InvitationRequest, db: Session = Depends(get_db)):
    if db.get_bind().dialect.name != "postgresql":
        raise HTTPException(409, "Invitations require the institutional database.")
    row = db.execute(text("select r.email,r.auth_user_id,r.active and coalesce(s.is_active,true) as active "
        "from libravoice_private.roster r left join libravoice_private.student_accounts s "
        "on s.registration_number=r.registration_number where r.registration_number=:roll for update of r"),
        {"roll":registration}).mappings().one_or_none()
    if not row or not row["active"]:
        raise HTTPException(404, "An eligible roster record is required.")
    # Check before each attempt, including retries after an interrupted response.
    identity = db.execute(text("select id,invited_at,email_confirmed_at from auth.users "
        "where lower(email)=:email"), {"email":row["email"]}).mappings().one_or_none()
    if identity:
        if not identity["invited_at"] or (row.get("auth_user_id") and identity["id"] != row["auth_user_id"]):
            raise HTTPException(409, "An existing identity needs administrator review.")
        return {"state":"activated" if identity["email_confirmed_at"] else "already_invited"}
    if row.get("auth_user_id"):
        raise HTTPException(409, "The linked institutional identity needs administrator review.")
    if not payload.confirm:
        return {"state":"eligible"}
    if os.getenv("STUDENT_INVITATIONS_ENABLED", "false").strip().lower() != "true":
        raise HTTPException(409, "Student invitations are on hold.")
    url = os.getenv("SUPABASE_URL", "").rstrip("/")
    secret = os.getenv("SUPABASE_SERVICE_ROLE_KEY")
    redirect = os.getenv("STUDENT_ACTIVATION_REDIRECT")
    if url != "https://sqcecsrcxmjyqdrsgbpm.supabase.co" or not secret or not redirect:
        raise HTTPException(503, "Configure institutional invitation delivery.")
    origins = os.getenv("CORS_ORIGINS", "").split(",")
    if not any(redirect == origin.strip().rstrip("/")+"/student/activate" and
               redirect.startswith("https://") for origin in origins):
        raise HTTPException(503, "Configure an approved activation redirect.")
    try:
        response = httpx.post(url+"/auth/v1/invite", params={"redirect_to":redirect},
            headers={"apikey":secret, "Authorization":"Bearer "+secret},
            json={"email":row["email"]}, timeout=8)
        if response.status_code == 429:
            raise HTTPException(429, "Email delivery limit reached.")
        response.raise_for_status()
    except httpx.HTTPError:
        raise HTTPException(503, "Invitation delivery could not be confirmed. Check the preview before retrying.") from None
    return {"state":"invited"}


@router.post("/import")
async def import_roster(request: Request, apply: bool = False, db: Session = Depends(get_db)):
    from roster import validate
    suffix = {"application/pdf": ".pdf", "text/csv": ".csv"}.get(
        request.headers.get("content-type", "").split(";")[0])
    if not suffix:
        raise HTTPException(415, "Choose a PDF or UTF-8 CSV roster.")
    with TemporaryDirectory() as directory:
        path = Path(directory) / ("roster" + suffix)
        with path.open("wb") as dest:
            async for chunk in request.stream():
                if dest.tell() + len(chunk) > 2_000_000:
                    raise HTTPException(413, "Roster exceeds the 2 MB limit.")
                dest.write(chunk)
        try:
            rows, flagged = await run_in_threadpool(validate, path)
        except Exception:
            raise HTTPException(422, "The roster could not be read.") from None
    added = 0
    if apply:
        if db.get_bind().dialect.name != "postgresql":
            raise HTTPException(409, "Connect the institutional database before importing.")
        for year, roll, name, email in rows:
            added += db.execute(text("insert into libravoice_private.roster "
                "(academic_year,registration_number,full_name,email) values (:year,:roll,:name,:email) "
                "on conflict do nothing"), dict(year=year, roll=roll, name=name, email=email)).rowcount
        db.commit()
    return {"valid":len(rows), "flagged":flagged, "inserted":added, "applied":apply}


@router.get("")
def list_students(response: Response, db: Session = Depends(get_db)):
    response.headers["Cache-Control"] = "private, no-store"
    if db.get_bind().dialect.name == "postgresql":
        return db.execute(text("select r.registration_number,r.active and coalesce(s.is_active,true) as is_active,"
            "r.email,r.academic_year,r.department,r.classroom,r.section,"
            "case when not r.active or not coalesce(s.is_active,true) then 'disabled' "
            "when r.auth_user_id is not null and r.auth_user_id is distinct from u.id then 'needs_review' "
            "when u.id is null then 'eligible' when u.invited_at is null then 'needs_review' "
            "when u.banned_until > now() then 'disabled' when u.email_confirmed_at is null then 'invited' "
            "when r.auth_user_id is null then 'awaiting_first_login' else 'active' end as activation_status,"
            "coalesce(s.must_change_password,true) as must_change_password, true as institutional from libravoice_private.roster r "
            "left join auth.users u on lower(u.email)=r.email "
            "left join libravoice_private.student_accounts s on s.registration_number=r.registration_number "
            "order by r.registration_number")).mappings().all()
    accounts = db.scalars(select(StudentAccount).order_by(StudentAccount.registration_number))
    return [account_status(account) for account in accounts]


@router.patch("/{registration}")
async def set_student_status(registration: str, payload: StudentStatusUpdate,
                             db: Session = Depends(get_db)):
    account = db.get(StudentAccount, registration)
    if db.get_bind().dialect.name == "postgresql":
        updated = db.execute(text("update libravoice_private.roster set active=:active "
            "where registration_number=:roll"), {"active":payload.is_active,"roll":registration})
        if not updated.rowcount:
            raise HTTPException(404, "Student roster record not found.")
        if not account:
            db.commit()
            return {"registration_number":registration,"is_active":payload.is_active,"must_change_password":False}
    if not account:
        raise HTTPException(404, "Student account not found.")
    account.is_active = payload.is_active
    db.commit()
    if not account.is_active:
        for token, (username, _, _) in list(student_sessions.items()):
            if username == registration:
                student_sessions.pop(token, None)
    return account_status(account)


@router.post("/{registration}/reset-password")
async def reset_student_password(registration: str, response: Response, db: Session = Depends(get_db)):
    if db.get_bind().dialect.name == "postgresql":
        raise HTTPException(409, "Use institutional email recovery for Supabase accounts.")
    account = db.get(StudentAccount, registration)
    if not account:
        raise HTTPException(404, "Student account not found.")
    temporary_password = secrets.token_urlsafe(18)
    account.password_salt, account.password_hash = password_fields(temporary_password)
    account.must_change_password = True
    db.commit()
    response.headers["Cache-Control"] = "no-store"
    return {"temporary_password": temporary_password}
