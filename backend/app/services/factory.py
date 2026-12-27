"""Choose real (Groq or OpenAI) or offline providers from settings. The one place that knows the difference."""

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


def build_llm_client(settings: Settings) -> AsyncOpenAI | None:
    provider = settings.active_provider
    if provider == "groq":
        assert settings.groq_api_key is not None  # guaranteed by settings.active_provider
        return AsyncOpenAI(
            api_key=settings.groq_api_key.get_secret_value(),
            base_url=settings.groq_base_url,
            timeout=30.0,
            max_retries=2,
        )
    if provider == "openai":
        assert settings.openai_api_key is not None  # guaranteed by settings.active_provider
        # base_url is passed explicitly: the SDK would otherwise read a blank OPENAI_BASE_URL from the environment.
        return AsyncOpenAI(
            api_key=settings.openai_api_key.get_secret_value(),
            base_url=settings.openai_base_url,
            timeout=30.0,
            max_retries=2,
        )
    return None


def build_openai_client(settings: Settings) -> AsyncOpenAI:
    client = build_llm_client(settings)
    assert client is not None
    return client


def build_embedder(settings: Settings, client: AsyncOpenAI | None) -> Embedder:
    # Groq has no embeddings endpoint: Groq mode uses HashingEmbedder for local pgvector retrieval.
    if settings.active_provider == "openai" and client is not None:
        return OpenAIEmbedder(client, settings.openai_embedding_model)
    return HashingEmbedder()


def build_language_model(settings: Settings, client: AsyncOpenAI | None) -> LanguageModel:
    provider = settings.active_provider
    if client is None or provider == "offline":
        return OfflineLanguageModel()
    if provider == "groq":
        return OpenAILanguageModel(
            client,
            settings.groq_chat_model,
            reasoning_effort=None,
            use_json_schema=False,
        )
    return OpenAILanguageModel(
        client,
        settings.openai_chat_model,
        reasoning_effort=settings.openai_reasoning_effort,
        use_json_schema=True,
    )


def build_speech(settings: Settings, client: AsyncOpenAI | None) -> tuple[Transcriber | None, Synthesizer | None]:
    """No server-side speech offline; Groq provides STT only (frontend speaks via browser speechSynthesis)."""
    provider = settings.active_provider
    if client is None or provider == "offline":
        return None, None
    if provider == "groq":
        return OpenAITranscriber(client, settings.groq_stt_model), None
    synthesizer_type = RealtimeSynthesizer if settings.openai_tts_api == "realtime" else SpeechEndpointSynthesizer
    return (
        OpenAITranscriber(client, settings.openai_stt_model),
        synthesizer_type(client, settings.openai_tts_model, settings.openai_tts_voice),
    )
