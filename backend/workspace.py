"""Student-owned bookshelf and suggestion notifications."""
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import ForeignKey, String, select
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
