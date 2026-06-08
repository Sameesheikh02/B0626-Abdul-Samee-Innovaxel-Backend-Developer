from datetime import datetime, timezone
from typing import List, Literal

from fastapi import Depends, FastAPI, HTTPException, status
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError, OperationalError
from sqlalchemy.orm import Session

from database import Base, engine, get_db
from models import Event, Registration
from schemas import EventCreate, EventOut, RegistrationCreate, RegistrationOut

app = FastAPI(title="Event Registration System API")

Base.metadata.create_all(bind=engine)


def normalize_datetime(dt: datetime) -> datetime:
    if dt.tzinfo is not None:
        return dt.astimezone(timezone.utc).replace(tzinfo=None)
    return dt


def current_utc_naive() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


def normalize_name(value: str) -> str:
    return value.strip()


def normalize_username(value: str) -> str:
    return value.strip().lower()


def begin_immediate_transaction(db: Session) -> None:
    """
    SQLite-specific write lock to reduce race conditions during registration.
    If a transaction is already open, roll it back first so BEGIN IMMEDIATE
    can be issued cleanly.
    """
    if db.in_transaction():
        db.rollback()
    db.connection().exec_driver_sql("BEGIN IMMEDIATE")


@app.post("/events", response_model=EventOut, status_code=status.HTTP_201_CREATED)
def create_event(payload: EventCreate, db: Session = Depends(get_db)):
    event_date = normalize_datetime(payload.event_date)
    if event_date <= current_utc_naive():
        raise HTTPException(status_code=400, detail="Event date must be in the future")

    event = Event(
        name=normalize_name(payload.name),
        total_seats=payload.total_seats,
        event_date=event_date,
    )

    try:
        db.add(event)
        db.commit()
        db.refresh(event)

        return EventOut(
            id=event.id,
            name=event.name,
            total_seats=event.total_seats,
            event_date=event.event_date,
            created_at=event.created_at,
            total_registrations=0,
            available_seats=event.total_seats,
        )
    except IntegrityError:
        db.rollback()
        raise HTTPException(status_code=409, detail="Event name must be unique")


@app.get("/events", response_model=List[EventOut])
def view_events(
    upcoming_only: bool = False,
    sort_by_date: Literal["asc", "desc"] = "asc",
    db: Session = Depends(get_db),
):
    active_regs = (
        select(
            Registration.event_id,
            func.count(Registration.id).label("total_regs"),
        )
        .where(Registration.status == "active")
        .group_by(Registration.event_id)
        .subquery()
    )

    stmt = (
        select(
            Event,
            func.coalesce(active_regs.c.total_regs, 0).label("total_registrations"),
        )
        .outerjoin(active_regs, Event.id == active_regs.c.event_id)
    )

    if upcoming_only:
        stmt = stmt.where(Event.event_date >= current_utc_naive())

    if sort_by_date == "desc":
        stmt = stmt.order_by(Event.event_date.desc())
    else:
        stmt = stmt.order_by(Event.event_date.asc())

    results = db.execute(stmt).all()

    response = []
    for event, total_regs in results:
        response.append(
            EventOut(
                id=event.id,
                name=event.name,
                total_seats=event.total_seats,
                event_date=event.event_date,
                created_at=event.created_at,
                total_registrations=total_regs,
                available_seats=max(event.total_seats - total_regs, 0),
            )
        )

    return response


@app.post(
    "/events/{event_id}/register",
    response_model=RegistrationOut,
    status_code=status.HTTP_201_CREATED,
)
def register_user(event_id: int, payload: RegistrationCreate, db: Session = Depends(get_db)):
    try:
        begin_immediate_transaction(db)

        event = db.scalar(select(Event).where(Event.id == event_id))
        if not event:
            db.rollback()
            raise HTTPException(status_code=404, detail="Event not found")

        if normalize_datetime(event.event_date) <= current_utc_naive():
            db.rollback()
            raise HTTPException(status_code=400, detail="Cannot register for a past event")

        active_count = db.scalar(
            select(func.count())
            .select_from(Registration)
            .where(
                Registration.event_id == event_id,
                Registration.status == "active",
            )
        ) or 0

        if active_count >= event.total_seats:
            db.rollback()
            raise HTTPException(status_code=409, detail="Event is full")

        registration = Registration(
            event_id=event_id,
            user_name=normalize_username(payload.user_name),
            status="active",
            registered_at=current_utc_naive(),
        )

        db.add(registration)
        db.commit()
        db.refresh(registration)
        return registration

    except IntegrityError:
        db.rollback()
        raise HTTPException(status_code=409, detail="Duplicate registration request")

    except OperationalError:
        db.rollback()
        raise HTTPException(status_code=503, detail="Database is busy, please retry")


@app.delete("/events/{event_id}/registrations/{user_name}", response_model=RegistrationOut)
def cancel_registration(event_id: int, user_name: str, db: Session = Depends(get_db)):
    normalized_user_name = normalize_username(user_name)

    registration = db.scalar(
        select(Registration).where(
            Registration.event_id == event_id,
            Registration.user_name == normalized_user_name,
            Registration.status == "active",
        )
    )

    if not registration:
        raise HTTPException(status_code=404, detail="Active registration not found")

    registration.status = "cancelled"
    registration.cancelled_at = current_utc_naive()

    db.commit()
    db.refresh(registration)
    return registration