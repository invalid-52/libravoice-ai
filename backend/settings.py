"""Production startup checks and transcript retention."""
import asyncio
import os
import re
from datetime import datetime, timedelta, timezone
from urllib.parse import urlsplit
from sqlalchemy import delete, select
from database import SessionLocal
from limits import positive_setting
from insights import CallInsights, IssueReview, SummaryJob
from models import CallTranscript


def validate_https_origins(origins):
    for origin in origins:
        url = urlsplit(origin)
        if (url.scheme != "https" or not url.hostname or url.username is not None
                or url.path or url.query or url.fragment or "*" in origin):
            raise RuntimeError("CORS_ORIGINS requires exact HTTPS frontend origins.")


def validate_config(origins):
    for key, default in (("MAX_CALL_SECONDS",600),("MAX_CONCURRENT_CALLS",4),("CHAT_REQUESTS_PER_MINUTE",20),("TRANSCRIPT_RETENTION_DAYS",30)):
        positive_setting(key,default)
    if os.getenv("APP_ENV") != "production":
        return
    for key in ("ADMIN_PASSWORD_HASH","CORS_ORIGINS"):
        if not os.getenv(key,"").strip():
            raise RuntimeError(f"Missing production setting: {key}")
    if not re.fullmatch(r"[0-9a-fA-F]{32}\$[0-9a-f]{128}", os.environ["ADMIN_PASSWORD_HASH"]):
        raise RuntimeError("Invalid administrator password hash format.")
    if not origins:
        raise RuntimeError("CORS_ORIGINS requires at least one HTTPS frontend origin.")
    validate_https_origins(origins)


def purge_expired():
    cutoff=datetime.now(timezone.utc)-timedelta(days=positive_setting("TRANSCRIPT_RETENTION_DAYS",30))
    with SessionLocal.begin() as db:
        db.execute(delete(SummaryJob).where(SummaryJob.created_at<cutoff))
        db.execute(delete(IssueReview).where(IssueReview.call_id.in_(select(CallInsights.call_id).where(CallInsights.created_at<cutoff))))
        db.execute(delete(CallInsights).where(CallInsights.created_at<cutoff))
        db.execute(delete(CallTranscript).where(CallTranscript.timestamp<cutoff))


async def retention_loop():
    while True:
        await asyncio.to_thread(purge_expired)
        await asyncio.sleep(3600)
