"""Student book suggestion centre and staff review endpoints."""
from datetime import datetime, timezone
from typing import Literal
from pydantic import BaseModel, ConfigDict, Field
from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session
from sqlalchemy import select
from auth import require_operator, require_registered_student
from database import get_db
from models import BookSuggestion, SuggestionDetails, SuggestionEvent
from isbn import isbn_forms
from workspace import Notification

student_router = APIRouter(prefix="/api/student", tags=["Student suggestions"])
admin_router = APIRouter(prefix="/api/admin", tags=["Book suggestions"])

class SuggestionCreate(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    title: str = Field(min_length=2, max_length=255)
    author: str = Field(default="", max_length=255)
    publisher: str | None = Field(default=None, min_length=1, max_length=180)
    reason: str = Field(min_length=10, max_length=2000)
    category: Literal["New book","Additional copies","New edition","Digital resource","Academic textbook",
                      "Research resource","Infrastructure","Catalogue correction","Unavailable resource",
                      "Application feature","General feedback"] = "New book"
    isbn: str | None = Field(default=None, max_length=20)
    edition: str | None = Field(default=None, max_length=80)
    course: str | None = Field(default=None, max_length=160)
    format: Literal["Print","Digital","Either"] = "Either"
    copies: int | None = Field(default=None, ge=1, le=100)
    relevance: str | None = Field(default=None, max_length=1000)
    comments: str | None = Field(default=None, max_length=1000)

class SuggestionDecision(BaseModel):
    status: str = Field(pattern="^(PENDING|UNDER_REVIEW|APPROVED|ORDERED|ADDED|REJECTED)$")
    admin_note: str | None = Field(default=None, max_length=2000)


class SuggestionCorrection(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")
    title: str = Field(min_length=2, max_length=255)
    reason: str = Field(min_length=10, max_length=2000)


def serialize(item: BookSuggestion):
    return {"id": item.id, "registration_number": item.registration_number,
            "title": item.title, "author": item.author, "publisher": item.publisher,
            "reason": item.reason, "status": item.status, "admin_note": item.admin_note,
            "created_at": item.created_at, "updated_at": item.updated_at,
            "history":[{"status":e.status, "note":e.note, "at":e.occurred_at} for e in item.history],
            "category": item.details.category if item.details else "New book",
            "fields": item.details.fields if item.details else {}}

@student_router.get("/suggestions")
def my_suggestions(student: str = Depends(require_registered_student), db: Session = Depends(get_db)):
    rows = db.scalars(select(BookSuggestion).where(BookSuggestion.registration_number == student)
                      .order_by(BookSuggestion.created_at.desc())).all()
    return [serialize(row) for row in rows]

@student_router.post("/suggestions", status_code=201)
def create_suggestion(payload: SuggestionCreate, student: str = Depends(require_registered_student),
                      db: Session = Depends(get_db)):
    item = BookSuggestion(registration_number=student, title=payload.title,
                          author=payload.author, publisher=payload.publisher, reason=payload.reason)
    db.add(item)
    item.details = SuggestionDetails(category=payload.category, fields=payload.model_dump(
        exclude={"category","title","author","publisher","reason"}, exclude_none=True))
    db.flush()
    db.add(SuggestionEvent(suggestion_id=item.id,status="PENDING"))
    db.add(Notification(suggestion_id=item.id,message=f"Submitted: {item.title}"))
    db.commit()
    db.refresh(item)
    return serialize(item)

@admin_router.get("/suggestions", dependencies=[Depends(require_operator)])
def all_suggestions(status_filter: str | None = Query(default=None, alias="status"),
                    db: Session = Depends(get_db)):
    query = select(BookSuggestion).order_by(BookSuggestion.created_at.desc())
    if status_filter and status_filter != "ALL": query = query.where(BookSuggestion.status == status_filter)
    return [serialize(row) for row in db.scalars(query).all()]

@admin_router.patch("/suggestions/{suggestion_id}", dependencies=[Depends(require_operator)])
def update_suggestion(suggestion_id: int, payload: SuggestionDecision, db: Session = Depends(get_db)):
    item = db.get(BookSuggestion, suggestion_id, with_for_update=True)
    if not item: raise HTTPException(404, "Suggestion not found.")
    if item.status == "WITHDRAWN":
        raise HTTPException(409, "The student withdrew this suggestion.")
    if item.status != payload.status or item.admin_note != payload.admin_note:
        db.add(SuggestionEvent(suggestion_id=item.id,status=payload.status,note=payload.admin_note))
        db.add(Notification(suggestion_id=item.id, message=f'{item.title}: {payload.status.replace("_", " ").lower()}'))
    item.status = payload.status
    item.admin_note = payload.admin_note
    item.updated_at = datetime.now(timezone.utc)
    db.commit()
    db.refresh(item)
    return serialize(item)


@student_router.patch("/suggestions/{suggestion_id}")
def correct_suggestion(suggestion_id: int, payload: SuggestionCorrection,
                       student=Depends(require_registered_student), db: Session=Depends(get_db)):
    item = db.scalar(select(BookSuggestion).where(BookSuggestion.id == suggestion_id,
                     BookSuggestion.registration_number == student).with_for_update())
    if item is None:
        raise HTTPException(404, "Suggestion not found.")
    if item.status != "PENDING":
        raise HTTPException(409, "Only pending suggestions can be edited.")
    if (item.title, item.reason) != (payload.title, payload.reason):
        item.title, item.reason = payload.title, payload.reason
        item.updated_at = datetime.now(timezone.utc)
        db.add(SuggestionEvent(suggestion_id=item.id,status=item.status,note="Edited by student."))
        db.commit()
    return serialize(item)


@student_router.post("/suggestions/{suggestion_id}/withdraw")
def withdraw(suggestion_id:int, student=Depends(require_registered_student), db:Session=Depends(get_db)):
    item = db.scalar(select(BookSuggestion).where(BookSuggestion.id==suggestion_id,
                     BookSuggestion.registration_number==student).with_for_update())
    if not item:
        raise HTTPException(404, "Suggestion not found.")
    if item.status != "PENDING":
        raise HTTPException(409, "Only pending suggestions can be withdrawn.")
    item.status = "WITHDRAWN"
    item.updated_at = datetime.now(timezone.utc)
    db.add(SuggestionEvent(suggestion_id=item.id,status=item.status))
    db.commit()
    return serialize(item)


@admin_router.get("/acquisitions/demand", dependencies=[Depends(require_operator)])
def acquisition_demand(db:Session=Depends(get_db)):
    groups = {}
    for item in db.scalars(select(BookSuggestion).where(
            BookSuggestion.status.not_in(["WITHDRAWN","REJECTED","ADDED"])).order_by(BookSuggestion.id)):
        details = item.details
        if details and details.category not in {"New book","Additional copies","New edition",
                "Digital resource","Academic textbook","Research resource"}:
            continue
        fields = details.fields if details else {}
        ids = isbn_forms(fields.get("isbn") or "")
        key = ids[:1] or tuple(" ".join(str(s or "").casefold().split()) for s in
                                (item.title,item.author,fields.get("edition")))
        group = groups.setdefault(key, {"title":item.title,"author":item.author,"students":set(),"requests":0})
        group["students"].add(item.registration_number)
        group["requests"] += 1
    rows = [{**value,"students":len(value["students"])} for value in groups.values()]
    return sorted(rows,key=lambda row:(-row["students"],row["title"].casefold()))
