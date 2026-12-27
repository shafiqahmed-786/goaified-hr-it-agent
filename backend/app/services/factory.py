"""Choose real or offline providers from settings. The one place that knows the difference."""

from openai import AsyncOpenAI

from app.config import Settings
from app.rag.embeddings import Embedder, HashingEmbedder, OpenAIEmbedder
from app.services.llm import LanguageModel, OfflineLanguageModel, OpenAILanguageModel
from app.services.voice import (
    OpenAITranscriber,
    RealtimeSynthesizer,
    SpeechEndpointSynthesizer,
    Synthesizer,
    Transcriber,
)


def build_openai_client(settings: Settings) -> AsyncOpenAI:
    assert settings.openai_api_key is not None  # guaranteed by settings.use_openai
    # base_url is passed explicitly: the SDK would otherwise read a blank OPENAI_BASE_URL from the environment.
    return AsyncOpenAI(
        api_key=settings.openai_api_key.get_secret_value(),
        base_url=settings.openai_base_url,
        timeout=30.0,
        max_retries=2,
    )


def build_embedder(settings: Settings, client: AsyncOpenAI | None) -> Embedder:
    return OpenAIEmbedder(client, settings.openai_embedding_model) if client else HashingEmbedder()


def build_language_model(settings: Settings, client: AsyncOpenAI | None) -> LanguageModel:
    if client is None:
        return OfflineLanguageModel()
    return OpenAILanguageModel(client, settings.openai_chat_model, settings.openai_reasoning_effort)


def build_speech(settings: Settings, client: AsyncOpenAI | None) -> tuple[Transcriber | None, Synthesizer | None]:
    """No server-side speech offline: the UI then offers the browser's own speech features."""
    if client is None:
        return None, None
    synthesizer_type = RealtimeSynthesizer if settings.openai_tts_api == "realtime" else SpeechEndpointSynthesizer
    return (
        OpenAITranscriber(client, settings.openai_stt_model),
        synthesizer_type(client, settings.openai_tts_model, settings.openai_tts_voice),
    )
