"""Provision the institutional roster and expose account status to staff."""
import secrets
import hashlib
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
    minimum = 8 if os.getenv("APP_ENV") == "test" else 12
    if not minimum <= len(password) <= 256:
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


class IdentityCheck(BaseModel):
    verified_in_person: bool


class StaffAssignment(BaseModel):
    email: str = Field(min_length=5,max_length=254)
    active: bool


class StaffLinkRequest(BaseModel):
    email: str = Field(min_length=5,max_length=254)
    confirm: bool


@router.post("/staff-access/password-link")
def staff_password_link(payload: StaffLinkRequest, db: Session = Depends(get_db)):
    if not payload.confirm or db.get_bind().dialect.name != "postgresql":
        raise HTTPException(409,"Confirm delivery to the assigned staff member.")
    email=payload.email.strip().lower()
    member=db.execute(text("select u.email_confirmed_at from auth.users u join libravoice_private.staff_access s "
        "on s.auth_user_id=u.id where lower(u.email)=:email and s.active and s.role='librarian' "
        "and (u.banned_until is null or u.banned_until<=now())"),{"email":email}).mappings().first()
    if member is None:
        raise HTTPException(404,"Active librarian not found.")
    url=os.getenv("SUPABASE_URL","").rstrip("/")
    key=os.getenv("SUPABASE_PUBLISHABLE_KEY","")
    redirect=os.getenv("STUDENT_ACTIVATION_REDIRECT","")
    if (url!="https://sqcecsrcxmjyqdrsgbpm.supabase.co" or not key or
            not any(origin.strip().startswith("https://") and redirect==origin.strip().rstrip("/")+"/student/activate"
                    for origin in os.getenv("CORS_ORIGINS","").split(","))):
        raise HTTPException(503,"Configure the institutional email callback.")
    recovery = bool(member["email_confirmed_at"])
    try:
        sent=httpx.post(url+("/auth/v1/recover" if recovery else "/auth/v1/otp"),
            headers={"apikey":key},params={"redirect_to":redirect},
            json={"email":email} if recovery else {"email":email,"create_user":False},timeout=8)
        sent.raise_for_status()
    except httpx.HTTPError:
        raise HTTPException(503,"The identity provider did not confirm the email request.") from None
    return {"requested":True}


@router.get("/staff-access")
def staff_accounts(response: Response, db: Session = Depends(get_db)):
    response.headers["Cache-Control"]="no-store"
    if db.get_bind().dialect.name != "postgresql":
        return []
    return db.execute(text("select u.email,s.active,(u.email_confirmed_at is not null) as verified "
        "from libravoice_private.staff_access s join auth.users u on u.id=s.auth_user_id order by u.email")).mappings().all()


@router.put("/staff-access")
def assign_librarian(payload: StaffAssignment, db: Session = Depends(get_db)):
    email = payload.email.strip().lower()
    if db.get_bind().dialect.name != "postgresql" or not email.endswith("@pvpsit.ac.in") or email.count("@")!=1:
        raise HTTPException(422, "An institutional staff email is required.")
    if db.scalar(text("select exists(select 1 from libravoice_private.roster where email=:email)"),{"email":email}):
        raise HTTPException(409, "A student roster record cannot be assigned this staff role.")
    uid = db.scalar(text("select id from auth.users where lower(email)=:email"),{"email":email})
    if not uid:
        if not payload.active:
            raise HTTPException(404,"Staff identity not found.")
        url = os.getenv("SUPABASE_URL","").rstrip("/")
        key = os.getenv("SUPABASE_SERVICE_ROLE_KEY")
        if url!="https://sqcecsrcxmjyqdrsgbpm.supabase.co" or not key:
            raise HTTPException(503,"Institutional identity administration unavailable.")
        try:
            res=httpx.post(url+"/auth/v1/admin/users",headers={"apikey":key,"Authorization":"Bearer "+key},
                json={"email":email,"password":secrets.token_urlsafe(48),"email_confirm":False},timeout=8)
            res.raise_for_status()
            uid=res.json()["id"]
        except (httpx.HTTPError,KeyError,ValueError):
            raise HTTPException(503,"Staff identity creation could not be confirmed. Retry to reconcile.") from None
    db.execute(text("insert into libravoice_private.staff_access(auth_user_id,role,active) values(:uid,'librarian',:active) "
        "on conflict(auth_user_id) do update set active=excluded.active"),{"uid":uid,"active":payload.active})
    db.commit()
    return {"role":"librarian","active":payload.active}


@router.post("/{registration}/activation-code")
def issue_activation_code(registration: str, check: IdentityCheck, response: Response, db: Session = Depends(get_db)):
    if not check.verified_in_person or db.get_bind().dialect.name != "postgresql":
        raise HTTPException(409, "Verify institutional identification in person before issuing a code.")
    code = secrets.token_urlsafe(32)
    result = db.execute(text("insert into libravoice_private.in_person_activation "
        "(registration_number,token_digest,expires_at) select r.registration_number,:digest,now()+interval '15 minutes' "
        "from libravoice_private.roster r join libravoice_private.student_accounts s using(registration_number) "
        "join auth.users u on u.id=r.auth_user_id and lower(u.email)=r.email "
        "where r.registration_number=:roll and r.active and s.is_active and u.email_confirmed_at is null "
        "and (u.banned_until is null or u.banned_until<=now()) "
        "on conflict(registration_number) do update set token_digest=excluded.token_digest, "
        "expires_at=excluded.expires_at,issued_at=now()"), {"roll":registration,"digest":hashlib.sha256(code.encode()).hexdigest()})
    if not result.rowcount:
        raise HTTPException(409, "Desk codes require an active identity with an unverified email. Verified accounts use email recovery.")
    db.commit()
    response.headers["Cache-Control"]="no-store"
    return {"code":code,"expires_in_minutes":15}


@router.post("/provision-identities")
def provision_identities(db: Session = Depends(get_db)):
    """Create a bounded batch without delivering email. Retry safely after partial completion."""
    if db.get_bind().dialect.name != "postgresql":
        raise HTTPException(409, "Institutional storage is required.")
    url = os.getenv("SUPABASE_URL", "").rstrip("/")
    key = os.getenv("SUPABASE_SERVICE_ROLE_KEY")
    if url != "https://sqcecsrcxmjyqdrsgbpm.supabase.co" or not key:
        raise HTTPException(503, "Institutional identity administration is unavailable.")
    linked = 0
    with httpx.Client(timeout=8, headers={"apikey":key, "Authorization":"Bearer "+key}) as client:
        for _ in range(5):
            row = db.execute(text("select r.registration_number,r.email from libravoice_private.roster r "
                "join libravoice_private.student_accounts s using(registration_number) "
                "where r.active and s.is_active and r.auth_user_id is null order by r.registration_number "
                "limit 1 for update of r skip locked")).mappings().first()
            if not row:
                break
            existing = db.execute(text("select id,raw_app_meta_data->>'libravoice_provisioning' as source "
                "from auth.users where lower(email)=:email"), {"email":row["email"]}).mappings().first()
            if existing:
                if existing["source"] != "roster_v1":
                    raise HTTPException(409, "An existing identity requires individual administrator review.")
                uid = existing["id"]
            else:
                try:
                    reply = client.post(url+"/auth/v1/admin/users",json={
                        "email":row["email"], "password":secrets.token_urlsafe(48), "email_confirm":False,
                        "app_metadata":{"libravoice_provisioning":"roster_v1"}})
                    if reply.status_code == 429:
                        raise HTTPException(429,"Identity provider rate limit reached.")
                    reply.raise_for_status()
                    identity = reply.json()
                    if identity["email"].lower() != row["email"] or identity.get("email_confirmed_at"):
                        raise ValueError()
                    uid = identity["id"]
                except (httpx.HTTPError, KeyError, ValueError):
                    raise HTTPException(503, "Identity creation could not be confirmed. Retry to reconcile.") from None
            db.execute(text("update libravoice_private.roster set auth_user_id=:uid "
                "where registration_number=:roll"),{"uid":uid,"roll":row["registration_number"]})
            db.commit()
            linked += 1
    return {"linked":linked}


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
    identity = db.execute(text("select id,invited_at,email_confirmed_at,raw_app_meta_data->>'libravoice_provisioning' as source from auth.users "
        "where lower(email)=:email"), {"email":row["email"]}).mappings().one_or_none()
    if identity:
        if (row.get("auth_user_id") and identity["id"] != row["auth_user_id"]) or (
            not identity["invited_at"] and identity.get("source") != "roster_v1"):
            raise HTTPException(409, "An existing identity needs administrator review.")
        if identity["email_confirmed_at"] or identity["invited_at"]:
            return {"state":"activated" if identity["email_confirmed_at"] else "already_invited"}
    elif row.get("auth_user_id"):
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
        response = httpx.post(url+("/auth/v1/otp" if identity else "/auth/v1/invite"), params={"redirect_to":redirect},
            headers={"apikey":secret, "Authorization":"Bearer "+secret},
            json={"email":row["email"],"create_user":False} if identity else {"email":row["email"]}, timeout=8)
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
            "when u.id is null then 'eligible' when u.banned_until>now() then 'disabled' "
            "when a.activated_at is not null then 'active_in_person' "
            "when u.raw_app_meta_data->>'libravoice_provisioning'='roster_v1' and u.email_confirmed_at is null then 'pending_verification' "
            "when u.invited_at is null and coalesce(u.raw_app_meta_data->>'libravoice_provisioning','')!='roster_v1' then 'needs_review' "
            "when u.banned_until > now() then 'disabled' when u.email_confirmed_at is null then 'invited' "
            "when r.auth_user_id is null then 'awaiting_first_login' else 'active' end as activation_status,"
            "coalesce(s.must_change_password,true) as must_change_password, true as institutional from libravoice_private.roster r "
            "left join auth.users u on lower(u.email)=r.email "
            "left join libravoice_private.in_person_activation a using(registration_number) "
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
        if not payload.is_active:
            db.execute(text("update libravoice_private.in_person_activation set token_digest=null,expires_at=null "
                "where registration_number=:roll"), {"roll":registration})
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
