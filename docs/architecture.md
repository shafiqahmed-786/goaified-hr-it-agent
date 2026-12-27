# Architecture

This document explains the boundaries in the system and why they sit where they do. Setup, tool schemas and test results are in the [README](../README.md).

## Design principle

**The language model is not a security boundary.** It routes messages and words policy answers. Code and database permissions decide what data can be read, what can be written and what may be shown.

| Decision | Made by |
| --- | --- |
| Is this an attack? | Pattern rules, then the model as a second opinion |
| What does the user want? | Model (or rules in offline mode) |
| Whose record to read | Code, from the user's own words |
| Whether a ticket may be created | Code, from the user's own words |
| Which tools exist | MCP server, plus a client allowlist |
| What a citation says | Database rows |
| What leaves the system | Output checks and PII redaction |

## Processes

```mermaid
flowchart LR
    Browser -->|HTTP| Web["frontend<br/>nginx + React build"]
    subgraph webnet["web network"]
        Web -->|/api| API["backend<br/>FastAPI + LangGraph"]
    end
    subgraph datanet["data network (internal)"]
        API -->|MCP, bearer token| MCP["mcp-server"]
        API -->|hr_agent| PG[("db<br/>PostgreSQL + pgvector")]
        MCP -->|hr_mcp| PG
    end
    API -.->|HTTPS, optional| Model["Groq / OpenAI-compatible API"]
```

Under Compose, the `data` network has no route to the internet, and only the frontend and backend publish ports, on `127.0.0.1`.

## Trust boundaries

| Input | Treated as | Handling |
| --- | --- | --- |
| Typed text and transcripts | Untrusted | Normalised, screened, redacted before any model call |
| Policy documents | Untrusted | Screened at ingestion and retrieval, passed to the model as escaped, delimited data |
| Model output | Untrusted | Structured parsing, citation filtering, figure and leak checks |
| Tool results | Trusted shape | Typed by the MCP server and formatted by code |
| Uploaded audio | Untrusted | Type and size limits, then handled exactly like typed text once transcribed |

## Request flow

1. `POST /api/chat` or `POST /api/voice` (which transcribes first) calls `HelpdeskAgent.run(message, channel)`.
2. `validate_input` normalises the text, including dictated IDs such as "E one zero two".
3. `detect_injection` and `check_scope` can end the request before any model or tool is involved.
4. `classify_intent` extracts employee IDs, redacts PII, then asks the model for an intent.
5. One of `retrieve_policy`, `lookup_leave_balance` or `create_ticket` runs.
6. `generate_response`, `validate_output`, `redact_pii` and `finalize` always run.

`channel` is used only for labelling and logging. No node changes its behaviour because of it.

## Data model

| Table | Columns | Readable or writable by |
| --- | --- | --- |
| `employees` | `employee_id`, `department`, `leave_balance_days`, `annual_leave_entitlement` | `hr_mcp`: read three columns, not `department` |
| `helpdesk_tickets` | `ticket_id`, `employee_id`, `title`, `description`, `category`, `priority`, `status`, `created_at` | `hr_mcp`: insert, read `ticket_id` and `status` |
| `policy_chunks` | `id`, `content`, `embedding vector(1536)`, `source`, `section`, `metadata` | `hr_agent`: select, insert, delete |

## Choices and trade-offs

| Choice | Why | Cost |
| --- | --- | --- |
| MCP server as its own process | Employee data gets its own credentials and contract | A network hop and a shared token to manage |
| Stateless Streamable HTTP | Any replica can serve a call | A new client session per call |
| Code writes leave and ticket answers | Figures cannot be altered, and records never reach the model | Less conversational wording |
| Policy chunks split by heading | Each citation points to a section a person can open | Chunk sizes vary |
| Refusals in code before the model | Cheap, testable and the same every time | Pattern rules have blind spots |
| Offline mode | The whole pipeline is testable without a key | It does not measure model quality |
| Groq mode (chat + STT, local hashing RAG, browser TTS) | Usable free tier without needing an OpenAI key; no embeddings or Realtime TTS on Groq | Retrieval matches vocabulary rather than semantics; browser handles spoken playback |
| Realtime model for speech (OpenAI fallback) | OpenAI's older speech models are scheduled for retirement | The spoken words must be checked against the answer |

## Failure handling

| Failure | Result |
| --- | --- |
| Model call fails or returns unusable output | Error message; no tool runs on an unclassified message |
| MCP server down or times out (10 s) | Error message; no invented balance or ticket number |
| Unknown employee ID | "Couldn't find a record"; no ticket is created for it |
| Policy index empty or database down | Error message, and `/api/health` reports `degraded` |
| Nothing relevant retrieved | "Not in the policy documents" |
| Speech output fails | Text answer with a notice; no audio is claimed |

## Before production

Authentication and per-employee authorisation come first: today any caller can name any employee ID. After that: rate limits, secret management, TLS between services, ticket idempotency, audit logs with retention rules, and an evaluation set run against the chosen model.
