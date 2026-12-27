import { useState } from "react";
import { canSpeak, speak, stopSpeaking } from "../speech";
import type { AgentMessage, Reply } from "../types";
import { AnswerTrail } from "./AnswerTrail";
import { Icon, type IconName } from "./Icon";

function badge(reply: Reply): { label: string; icon: IconName; tone: string } {
  switch (reply.status) {
    case "blocked":
      return { label: "Request blocked", icon: "shield", tone: "danger" };
    case "out_of_scope":
      return { label: "Outside HR and IT", icon: "info", tone: "warn" };
    case "unanswerable":
      return { label: "Not in the policy documents", icon: "info", tone: "muted" };
    case "needs_info":
      return { label: "One more detail needed", icon: "info", tone: "info" };
    case "invalid":
      return { label: "Couldn't read that", icon: "info", tone: "muted" };
    case "error":
      return { label: "Something went wrong", icon: "alert", tone: "danger" };
  }
  if (reply.answer_type === "employee_record") return { label: "From the employee database", icon: "database", tone: "record" };
  if (reply.answer_type === "ticket") return { label: "Ticket created", icon: "ticket", tone: "success" };
  return { label: "From company policy", icon: "book", tone: "info" };
}

/** Plain-text answers: blank lines separate blocks, "- " lines form a list. React escapes the text. */
function AnswerText({ text }: { text: string }) {
  return (
    <>
      {text.split(/\n\s*\n/).map((block, index) => {
        const lines = block.split("\n");
        const lead = lines.filter((line) => !line.startsWith("- "));
        const items = lines.filter((line) => line.startsWith("- "));
        return (
          <div className="answer-block" key={index}>
            {lead.length > 0 && <p>{lead.join(" ")}</p>}
            {items.length > 0 && (
              <ul>
                {items.map((item, itemIndex) => (
                  <li key={itemIndex}>{item.slice(2)}</li>
                ))}
              </ul>
            )}
          </div>
        );
      })}
    </>
  );
}

function BrowserSpeechButton({ text, label }: { text: string; label: string }) {
  const [speaking, setSpeaking] = useState(false);
  if (!canSpeak()) return null;
  return (
    <button
      type="button"
      className="text-button"
      onClick={() => {
        if (speaking) {
          stopSpeaking();
          setSpeaking(false);
        } else {
          setSpeaking(true);
          speak(text, () => setSpeaking(false));
        }
      }}
    >
      <Icon name={speaking ? "stop" : "play"} size={14} />
      {speaking ? "Stop" : label}
    </button>
  );
}

interface Props {
  message: AgentMessage;
  selected: boolean;
  onSelect: () => void;
}

export function AgentBubble({ message, selected, onSelect }: Props) {
  const { reply } = message;
  const { label, icon, tone } = badge(reply);
  const [open, setOpen] = useState(false);

  return (
    <article className={`bubble agent tone-${tone}${selected ? " selected" : ""}`}>
      <header className="badge">
        <Icon name={icon} size={15} />
        {label}
      </header>
      <AnswerText text={reply.answer} />

      {reply.sources.map((source) => (
        <p className="citation" key={`${source.source}/${source.section}`}>
          <Icon name="book" size={14} />
          <span>
            Source: {source.source} — {source.section}
          </span>
        </p>
      ))}
      {reply.tool_calls.map((call) => (
        <p className="citation" key={call.name}>
          <Icon name="database" size={14} />
          <span>
            MCP tool <code>{call.name}</code> {call.status === "success" ? "ran" : "did not succeed"}
          </span>
        </p>
      ))}

      {message.audioUrl && (
        // The answer text above is the transcript of this audio.
        <audio controls autoPlay src={message.audioUrl} />
      )}
      {message.audioError && <p className="audio-error" role="status">{message.audioError}</p>}

      <footer>
        {(message.browserSpeech || message.audioError) && (
          <BrowserSpeechButton text={reply.answer} label="Play with browser voice" />
        )}
        <button type="button" className="text-button trail-wide" onClick={onSelect} aria-pressed={selected}>
          How this was answered
        </button>
        <button type="button" className="text-button trail-narrow" onClick={() => setOpen(!open)} aria-expanded={open}>
          {open ? "Hide details" : "How this was answered"}
        </button>
      </footer>
      {open && (
        <div className="trail-narrow">
          <AnswerTrail reply={reply} />
        </div>
      )}
    </article>
  );
}
