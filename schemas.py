from datetime import datetime
from pydantic import BaseModel, ConfigDict, Field, field_validator

class EventCreate(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    total_seats: int = Field(gt=0)
    event_date: datetime = Field(json_schema_extra={"example": "2026-06-15T12:00:00Z"})

    # Automatically strip whitespace during input validation
    @field_validator("name", mode="before")
    def strip_name(cls, v: str) -> str:
        return v.strip() if isinstance(v, str) else v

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

    @field_validator("user_name", mode="before")
    def strip_username(cls, v: str) -> str:
        return v.strip().lower() if isinstance(v, str) else v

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