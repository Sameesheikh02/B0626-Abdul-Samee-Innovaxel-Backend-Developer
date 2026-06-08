from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field


class EventCreate(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    total_seats: int = Field(gt=0)
    event_date: datetime


class EventOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str
    total_seats: int
    event_date: datetime
    created_at: datetime
    total_registrations: int
    available_seats: int


class RegistrationCreate(BaseModel):
    user_name: str = Field(min_length=1, max_length=200)


class RegistrationOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    event_id: int
    user_name: str
    status: str
    registered_at: datetime
    cancelled_at: datetime | None = None


class MessageResponse(BaseModel):
    message: str