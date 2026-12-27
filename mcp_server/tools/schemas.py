"""Input constraints and output models for the two approved tools."""

from typing import Annotated, Literal

from pydantic import BaseModel, Field, StringConstraints

EmployeeId = Annotated[str, StringConstraints(pattern=r"^E[0-9]{3,6}$")]
TicketTitle = Annotated[str, StringConstraints(strip_whitespace=True, min_length=3, max_length=120)]
TicketDescription = Annotated[str, StringConstraints(strip_whitespace=True, min_length=3, max_length=2000)]
Category = Literal["hardware", "software", "network", "access", "security", "other"]
Priority = Literal["low", "medium", "high", "critical"]


class LeaveBalance(BaseModel):
    employee_id: str
    remaining_leave_days: float = Field(ge=0)
    annual_leave_entitlement: float = Field(ge=0)


class TicketCreated(BaseModel):
    ticket_id: str
    status: str
    message: str
