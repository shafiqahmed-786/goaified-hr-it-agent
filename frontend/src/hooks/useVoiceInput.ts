import { useCallback, useEffect, useRef, useState } from "react";
import { recognitionConstructor, type Recognition } from "../speech";

/** "server": record audio and upload it. "browser": on-device recognition. "none": unavailable. */
export type VoiceMode = "server" | "browser" | "none";

const MAX_SECONDS = 60;

interface Options {
  mode: VoiceMode;
  onRecording: (audio: Blob) => void;
  onTranscript: (text: string) => void;
  onError: (message: string) => void;
}

function microphoneError(error: unknown): string {
  const name = error instanceof DOMException ? error.name : "";
  if (name === "NotAllowedError") return "Microphone access was blocked. Allow it in your browser settings.";
  if (name === "NotFoundError") return "No microphone was found.";
  return "The microphone could not be started.";
}

export function useVoiceInput({ mode, onRecording, onTranscript, onError }: Options) {
  const [recording, setRecording] = useState(false);
  const [seconds, setSeconds] = useState(0);
  const recorder = useRef<MediaRecorder | null>(null);
  const recognition = useRef<Recognition | null>(null);
  const discard = useRef(false);
  const starting = useRef(false);

  const stop = useCallback(() => {
    if (recorder.current?.state === "recording") recorder.current.stop();
    recognition.current?.stop();
  }, []);

  const cancel = useCallback(() => {
    discard.current = true;
    recognition.current?.abort();
    stop();
  }, [stop]);

  const startRecorder = useCallback(async () => {
    if (!navigator.mediaDevices?.getUserMedia) {
      onError("Recording needs a secure page. Open the app on localhost or over HTTPS.");
      return;
    }
    let stream: MediaStream;
    try {
      stream = await navigator.mediaDevices.getUserMedia({ audio: true });
    } catch (error) {
      onError(microphoneError(error));
      return;
    }
    const mimeType = ["audio/webm", "audio/mp4", "audio/ogg"].find((type) => MediaRecorder.isTypeSupported(type));
    const media = new MediaRecorder(stream, mimeType ? { mimeType } : undefined);
    const chunks: Blob[] = [];
    media.ondataavailable = (event) => chunks.push(event.data);
    media.onstop = () => {
      stream.getTracks().forEach((track) => track.stop());
      setRecording(false);
      if (!discard.current) onRecording(new Blob(chunks, { type: media.mimeType }));
    };
    recorder.current = media;
    media.start();
    setRecording(true);
  }, [onError, onRecording]);

  const startRecognition = useCallback(() => {
    const Recogniser = recognitionConstructor();
    if (!Recogniser) return;
    const session = new Recogniser();
    session.lang = "en-IN";
    session.interimResults = false;
    let transcript = "";
    session.onresult = (event) => {
      transcript = Array.from(event.results, (result) => result[0].transcript).join(" ");
    };
    session.onerror = (event) => {
      if (event.error !== "aborted") onError(`Browser speech recognition failed (${event.error}).`);
      discard.current = true;
    };
    session.onend = () => {
      recognition.current = null;
      setRecording(false);
      if (discard.current) return;
      if (transcript.trim()) onTranscript(transcript.trim());
      else onError("I couldn't hear any words. Please try again.");
    };
    recognition.current = session;
    session.start();
    setRecording(true);
  }, [onError, onTranscript]);

  const start = useCallback(async () => {
    if (starting.current || recording) return;
    starting.current = true;
    discard.current = false;
    setSeconds(0);
    try {
      if (mode === "server") await startRecorder();
      else if (mode === "browser") startRecognition();
    } finally {
      starting.current = false;
    }
  }, [mode, recording, startRecorder, startRecognition]);

  useEffect(() => {
    if (!recording) return;
    const timer = window.setInterval(() => setSeconds((value) => value + 1), 1000);
    return () => window.clearInterval(timer);
  }, [recording]);

  useEffect(() => {
    if (seconds >= MAX_SECONDS) stop();
  }, [seconds, stop]);

  return { recording, seconds, start, stop, cancel };
}
