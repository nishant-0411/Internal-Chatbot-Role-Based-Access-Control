import json

import httpx

from app.core.config import settings


class GenerationError(Exception):
    """The upstream model did not deliver a complete answer."""


async def stream_ollama(prompt: str):
    options = {"num_ctx": settings.OLLAMA_NUM_CTX}
    if settings.OLLAMA_NUM_PREDICT is not None:
        options["num_predict"] = settings.OLLAMA_NUM_PREDICT
    payload = {"model": settings.OLLAMA_MODEL, "prompt": prompt,
               "stream": True, "options": options}
    received_text = False
    try:
        async with httpx.AsyncClient(timeout=120, trust_env=False) as client:
            async with client.stream("POST", settings.OLLAMA_URL, json=payload) as response:
                response.raise_for_status()
                async for line in response.aiter_lines():
                    if not line.strip():
                        continue
                    data = json.loads(line)
                    if not isinstance(data, dict) or "error" in data:
                        raise GenerationError("Invalid Ollama response")
                    text = data.get("response", "")
                    if not isinstance(text, str):
                        raise GenerationError("Invalid Ollama text")
                    if text:
                        received_text |= bool(text.strip())
                        yield text
                    if data.get("done") is True:
                        if not received_text:
                            raise GenerationError("Empty Ollama response")
                        return
    except (httpx.HTTPError, ValueError) as exc:
        raise GenerationError("Ollama stream failed") from exc
    raise GenerationError("Incomplete Ollama stream")
