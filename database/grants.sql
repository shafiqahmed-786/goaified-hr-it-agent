-- Least-privilege grants. Roles hr_agent and hr_mcp must already exist.
GRANT USAGE ON SCHEMA public TO hr_agent, hr_mcp;

-- The backend (LangGraph agent) can only touch the RAG table. It cannot read employees or tickets.
GRANT SELECT, INSERT, DELETE ON policy_chunks TO hr_agent;

-- The MCP server can read exactly the leave columns and file tickets. It cannot read departments,
-- ticket descriptions or policy text, and cannot update or delete anything.
GRANT SELECT (employee_id, leave_balance_days, annual_leave_entitlement) ON employees TO hr_mcp;
GRANT INSERT (employee_id, title, description, category, priority) ON helpdesk_tickets TO hr_mcp;
GRANT SELECT (ticket_id, status) ON helpdesk_tickets TO hr_mcp;
GRANT USAGE ON SEQUENCE helpdesk_ticket_seq TO hr_mcp;
