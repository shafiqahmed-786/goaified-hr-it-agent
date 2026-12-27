"""Ticket creation. The only write the agent can cause."""

from mcp_server.db import Database
from mcp_server.tools.schemas import TicketCreated


async def insert_ticket(
    db: Database,
    *,
    employee_id: str | None,
    title: str,
    description: str,
    category: str,
    priority: str,
) -> TicketCreated:
    pool = await db.pool()
    row = await pool.fetchrow(
        "INSERT INTO helpdesk_tickets (employee_id, title, description, category, priority) "
        "VALUES ($1, $2, $3, $4, $5) RETURNING ticket_id, status",
        employee_id,
        title,
        description,
        category,
        priority,
    )
    return TicketCreated(
        ticket_id=row["ticket_id"],
        status=row["status"],
        message=f"Ticket {row['ticket_id']} was created with {priority} priority.",
    )
