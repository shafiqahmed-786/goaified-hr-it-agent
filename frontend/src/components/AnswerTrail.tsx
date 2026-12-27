import type { Reply } from "../types";
import { Icon } from "./Icon";

const STEP_NAMES: Record<string, string> = {
  validate_input: "Checked the input",
  detect_injection: "Screened for prompt injection",
  check_scope: "Checked it is HR or IT",
  classify_intent: "Worked out what you need",
  retrieve_policy: "Searched the policy documents",
  lookup_leave_balance: "Called the leave balance tool",
  create_ticket: "Called the ticket tool",
  generate_response: "Wrote the answer",
  validate_output: "Verified the answer",
  redact_pii: "Removed personal data",
  finalize: "Sent the response",
};

const TOOL_RESULT = { success: "Succeeded", not_found: "No matching record", error: "Failed" };

/** Where an answer came from and what the agent did to produce it. */
export function AnswerTrail({ reply }: { reply: Reply }) {
  const redacted = Object.entries(reply.redactions);
  return (
    <div className="trail">
      {reply.sources.length > 0 && (
        <section>
          <h3>Policy sources</h3>
          {reply.sources.map((source) => (
            <figure className="excerpt" key={`${source.source}/${source.section}`}>
              <figcaption>
                <strong>{source.section}</strong>
                <span>{source.source}</span>
              </figcaption>
              <blockquote>{source.excerpt}</blockquote>
            </figure>
          ))}
        </section>
      )}
      {reply.tool_calls.length > 0 && (
        <section>
          <h3>Tool calls over MCP</h3>
          {reply.tool_calls.map((call) => (
            <div className={`tool tool-${call.status}`} key={call.name}>
              <div className="tool-head">
                <Icon name="database" size={16} />
                <code>{call.name}</code>
                <span>{TOOL_RESULT[call.status]}</span>
              </div>
              <dl>
                {Object.entries(call.arguments).map(([key, value]) => (
                  <div key={key}>
                    <dt>{key}</dt>
                    <dd>{value}</dd>
                  </div>
                ))}
              </dl>
            </div>
          ))}
        </section>
      )}
      <section>
        <h3>Steps the agent took</h3>
        <ol className="steps">
          {reply.trace.map((node) => (
            <li key={node} title={node}>{STEP_NAMES[node] ?? node}</li>
          ))}
        </ol>
      </section>
      {redacted.length > 0 && (
        <p className="redaction-note">
          Personal data was redacted: {redacted.map(([type, count]) => `${count} ${type.toLowerCase()}`).join(", ")}.
        </p>
      )}
    </div>
  );
}
