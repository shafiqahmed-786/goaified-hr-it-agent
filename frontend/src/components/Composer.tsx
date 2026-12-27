import { useState, type FormEvent, type KeyboardEvent } from "react";
import type { VoiceMode } from "../hooks/useVoiceInput";
import { Icon } from "./Icon";

interface Props {
  busy: boolean;
  voiceMode: VoiceMode;
  recording: boolean;
  seconds: number;
  onSend: (text: string) => void;
  onStartRecording: () => void;
  onStopRecording: () => void;
  onCancelRecording: () => void;
}

const clock = (seconds: number) => `${Math.floor(seconds / 60)}:${String(seconds % 60).padStart(2, "0")}`;

export function Composer(props: Props) {
  const [draft, setDraft] = useState("");

  const submit = (event?: FormEvent) => {
    event?.preventDefault();
    const text = draft.trim();
    if (!text || props.busy) return;
    setDraft("");
    props.onSend(text);
  };

  const onKeyDown = (event: KeyboardEvent<HTMLTextAreaElement>) => {
    if (event.key === "Enter" && !event.shiftKey && !event.nativeEvent.isComposing) submit(event);
  };

  if (props.recording) {
    return (
      <div className="composer recording" role="status">
        <span className="pulse" aria-hidden="true" />
        <span className="recording-label">Listening {clock(props.seconds)}</span>
        <button type="button" className="text-button" onClick={props.onCancelRecording}>
          Cancel
        </button>
        <button type="button" className="primary" onClick={props.onStopRecording}>
          <Icon name="stop" />
          Stop and send
        </button>
      </div>
    );
  }

  return (
    <form className="composer" onSubmit={submit}>
      <button
        type="button"
        className="round"
        onClick={props.onStartRecording}
        disabled={props.busy || props.voiceMode === "none"}
        aria-label="Ask by voice"
        title={props.voiceMode === "none" ? "Voice is not available in this browser" : "Ask by voice"}
      >
        <Icon name="mic" />
      </button>
      <textarea
        value={draft}
        onChange={(event) => setDraft(event.target.value)}
        onKeyDown={onKeyDown}
        placeholder="Ask about leave, VPN or a ticket"
        aria-label="Your question"
        rows={1}
        maxLength={1000}
      />
      <button type="submit" className="primary" disabled={props.busy || !draft.trim()}>
        <Icon name="send" />
        <span>Send</span>
      </button>
    </form>
  );
}
