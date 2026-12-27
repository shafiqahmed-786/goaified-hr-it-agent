from fastapi import APIRouter

from app.api.dependencies import ServicesDep
from app.models.schemas import ChatRequest, ChatResponse

router = APIRouter(prefix="/api", tags=["chat"])


@router.post("/chat", response_model=ChatResponse)
async def chat(body: ChatRequest, services: ServicesDep) -> ChatResponse:
    return await services.agent.run(body.message, channel=body.channel)
