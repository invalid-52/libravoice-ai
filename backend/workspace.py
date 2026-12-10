"""Student-owned bookshelf and suggestion notifications."""
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import ForeignKey, String, UniqueConstraint, select
from pydantic import BaseModel, ConfigDict, Field, field_validator
from typing import Literal
from urllib.parse import urlsplit
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.orm import Mapped, Session, mapped_column
from auth import require_registered_student
from database import Base, get_db
from models import Book, BookSuggestion

router = APIRouter(prefix="/api/student", tags=["Student workspace"])


class Bookmark(Base):
    __tablename__ = "bookmarks"
    owner: Mapped[str] = mapped_column(ForeignKey("student_accounts.registration_number"), primary_key=True)
    book_id: Mapped[int] = mapped_column(ForeignKey("books.id", ondelete="CASCADE"), primary_key=True)


class Notification(Base):
    __tablename__ = "notifications"
    id: Mapped[int] = mapped_column(primary_key=True)
    suggestion_id: Mapped[int] = mapped_column(ForeignKey("book_suggestions.id"), index=True)
    message: Mapped[str] = mapped_column(String(512))
    unread: Mapped[bool] = mapped_column(default=True)


class ReadingEntry(Base):
    __tablename__ = "reading_entries"
    __table_args__ = (UniqueConstraint("owner","url"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    owner: Mapped[str] = mapped_column(ForeignKey("student_accounts.registration_number"),index=True)
    url: Mapped[str] = mapped_column(String(1024))
    title: Mapped[str] = mapped_column(String(400))
    collection: Mapped[str] = mapped_column(String(100),default="My reading list")
    status: Mapped[str] = mapped_column(String(16),default="Saved")
    notes: Mapped[str] = mapped_column(String(2000),default="")


class ReadingResource(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)
    title: str = Field(min_length=1,max_length=400)
    url: str = Field(max_length=1024)

    @field_validator("url")
    @classmethod
    def catalog_link(cls, value):
        parsed = urlsplit(value)
        hosts = {"openlibrary.org","www.gutenberg.org","books.google.com","archive.org","www.loc.gov"}
        if parsed.scheme != "https" or parsed.netloc not in hosts or "\\" in value or any(ord(c)<32 for c in value):
            raise ValueError("Choose a digital catalogue link.")
        return value


class ReadingUpdate(BaseModel):
    collection: str = Field(min_length=1,max_length=100)
    status: Literal["Saved","Reading","Completed"]
    notes: str = Field(max_length=2000)


@router.get("/reading")
def reading(student=Depends(require_registered_student), db: Session=Depends(get_db)):
    rows = db.scalars(select(ReadingEntry).where(ReadingEntry.owner==student)
                      .order_by(ReadingEntry.collection,ReadingEntry.title))
    return [{"id":r.id,"title":r.title,"url":r.url,"collection":r.collection,"status":r.status,"notes":r.notes}
            for r in rows]


@router.post("/reading")
def save_reading(resource: ReadingResource, student=Depends(require_registered_student), db: Session=Depends(get_db)):
    insert = pg_insert if db.get_bind().dialect.name=="postgresql" else sqlite_insert
    db.execute(insert(ReadingEntry).values(owner=student,**resource.model_dump())
               .on_conflict_do_nothing(index_elements=["owner","url"]))
    db.commit()
    return {"saved":True}


def owned_entry(entry_id,student,db):
    row=db.scalar(select(ReadingEntry).where(ReadingEntry.id==entry_id,ReadingEntry.owner==student).with_for_update())
    if not row:
        raise HTTPException(404,"Reading entry not found.")
    return row


@router.patch("/reading/{entry_id}")
def edit_reading(entry_id:int, payload:ReadingUpdate, student=Depends(require_registered_student),db:Session=Depends(get_db)):
    row=owned_entry(entry_id,student,db)
    row.collection, row.status, row.notes = payload.collection.strip(), payload.status, payload.notes
    if not row.collection:
        raise HTTPException(422,"Enter a reading list name.")
    db.commit()
    return {"updated":True}


@router.delete("/reading/{entry_id}")
def delete_reading(entry_id:int, student=Depends(require_registered_student),db:Session=Depends(get_db)):
    db.delete(owned_entry(entry_id,student,db))
    db.commit()
    return {"removed":True}


@router.get("/bookmarks")
def bookshelf(student=Depends(require_registered_student), db: Session = Depends(get_db)):
    books = db.scalars(select(Book).join(Bookmark).where(Bookmark.owner == student).order_by(Book.title))
    return [{"id": b.id, "title": b.title, "author": b.author} for b in books]


@router.put("/bookmarks/{book_id}")
def save(book_id: int, student=Depends(require_registered_student), db: Session = Depends(get_db)):
    if db.get(Book, book_id) is None:
        raise HTTPException(404, "Book not found.")
    insert = pg_insert if db.get_bind().dialect.name == "postgresql" else sqlite_insert
    db.execute(insert(Bookmark).values(owner=student, book_id=book_id).on_conflict_do_nothing())
    db.commit()
    return {"saved": True}


@router.delete("/bookmarks/{book_id}")
def remove(book_id: int, student=Depends(require_registered_student), db: Session = Depends(get_db)):
    entry = db.get(Bookmark, (student, book_id))
    if entry:
        db.delete(entry)
        db.commit()
    return {"saved": False}


def owned_notifications(student):
    return select(Notification).join(BookSuggestion).where(BookSuggestion.registration_number == student)


@router.get("/notifications")
def notifications(student=Depends(require_registered_student), db: Session = Depends(get_db)):
    rows = db.scalars(owned_notifications(student).order_by(Notification.id.desc()).limit(100))
    return [{"id": r.id, "message": r.message, "unread": r.unread} for r in rows]


@router.patch("/notifications/{notification_id}")
def mark_read(notification_id: int, student=Depends(require_registered_student), db: Session = Depends(get_db)):
    row = db.scalar(owned_notifications(student).where(Notification.id == notification_id))
    if row is None:
        raise HTTPException(404, "Notification not found.")
    row.unread = False
    db.commit()
    return {"unread": False}
