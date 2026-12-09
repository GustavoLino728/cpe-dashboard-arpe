import uuid
from datetime import datetime
from pydantic import BaseModel, ConfigDict, EmailStr


class NotificationOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    user_id: uuid.UUID
    activity_id: uuid.UUID | None = None
    title: str
    content: str
    is_read: bool
    type: str
    created_at: datetime
    updated_at: datetime


class UnreadCountOut(BaseModel):
    count: int


class TestEmailIn(BaseModel):
    to_email: EmailStr | None = None


class TestEmailOut(BaseModel):
    status: str
    provider: str
    to_email: str
    message_id: str | None = None


class DeadlineCheckOut(BaseModel):
    checked: int
    alerts_sent: int
    skipped_duplicate: int
    skipped_no_recipients: int
    notifications_created: int
    emails_sent: int
    emails_failed: int
