from datetime import datetime, timezone
from typing import Literal

from fastapi import Depends, FastAPI, HTTPException, status
from sqlalchemy import func, select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from database import Base, engine, get_db
from models import Event, Registration
from schemas import (
    EventCreate,
    EventOut,
    MessageResponse,
    RegistrationCreate,
    RegistrationOut,
)

app = FastAPI(title="Event Registration System API")


# Create tables when app starts
Base.metadata.create_all(bind=engine)


def normalize_datetime(dt: datetime) -> datetime:
    """
    Convert timezone-aware datetime to naive UTC datetime.
    Keep naive datetimes as-is.
    """
    if dt.tzinfo is not None:
        return dt.astimezone(timezone.utc).replace(tzinfo=None)
    return dt


def current_utc_naive() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


def get_active_registration_count(db: Session, event_id: int) -> int:
    count = db.scalar(
        select(func.count())
        .select_from(Registration)
        .where(
            Registration.event_id == event_id,
            Registration.status == "active",
        )
    )
    return int(count or 0)


def event_to_out(db: Session, event: Event) -> EventOut:
    active_count = get_active_registration_count(db, event.id)
    return EventOut(
        id=event.id,
        name=event.name,
        total_seats=event.total_seats,
        event_date=event.event_date,
        created_at=event.created_at,
        total_registrations=active_count,
        available_seats=max(event.total_seats - active_count, 0),
    )


@app.get("/", response_model=MessageResponse)
def root():
    return {"message": "Event Registration System API is running"}


@app.post("/events", response_model=EventOut, status_code=status.HTTP_201_CREATED)
def create_event(payload: EventCreate, db: Session = Depends(get_db)):
    name = payload.name.strip()
    if not name:
        raise HTTPException(status_code=400, detail="Event name cannot be empty")

    event_date = normalize_datetime(payload.event_date)
    if event_date <= current_utc_naive():
        raise HTTPException(status_code=400, detail="Event date must be in the future")

    existing_event = db.scalar(select(Event).where(Event.name == name))
    if existing_event:
        raise HTTPException(status_code=409, detail="Event name must be unique")

    event = Event(
        name=name,
        total_seats=payload.total_seats,
        event_date=event_date,
    )

    try:
        db.add(event)
        db.commit()
        db.refresh(event)
        return event_to_out(db, event)
    except IntegrityError:
        db.rollback()
        raise HTTPException(status_code=409, detail="Event name must be unique")


@app.get("/events", response_model=list[EventOut])
def list_events(
    upcoming_only: bool = False,
    sort_order: Literal["asc", "desc"] = "asc",
    db: Session = Depends(get_db),
):
    stmt = select(Event)

    if upcoming_only:
        stmt = stmt.where(Event.event_date >= current_utc_naive())

    if sort_order == "asc":
        stmt = stmt.order_by(Event.event_date.asc())
    else:
        stmt = stmt.order_by(Event.event_date.desc())

    events = db.scalars(stmt).all()
    return [event_to_out(db, event) for event in events]


@app.post(
    "/events/{event_id}/register",
    response_model=RegistrationOut,
    status_code=status.HTTP_201_CREATED,
)
def register_user(event_id: int, payload: RegistrationCreate, db: Session = Depends(get_db)):
    user_name = payload.user_name.strip()
    if not user_name:
        raise HTTPException(status_code=400, detail="User name cannot be empty")

    try:
        # SQLite lock to reduce race condition / overbooking issues
        db.connection().exec_driver_sql("BEGIN IMMEDIATE")

        event = db.get(Event, event_id)
        if not event:
            db.rollback()
            raise HTTPException(status_code=404, detail="Event not found")

        if normalize_datetime(event.event_date) <= current_utc_naive():
            db.rollback()
            raise HTTPException(status_code=400, detail="Cannot register for a past event")

        active_count = get_active_registration_count(db, event_id)
        if active_count >= event.total_seats:
            db.rollback()
            raise HTTPException(status_code=409, detail="Event is full")

        duplicate = db.scalar(
            select(Registration).where(
                Registration.event_id == event_id,
                Registration.user_name == user_name,
                Registration.status == "active",
            )
        )
        if duplicate:
            db.rollback()
            raise HTTPException(status_code=409, detail="User already registered for this event")

        registration = Registration(
            event_id=event_id,
            user_name=user_name,
            status="active",
            registered_at=current_utc_naive(),
        )

        db.add(registration)
        db.commit()
        db.refresh(registration)
        return registration

    except HTTPException:
        raise
    except IntegrityError:
        db.rollback()
        raise HTTPException(status_code=409, detail="Duplicate registration request")
    except Exception:
        db.rollback()
        raise


@app.post("/events/{event_id}/cancel", response_model=RegistrationOut)
def cancel_registration(event_id: int, payload: RegistrationCreate, db: Session = Depends(get_db)):
    user_name = payload.user_name.strip()
    if not user_name:
        raise HTTPException(status_code=400, detail="User name cannot be empty")

    try:
        db.connection().exec_driver_sql("BEGIN IMMEDIATE")

        registration = db.scalar(
            select(Registration).where(
                Registration.event_id == event_id,
                Registration.user_name == user_name,
                Registration.status == "active",
            )
        )

        if not registration:
            db.rollback()
            raise HTTPException(status_code=404, detail="Active registration not found")

        registration.status = "cancelled"
        registration.cancelled_at = current_utc_naive()

        db.commit()
        db.refresh(registration)
        return registration

    except HTTPException:
        raise
    except Exception:
        db.rollback()
        raise