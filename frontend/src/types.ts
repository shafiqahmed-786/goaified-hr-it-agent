export type Status =
  | "answered"
  | "blocked"
  | "out_of_scope"
  | "unanswerable"
  | "needs_info"
  | "invalid"
  | "error";

export interface Source {
  source: string;
  section: string;
  title: string;
  excerpt: string;
  similarity: number;
}

export interface ToolCall {
  name: string;
  protocol: "mcp";
  status: "success" | "not_found" | "error";
  arguments: Record<string, string>;
}

export interface Reply {
  request_id: string;
  channel: "text" | "voice";
  status: Status;
  answer_type: "policy" | "employee_record" | "ticket" | "none";
  answer: string;
  sources: Source[];
  tool_calls: ToolCall[];
  trace: string[];
  redactions: Record<string, number>;
  model: string;
}

export interface VoiceReply extends Reply {
  transcript: string;
  audio_base64: string | null;
  audio_mime: string | null;
  audio_error: string | null;
}

export interface Health {
  status: "ok" | "degraded";
  mode: "groq" | "openai" | "offline";
  model: string;
  database: boolean;
  knowledge_base_chunks: number;
  mcp_tools: string[];
  server_speech: boolean;
}

export interface UserMessage {
  id: string;
  role: "user";
  text: string;
  spoken: boolean;
}

export interface AgentMessage {
  id: string;
  role: "agent";
  reply: Reply;
  /** Server-generated speech, when there is some. */
  audioUrl?: string;
  audioError?: string;
  /** Browser speech synthesis is used for this answer. */
  browserSpeech?: boolean;
}

export interface NoticeMessage {
  id: string;
  role: "notice";
  text: string;
}

export type Message = UserMessage | AgentMessage | NoticeMessage;
