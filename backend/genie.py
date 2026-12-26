from typing import Any

from fastapi import APIRouter, Depends
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from backend.auth import get_logged_in_user
from backend.genie_agent import (
    AgentChatRequest,
    is_openai_api_key_configured,
    process_chat_request
)


router = APIRouter()
bearer_scheme = HTTPBearer()


@router.get("/api/agent/status")
def agent_status(
    _user_id: int = Depends(get_logged_in_user)
) -> dict[str, bool]:
    return {
        "openai_api_key_configured": is_openai_api_key_configured()
    }


@router.post("/api/agent/chat")
async def chat_with_genie(
    request: AgentChatRequest,
    credentials: HTTPAuthorizationCredentials = Depends(bearer_scheme)
) -> dict[str, Any]:
    return await process_chat_request(request, credentials)
