"""Voice endpoint: transcribe, run the very same agent as text chat, speak the sanitised answer."""

import base64
import logging

from fastapi import APIRouter, HTTPException, UploadFile

from app.api.dependencies import ServicesDep
from app.guardrails import pii
from app.models.schemas import VoiceResponse
from app.services.voice import SpeechError

router = APIRouter(prefix="/api", tags=["voice"])
logger = logging.getLogger(__name__)

MAX_AUDIO_BYTES = 10 * 1024 * 1024
_AUDIO_TYPES = {
    "audio/webm": "webm",
    "video/webm": "webm",
    "audio/ogg": "ogg",
    "audio/mp4": "mp4",
    "audio/mpeg": "mp3",
    "audio/wav": "wav",
    "audio/x-wav": "wav",
}


@router.post("/voice", response_model=VoiceResponse)
async def voice(audio: UploadFile, services: ServicesDep) -> VoiceResponse:
    if services.transcriber is None:
        raise HTTPException(
            503, "Server speech is not configured. Set GROQ_API_KEY or OPENAI_API_KEY, or use browser voice."
        )
    content_type = (audio.content_type or "").split(";")[0].strip().lower()
    if content_type not in _AUDIO_TYPES:
        raise HTTPException(415, "Unsupported audio format.")
    data = await audio.read(MAX_AUDIO_BYTES + 1)
    if not data:
        raise HTTPException(400, "The recording was empty.")
    if len(data) > MAX_AUDIO_BYTES:
        raise HTTPException(413, "The recording is too long.")

    try:
        transcript = await services.transcriber.transcribe(data, f"speech.{_AUDIO_TYPES[content_type]}", content_type)
    except SpeechError as error:
        logger.error("transcription failed: %s", error)
        raise HTTPException(502, "Speech recognition is unavailable right now. Please type your question.") from error
    if not transcript.strip():
        raise HTTPException(422, "I couldn't hear any words. Please try again.")

    # Same call as /api/chat: every guardrail applies to speech exactly as it does to typing.
    reply = await services.agent.run(transcript, channel="voice")
    response = VoiceResponse(**reply.model_dump(), transcript=pii.redact(transcript)[0])

    if services.synthesizer is None:
        # Provider has STT without server TTS (e.g. Groq): frontend falls back to browser speechSynthesis.
        return response
    try:
        speech = await services.synthesizer.synthesize(reply.answer)
    except SpeechError as error:
        logger.error("speech synthesis failed: %s", error)
        response.audio_error = "The answer could not be spoken. It is shown as text."
        return response
    response.audio_base64 = base64.b64encode(speech.data).decode()
    response.audio_mime = speech.mime
    return response
