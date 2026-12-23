import json
from asyncio import to_thread
from contextlib import aclosing

from fastapi import APIRouter, Depends, Request
from fastapi.responses import StreamingResponse
from pydantic import BaseModel

from app.api.dependencies import get_current_user
from app.core.cache import add_turn, get_messages
from app.core.rate_limit import enforce_chat_limit
from app.core.logger import logger
from app.services.rag_orchestrator import stream_response
from app.services.streaming import GenerationError

router = APIRouter()


class ChatRequest(BaseModel):
    query: str
    conversation_id: str


def event(name, **payload):
    return f"event: {name}\ndata: {json.dumps(payload, ensure_ascii=False)}\n\n"


@router.post("/chat")
async def chat(body: ChatRequest, request: Request, current_user: dict = Depends(get_current_user)):
    username, role = current_user["sub"], current_user["role"]
    await to_thread(enforce_chat_limit, username)
    conversation = body.conversation_id
    # Older clients consume the raw text stream.
    sse = "text/event-stream" in request.headers.get("accept", "").lower()
    history = await to_thread(get_messages, username, conversation, role)

    async def generate():
        parts = []
        try:
            async with aclosing(stream_response(
                body.query, role, history, username=username, audit_state=request.state
            )) as stream:
                async for chunk in stream:
                    parts.append(chunk)
                    yield event("token", text=chunk) if sse else chunk
        except GenerationError:
            request.state.outcome = "generation_error"
            logger.warning("Model stream failed")
            message = "Error generating response."
            yield event("error", message=message) if sse else message
            return

        await to_thread(add_turn, username, conversation, role, body.query, "".join(parts))
        if sse:
            yield event("done")

    return StreamingResponse(
        generate(), media_type="text/event-stream" if sse else "text/plain",
        headers={"Cache-Control": "no-store, no-transform", "X-Accel-Buffering": "no"},
    )
