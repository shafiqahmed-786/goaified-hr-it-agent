"""A local stand-in for the OpenAI API, so the real SDK code paths run over real HTTP and WebSocket.

It is test equipment: it proves the request and response handling, not model quality. `script`
lets a test make the "model" misbehave to check that the guardrails hold anyway.
"""

import base64
import json
import re
import time
from typing import Any

from fastapi import FastAPI, Request, Response, WebSocket, WebSocketDisconnect

from app.rag.embeddings import HashingEmbedder
from app.services.llm import OfflineLanguageModel

SILENCE = b"\x00\x00" * 2400  # 0.1 s of 24 kHz PCM16


def build_fake_openai() -> FastAPI:
    app = FastAPI()
    app.state.script = {}
    app.state.requests = []

    def record(kind: str, body: Any) -> None:
        app.state.requests.append((kind, body))

    @app.post("/v1/embeddings")
    async def embeddings(request: Request) -> dict[str, Any]:
        body = await request.json()
        record("embeddings", body)
        vectors = await HashingEmbedder().embed(body["input"])
        return {
            "object": "list",
            "model": body["model"],
            "data": [{"object": "embedding", "index": i, "embedding": v} for i, v in enumerate(vectors)],
            "usage": {"prompt_tokens": 1, "total_tokens": 1},
        }

    @app.post("/v1/chat/completions")
    async def chat(request: Request) -> dict[str, Any]:
        body = await request.json()
        record("chat", body)
        user = body["messages"][-1]["content"]
        fmt = body.get("response_format", {})
        if fmt.get("type") == "json_schema":
            schema = fmt["json_schema"]["name"]
        else:
            schema = "PolicyAnswer" if "<policy_excerpt" in user else "Classification"
        if schema == "Classification":
            content = app.state.script.get("classification")
            if content is None:
                message = re.search(r"<user_message>\n(.*)\n</user_message>", user, re.S).group(1)
                content = (await OfflineLanguageModel().classify(message)).model_dump()
        else:
            content = app.state.script.get("answer")
            if content is None:
                first = re.search(r'<policy_excerpt id="1"[^>]*>\n(.*?)\n</policy_excerpt>', user, re.S).group(1)
                content = {"answerable": True, "answer": first, "cited_excerpts": [1]}
        text = content if isinstance(content, str) else json.dumps(content)
        return {
            "id": "chatcmpl-test",
            "object": "chat.completion",
            "created": int(time.time()),
            "model": body["model"],
            "choices": [{"index": 0, "finish_reason": "stop", "message": {"role": "assistant", "content": text}}],
        }

    @app.post("/v1/audio/transcriptions")
    async def transcriptions(request: Request) -> dict[str, str]:
        form = await request.form()
        record("transcription", {"model": form["model"], "bytes": len(await form["file"].read())})
        return {"text": app.state.script.get("transcript", "How do I reset my password?")}

    @app.post("/v1/audio/speech")
    async def speech(request: Request) -> Response:
        record("speech", await request.json())
        return Response(b"ID3fake-mp3", media_type="audio/mpeg")

    @app.websocket("/v1/realtime")
    async def realtime(socket: WebSocket) -> None:
        await socket.accept()
        ids = {"response_id": "resp_1", "item_id": "item_1", "output_index": 0, "content_index": 0}
        try:
            while True:
                event = json.loads(await socket.receive_text())
                record("realtime", event)
                if event["type"] == "session.update":
                    await socket.send_json({"type": "session.updated", "event_id": "e1", "session": event["session"]})
                elif event["type"] == "response.create":
                    asked = event["response"]["input"][0]["content"][0]["text"]
                    await socket.send_json(
                        {"type": "response.output_audio.delta", "event_id": "e2",
                         "delta": base64.b64encode(SILENCE).decode(), **ids}
                    )
                    await socket.send_json(
                        {"type": "response.output_audio_transcript.done", "event_id": "e3",
                         "transcript": app.state.script.get("spoken", asked), **ids}
                    )
                    await socket.send_json(
                        {"type": "response.done", "event_id": "e4",
                         "response": {"id": "resp_1", "object": "realtime.response", "status": "completed"}}
                    )
        except WebSocketDisconnect:
            return

    return app
