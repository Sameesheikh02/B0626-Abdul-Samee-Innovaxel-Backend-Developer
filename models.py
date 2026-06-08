from sqlalchemy import Column, DateTime, ForeignKey, Index, Integer, String, func, text
from sqlalchemy.orm import relationship

from database import Base


class Event(Base):
    __tablename__ = "events"

    id = Column(Integer, primary_key=True, index=True)
    name = Column(String(200), nullable=False, unique=True, index=True)
    total_seats = Column(Integer, nullable=False)
    event_date = Column(DateTime, nullable=False, index=True)
    created_at = Column(DateTime, nullable=False, server_default=func.current_timestamp())

    registrations = relationship(
        "Registration",
        back_populates="event",
        cascade="all, delete-orphan",
    )


class Registration(Base):
    __tablename__ = "registrations"

    id = Column(Integer, primary_key=True, index=True)
    event_id = Column(Integer, ForeignKey("events.id"), nullable=False, index=True)
    user_name = Column(String(200), nullable=False, index=True)
    status = Column(String(20), nullable=False, default="active", index=True)
    registered_at = Column(DateTime, nullable=False, server_default=func.current_timestamp())
    cancelled_at = Column(DateTime, nullable=True)

    event = relationship("Event", back_populates="registrations")

    __table_args__ = (
        # Prevent duplicate ACTIVE registration for same user + event
        Index(
            "ix_unique_active_registration",
            "event_id",
            "user_name",
            unique=True,
            sqlite_where=text("status = 'active'"),
        ),
    )