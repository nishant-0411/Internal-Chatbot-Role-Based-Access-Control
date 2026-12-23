from asyncio import to_thread
from contextlib import aclosing

from app.core.logger import logger
from app.services.retrieval import retrieve
from app.services.streaming import stream_ollama
from app.core.cache import get_cached_query, set_cached_query, response_key

def build_prompt(query, contexts, history=None):
    conversation_context = ""
    if history:
        for msg in history:
            conversation_context += f"{msg['role']}: {msg['content']}\n"

    if not contexts:
        logger.warning("No internal context found. Using general mode.")
        return f"""You are a friendly, intelligent AI assistant for the company.
                Your goal is to be helpful and polite.
                        
                If the user is saying hello or making casual conversation, respond naturally and politely.
                If they are asking a specific question, answer it to the best of your general knowledge.

                Conversation History:
                {conversation_context}

                User Message:
                {query}

                Answer:"""

    context_text = ""
    for idx, ctx in enumerate(contexts, 1):
        context_text += f"\n[Document {idx} | Score: {ctx['score']}]\n"
        context_text += ctx["content"].strip() + "\n"

    return f"""You are a friendly, intelligent AI assistant for the company.
            Your goal is to be helpful and polite.

            If the user is saying hello or making casual conversation, respond naturally and politely.
                
            If the user is asking a specific question, use the provided Company Context below to inform your answer. 
            If the relevant information is in the Company Context, prioritize that information.

            Conversation History:
            {conversation_context}

            Company Context:
            {context_text}

            User Message:
            {query}

            Answer:"""

async def stream_response(query: str, user_role: str, conversation_history=None, *, username=None, audit_state=None):
    contexts = await to_thread(retrieve, query, user_role, top_k=3)
    if audit_state is not None:
        audit_state.chunk_ids = [c["chunk_id"] for c in contexts]
    prompt = build_prompt(query, contexts, conversation_history)

    # Always reauthorize before cache lookup. Only reuse context-free first turns.
    key = None
    if username and not conversation_history:
        key = response_key(username, user_role, prompt)
        cached_response = await to_thread(get_cached_query, key)
        if cached_response:
            yield cached_response
            return

    parts = []
    async with aclosing(stream_ollama(prompt)) as stream:
        async for chunk in stream:
            parts.append(chunk)
            yield chunk

    if key and parts:
        await to_thread(set_cached_query, key, "".join(parts))
