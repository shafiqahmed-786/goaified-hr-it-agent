-- Schema for the HR/IT helpdesk demo. All data is synthetic.
CREATE EXTENSION IF NOT EXISTS vector;

CREATE TABLE IF NOT EXISTS employees (
    employee_id              text PRIMARY KEY CHECK (employee_id ~ '^E[0-9]{3,6}$'),
    department               text NOT NULL,
    leave_balance_days       numeric(5, 1) NOT NULL CHECK (leave_balance_days >= 0),
    annual_leave_entitlement numeric(5, 1) NOT NULL CHECK (annual_leave_entitlement >= 0)
);

CREATE SEQUENCE IF NOT EXISTS helpdesk_ticket_seq START 1001;

CREATE TABLE IF NOT EXISTS helpdesk_tickets (
    ticket_id   text PRIMARY KEY DEFAULT ('HD-' || nextval('helpdesk_ticket_seq')),
    employee_id text REFERENCES employees (employee_id),
    title       text NOT NULL CHECK (char_length(title) BETWEEN 3 AND 120),
    description text NOT NULL CHECK (char_length(description) BETWEEN 3 AND 2000),
    category    text NOT NULL CHECK (category IN ('hardware', 'software', 'network', 'access', 'security', 'other')),
    priority    text NOT NULL CHECK (priority IN ('low', 'medium', 'high', 'critical')),
    status      text NOT NULL DEFAULT 'open',
    created_at  timestamptz NOT NULL DEFAULT now()
);

-- 1536 matches text-embedding-3-small. The offline test embedder uses the same width.
CREATE TABLE IF NOT EXISTS policy_chunks (
    id        bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    content   text NOT NULL,
    embedding vector(1536) NOT NULL,
    source    text NOT NULL,
    section   text NOT NULL,
    metadata  jsonb NOT NULL DEFAULT '{}'::jsonb
);

CREATE INDEX IF NOT EXISTS policy_chunks_embedding_idx
    ON policy_chunks USING hnsw (embedding vector_cosine_ops);
