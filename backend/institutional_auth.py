"""Verify institutional password grants and map invited identities to the private roster."""
import os
import secrets
import httpx
from fastapi import HTTPException
from sqlalchemy import select, text
from sqlalchemy.dialects.postgresql import insert
from models import StudentAccount


async def verify_password(email, password):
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
    if not (user.get("email_confirmed_at") and user.get("invited_at") and
            user.get("email", "").casefold() == email):
        raise HTTPException(403, "An activated institutional invitation is required.")
    return user["id"]


async def institutional_account(db, email, password):
    email = email.strip().lower()
    if not email.endswith("@pvpsit.ac.in"):
        raise HTTPException(401, "Invalid institutional email or password.")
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
    db.commit()
    account = db.scalar(select(StudentAccount).where(StudentAccount.registration_number == registration))
    if not account or not account.is_active:
        raise HTTPException(403, "Institutional access is unavailable.")
    return account
