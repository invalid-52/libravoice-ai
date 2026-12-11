"""Verify institutional password grants and map invited identities to the private roster."""
import os
import secrets
import httpx
from fastapi import HTTPException
from sqlalchemy import select, text
from sqlalchemy.dialects.postgresql import insert
from models import StudentAccount


async def request_password_recovery(db, email):
    """Request recovery for an active, verified roster identity without disclosing membership."""
    email = email.strip().lower()
    url = os.getenv("SUPABASE_URL", "").rstrip("/")
    key = os.getenv("SUPABASE_PUBLISHABLE_KEY", "")
    redirect = os.getenv("STUDENT_ACTIVATION_REDIRECT", "")
    origins = [value.strip().rstrip("/") for value in os.getenv("CORS_ORIGINS", "").split(",")]
    if (db.get_bind().dialect.name != "postgresql" or url != "https://sqcecsrcxmjyqdrsgbpm.supabase.co"
            or not key or not any(origin.startswith("https://") and redirect == origin + "/student/activate"
                                  for origin in origins)):
        raise HTTPException(503, "Institutional recovery is awaiting configuration.")
    eligible = db.scalar(text("select exists(select 1 from libravoice_private.roster r "
        "join auth.users u on lower(u.email)=r.email left join libravoice_private.student_accounts s "
        "on s.registration_number=r.registration_number where r.email=:email and r.active "
        "and (r.auth_user_id is null or r.auth_user_id=u.id) and coalesce(s.is_active,true) "
        "and (u.invited_at is not null or u.raw_app_meta_data->>'libravoice_provisioning'='roster_v1') and u.email_confirmed_at is not null "
        "and (u.banned_until is null or u.banned_until<=now()))"), {"email":email})
    if eligible:
        try:
            async with httpx.AsyncClient(timeout=6) as client:
                await client.post(url+"/auth/v1/recover", params={"redirect_to":redirect},
                                  headers={"apikey":key}, json={"email":email})
        except httpx.HTTPError:
            pass  # The public response must not reveal which addresses reached Auth.
    return {"message":"If the account is eligible, check the institutional inbox for a recovery link."}


async def verify_password(email, password, *, staff=False):
    if len(password) < 12:
        raise HTTPException(401, "An individual institutional password of at least 12 characters is required.")
    url = os.getenv("SUPABASE_URL", "").rstrip("/")
    key = os.getenv("SUPABASE_PUBLISHABLE_KEY", "")
    if not url.startswith("https://") or not key:
        raise HTTPException(503, "Institutional sign-in is awaiting configuration.")
    try:
        async with httpx.AsyncClient(timeout=6) as client:
            response = await client.post(url+"/auth/v1/token", params={"grant_type":"password"},
                headers={"apikey":key}, json={"email":email, "password":password})
            if response.status_code in {400, 401, 403}:
                raise HTTPException(401, "Invalid institutional email or password.")
            if response.status_code == 429:
                raise HTTPException(429, "Too many sign-in attempts.")
            response.raise_for_status()
            user = response.json()["user"]
    except (httpx.HTTPError, ValueError, KeyError, TypeError):
        raise HTTPException(503, "Institutional sign-in is unavailable.") from None
    if not (isinstance(user, dict) and isinstance(user.get("id"), str) and user["id"]
            and user.get("email_confirmed_at") and (staff or user.get("invited_at") or
                (user.get("app_metadata") or {}).get("libravoice_provisioning") == "roster_v1")
            and isinstance(user.get("email"), str) and user["email"].casefold() == email):
        raise HTTPException(403, "An activated institutional invitation is required.")
    return user["id"]


async def institutional_account(db, email, password):
    email = email.strip().lower()
    if "@" not in email:
        email = db.scalar(text("select email from libravoice_private.roster "
            "where registration_number=:registration and active"), {"registration":email.upper()}) or ""
    if not email.endswith("@pvpsit.ac.in"):
        raise HTTPException(401, "Invalid institutional email or password.")
    local = db.scalar(select(StudentAccount).from_statement(text("select s.* from libravoice_private.roster r "
        "join libravoice_private.student_accounts s using(registration_number) "
        "join libravoice_private.in_person_activation a using(registration_number) "
        "join auth.users u on u.id=r.auth_user_id and lower(u.email)=r.email "
        "where r.email=:email and r.active and s.is_active and a.activated_at is not null "
        "and u.email_confirmed_at is null and (u.banned_until is null or u.banned_until<=now())")).params(email=email))
    if local:
        from auth import hash_password
        if len(password)<12 or not secrets.compare_digest(hash_password(password,bytes.fromhex(local.password_salt)),local.password_hash):
            raise HTTPException(401,"Invalid institutional login.")
        return local
    user_id = await verify_password(email, password)
    registration = db.scalar(text("update libravoice_private.roster set auth_user_id=:uid "
                                  "where email=:email and active and "
                                  "(auth_user_id is null or auth_user_id=:uid) returning registration_number"),
                             {"email":email, "uid":user_id})
    if not registration:
        raise HTTPException(403, "Institutional access is unavailable.")
    # The local record stores no Supabase password or session credentials.
    db.execute(insert(StudentAccount).values(registration_number=registration,
        password_salt=secrets.token_hex(16), password_hash="external", must_change_password=False,
        is_active=True).on_conflict_do_nothing(index_elements=["registration_number"]))
    account = db.scalar(select(StudentAccount).where(StudentAccount.registration_number == registration))
    if not account or not account.is_active:
        db.rollback()
        raise HTTPException(403, "Institutional access is unavailable.")
    account.must_change_password = False  # Verified individual Supabase password grant.
    db.commit()
    return account
