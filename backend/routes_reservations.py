"""Demo reservation endpoints for Student Portal and Librarian Staff Portal."""

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session
from sqlalchemy import select
from datetime import datetime, timezone
from typing import Literal
from pydantic import BaseModel, AwareDatetime
from models import DemoReservation, BookCopy, Loan

from auth import require_operator, require_student
from database import get_db
from models import (
    ReservationCancelRequest,
    ReservationCreateRequest,
    ReservationDecisionRequest,
    ReservationResponse,
)
from reservations import (
    cancel_demo_reservation,
    create_demo_reservation,
    decide_demo_reservation,
    list_all_reservations,
    list_student_reservations,
)

student_res_router = APIRouter(prefix="/api/student", tags=["Student Demo Reservations"])
admin_res_router = APIRouter(prefix="/api/admin", tags=["Librarian Reservations"])


class CirculationUpdate(BaseModel):
    action: Literal["issue", "return", "renew"]
    due_at: AwareDatetime | None = None


@admin_res_router.post("/reservations/{reservation_id}/circulate", dependencies=[Depends(require_operator)])
def circulate(reservation_id: str, payload: CirculationUpdate, db: Session = Depends(get_db)):
    reservation = db.scalar(select(DemoReservation).where(
        DemoReservation.reservation_id == reservation_id).with_for_update())
    if not reservation:
        raise HTTPException(404, "Reservation not found.")
    copy = db.get(BookCopy, reservation.copy_id, with_for_update=True) if reservation.copy_id else None
    now = datetime.now(timezone.utc)
    if payload.action == "issue":
        if reservation.status != "CONFIRMED" or not copy or copy.availability_status != "RESERVED":
            raise HTTPException(409, "A confirmed reservation with an assigned copy is required.")
        if payload.due_at is None or payload.due_at <= now:
            raise HTTPException(422, "Select a future return deadline.")
        reservation.loan = Loan(issued_at=now, due_at=payload.due_at)
        reservation.status = copy.availability_status = "ISSUED"
    else:
        if reservation.status != "ISSUED" or not copy or copy.availability_status != "ISSUED" or not reservation.loan:
            raise HTTPException(409, "An issued loan is required.")
        if payload.action == "renew":
            previous = reservation.loan.due_at
            if previous.tzinfo is None:
                previous = previous.replace(tzinfo=timezone.utc)
            if payload.due_at is None or payload.due_at <= max(previous,now):
                raise HTTPException(422,"The renewal deadline must extend the current due date.")
            reservation.loan.due_at = payload.due_at
        else:
            reservation.loan.returned_at = now
            reservation.status = "RETURNED"
            copy.availability_status = "AVAILABLE"
    reservation.updated_at = now
    db.commit()
    return {"status": reservation.status}


@student_res_router.get("/reservations", response_model=list[ReservationResponse])
def get_my_demo_reservations(
    student_id: str = Depends(require_student),
    db: Session = Depends(get_db),
) -> list[dict]:
    """Return demo reservations belonging to the logged-in demo student."""
    return list_student_reservations(db, student_id=student_id)


@student_res_router.post(
    "/reservations",
    response_model=ReservationResponse,
    status_code=status.HTTP_201_CREATED,
)
def create_my_demo_reservation(
    payload: ReservationCreateRequest,
    student_id: str = Depends(require_student),
    db: Session = Depends(get_db),
) -> dict:
    """Create a demo reservation for an available book."""
    ok, result = create_demo_reservation(db, student_id=student_id, book_id=payload.book_id)
    if not ok:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=result.get("error", "Unable to create demo reservation."),
        )
    return result


@student_res_router.post(
    "/reservations/{reservation_id}/cancel",
    response_model=ReservationResponse,
)
def cancel_my_demo_reservation(
    reservation_id: str,
    payload: ReservationCancelRequest | None = None,
    student_id: str = Depends(require_student),
    db: Session = Depends(get_db),
) -> dict:
    """Cancel an active demo reservation belonging to the logged-in demo student."""
    ok, result = cancel_demo_reservation(
        db,
        reservation_id=reservation_id,
        actor_id=student_id,
        is_admin=False,
        reason=payload.reason if payload else None,
    )
    if not ok:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(result))
    return result  # type: ignore[return-value]


@admin_res_router.get(
    "/reservations",
    response_model=list[ReservationResponse],
    dependencies=[Depends(require_operator)],
)
def admin_list_demo_reservations(
    status_filter: str | None = Query(default=None, alias="status"),
    q: str | None = Query(default=None),
    db: Session = Depends(get_db),
) -> list[dict]:
    """List all demo reservations for librarian approval/rejection."""
    return list_all_reservations(db, status_filter=status_filter, search=q)


@admin_res_router.post(
    "/reservations/{reservation_id}/decision",
    response_model=ReservationResponse,
    dependencies=[Depends(require_operator)],
)
def admin_decide_demo_reservation(
    reservation_id: str,
    payload: ReservationDecisionRequest,
    db: Session = Depends(get_db),
) -> dict:
    """Approve (CONFIRMED + assign available copy) or reject (CANCELLED) a demo reservation."""
    ok, result = decide_demo_reservation(
        db,
        reservation_id=reservation_id,
        approve=payload.approve,
        copy_id=payload.copy_id,
        reason=payload.reason,
    )
    if not ok:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(result))
    return result  # type: ignore[return-value]
