"""Read-only leave lookup."""

from mcp_server.db import Database
from mcp_server.tools.schemas import LeaveBalance


async def fetch_leave_balance(db: Database, employee_id: str) -> LeaveBalance | None:
    pool = await db.pool()
    row = await pool.fetchrow(
        "SELECT employee_id, leave_balance_days, annual_leave_entitlement "
        "FROM employees WHERE employee_id = $1",
        employee_id,
    )
    if row is None:
        return None
    return LeaveBalance(
        employee_id=row["employee_id"],
        remaining_leave_days=float(row["leave_balance_days"]),
        annual_leave_entitlement=float(row["annual_leave_entitlement"]),
    )
