import { useCallback, useEffect, useRef, useState } from "react";
import { getHealth, sendMessage, sendRecording } from "./api";
import { AgentBubble } from "./components/AgentBubble";
import { AnswerTrail } from "./components/AnswerTrail";
import { Composer } from "./components/Composer";
import { useVoiceInput, type VoiceMode } from "./hooks/useVoiceInput";
import { canSpeak, recognitionConstructor, speak, stopSpeaking } from "./speech";
import type { AgentMessage, Health, Message } from "./types";

const EXAMPLES = [
  "What is the annual leave policy?",
  "How many leave days does E102 have left?",
  "How do I reset my password?",
  "How do I connect to the company VPN?",
  "Create a ticket for my laptop issue.",
];

const newId = () => `${Date.now()}-${Math.random().toString(36).slice(2, 8)}`;

function Status({ health }: { health: Health | null | undefined }) {
  if (health === undefined) return <ul className="status"><li>Connecting</li></ul>;
  if (health === null) return <ul className="status"><li className="down">Server unreachable</li></ul>;
  const mcp = health.mcp_tools.length > 0;
  return (
    <ul className="status">
      <li className={health.mode === "offline" ? "warn" : "up"}>
        {health.mode === "offline" ? "Offline test mode" : health.model}
      </li>
      <li className={mcp ? "up" : "down"}>{mcp ? "MCP connected" : "MCP unavailable"}</li>
      <li className={health.knowledge_base_chunks ? "up" : "down"}>
        {health.knowledge_base_chunks} policy sections
      </li>
    </ul>
  );
}

export default function App() {
  const [messages, setMessages] = useState<Message[]>([]);
  const [busy, setBusy] = useState<string | null>(null);
  const [health, setHealth] = useState<Health | null | undefined>(undefined);
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const end = useRef<HTMLDivElement>(null);

  useEffect(() => {
    const check = () => getHealth().then(setHealth, () => setHealth(null));
    void check();
    const timer = window.setInterval(check, 20_000);
    return () => window.clearInterval(timer);
  }, []);

  useEffect(() => {
    end.current?.scrollIntoView({ block: "end" });
  }, [messages, busy]);

  const add = useCallback((message: Message) => {
    setMessages((current) => [...current, message]);
    if (message.role === "agent") setSelectedId(message.id);
  }, []);

  const notify = useCallback((text: string) => add({ id: newId(), role: "notice", text }), [add]);

  const ask = useCallback(
    async (text: string, spoken = false) => {
      add({ id: newId(), role: "user", text, spoken });
      setBusy("Working on it");
      try {
        const reply = await sendMessage(text, spoken ? "voice" : "text");
        const browserSpeech = spoken && canSpeak();
        add({ id: newId(), role: "agent", reply, browserSpeech });
        if (browserSpeech) speak(reply.answer);
      } catch (error) {
        notify((error as Error).message);
      } finally {
        setBusy(null);
      }
    },
    [add, notify],
  );

  const onTranscript = useCallback((text: string) => void ask(text, true), [ask]);

  const onRecording = useCallback(
    async (audio: Blob) => {
      setBusy("Transcribing your question");
      try {
        const { transcript, audio_base64, audio_mime, audio_error, ...reply } = await sendRecording(audio);
        add({ id: newId(), role: "user", text: transcript, spoken: true });
        const browserSpeech = !audio_base64 && canSpeak();
        add({
          id: newId(),
          role: "agent",
          reply,
          audioUrl: audio_base64 ? `data:${audio_mime};base64,${audio_base64}` : undefined,
          audioError: audio_error ?? undefined,
          browserSpeech,
        });
        if (browserSpeech) speak(reply.answer);
      } catch (error) {
        notify((error as Error).message);
      } finally {
        setBusy(null);
      }
    },
    [add, notify],
  );

  const voiceMode: VoiceMode = health?.server_speech ? "server" : recognitionConstructor() ? "browser" : "none";
  const voice = useVoiceInput({ mode: voiceMode, onRecording, onTranscript, onError: notify });

  const startRecording = useCallback(() => {
    if (canSpeak()) stopSpeaking();
    // Don't let an earlier answer play into the microphone.
    document.querySelectorAll("audio").forEach((player) => player.pause());
    void voice.start();
  }, [voice]);

  const selected = messages.find((m): m is AgentMessage => m.role === "agent" && m.id === selectedId);

  return (
    <div className="app">
      <header className="topbar">
        <img src="/favicon.svg" alt="" width="40" height="40" />
        <div>
          <h1>GoAified HR &amp; IT Agent</h1>
          <p>Your AI-powered employee support assistant</p>
        </div>
        <Status health={health} />
      </header>

      {health?.mode === "offline" && (
        <p className="banner">
          Offline test mode: answers come from fixed rules and keyword search. No AI model is being called.
          {voiceMode === "browser" && " Voice uses your browser's speech service."}
        </p>
      )}

      <main>
        <section className="chat" aria-label="Conversation">
          <div className="messages" aria-live="polite">
            {messages.length === 0 && (
              <div className="welcome">
                <h2>How can we help?</h2>
                <p>
                  Ask about company policy, check a leave balance, or open a helpdesk ticket. Policy answers show
                  the document and section they came from.
                </p>
                <ul>
                  {EXAMPLES.map((example) => (
                    <li key={example}>
                      <button type="button" onClick={() => void ask(example)} disabled={busy !== null}>
                        {example}
                      </button>
                    </li>
                  ))}
                </ul>
              </div>
            )}
            {messages.map((message) => {
              if (message.role === "user") {
                return (
                  <div className="bubble user" key={message.id}>
                    {message.spoken && <span className="spoken">Heard from your microphone</span>}
                    {message.text}
                  </div>
                );
              }
              if (message.role === "notice") {
                return <p className="notice" role="alert" key={message.id}>{message.text}</p>;
              }
              return (
                <AgentBubble
                  key={message.id}
                  message={message}
                  selected={message.id === selectedId}
                  onSelect={() => setSelectedId(message.id)}
                />
              );
            })}
            {busy && <p className="working" role="status">{busy}</p>}
            <div ref={end} />
          </div>

          {messages.length > 0 && (
            <div className="suggestions">
              {EXAMPLES.map((example) => (
                <button type="button" key={example} onClick={() => void ask(example)} disabled={busy !== null}>
                  {example}
                </button>
              ))}
            </div>
          )}
          <Composer
            busy={busy !== null}
            voiceMode={voiceMode}
            recording={voice.recording}
            seconds={voice.seconds}
            onSend={(text) => void ask(text)}
            onStartRecording={startRecording}
            onStopRecording={voice.stop}
            onCancelRecording={voice.cancel}
          />
        </section>

        <aside aria-label="How the selected answer was produced">
          <h2>Answer trail</h2>
          {selected ? (
            <AnswerTrail reply={selected.reply} />
          ) : (
            <p className="empty">
              After you ask something, this shows the policy text used, any tools called and each step the agent took.
            </p>
          )}
        </aside>
      </main>
    </div>
  );
}
