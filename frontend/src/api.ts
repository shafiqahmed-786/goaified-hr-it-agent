import type { Health, Reply, VoiceReply } from "./types";

async function parse<T>(response: Response): Promise<T> {
  if (response.ok) return (await response.json()) as T;
  const body = (await response.json().catch(() => null)) as { detail?: unknown } | null;
  throw new Error(
    typeof body?.detail === "string" ? body.detail : `The server returned an error (${response.status}).`,
  );
}

async function request<T>(url: string, init?: RequestInit): Promise<T> {
  let response: Response;
  try {
    response = await fetch(url, { ...init, signal: AbortSignal.timeout(90_000) });
  } catch {
    throw new Error("Can't reach the helpdesk server. Check that the backend is running.");
  }
  return parse<T>(response);
}

export const getHealth = () => request<Health>("/api/health");

export const sendMessage = (message: string, channel: "text" | "voice") =>
  request<Reply>("/api/chat", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ message, channel }),
  });

export const sendRecording = (audio: Blob) => {
  const form = new FormData();
  form.append("audio", audio, "speech");
  return request<VoiceReply>("/api/voice", { method: "POST", body: form });
};
