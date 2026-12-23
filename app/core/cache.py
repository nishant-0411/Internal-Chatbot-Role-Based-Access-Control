import hashlib
import json

import redis

from app.core.config import settings
from app.core.logger import logger
from app.services import retrieval

redis_client = redis.Redis.from_url(
    settings.REDIS_URL, decode_responses=True, socket_connect_timeout=1, socket_timeout=1,
    retry=redis.retry.Retry(redis.backoff.NoBackoff(), 0),
)


def digest(*parts):
    return hashlib.sha256(json.dumps(parts).encode()).hexdigest()


def history_key(username, conversation_id, user_role):
    # A changed role corpus must not replay previously authorized answers.
    version = retrieval.ROLE_VERSIONS.get(user_role)
    return "chat:v3:" + digest(username, conversation_id, user_role, version)


def add_turn(username, conversation_id, user_role, query, answer):
    key = history_key(username, conversation_id, user_role)
    messages = [json.dumps({"role": role, "content": text})
                for role, text in (("user", query), ("assistant", answer))]
    try:
        with redis_client.pipeline(transaction=True) as pipe:
            pipe.rpush(key, *messages)
            pipe.ltrim(key, -settings.MAX_HISTORY, -1)
            pipe.expire(key, settings.HISTORY_TTL_SECONDS)
            pipe.execute()
    except redis.RedisError:
        logger.warning("Redis unavailable, conversation turn was not saved")


def get_messages(username, conversation_id, user_role):
    key = history_key(username, conversation_id, user_role)
    try:
        return [json.loads(msg) for msg in redis_client.lrange(key, 0, -1)]
    except redis.RedisError:
        logger.warning("Redis unavailable, continuing without history")
        return []


def delete_conversation(username, conversation_id, user_role):
    redis_client.delete(history_key(username, conversation_id, user_role))


def response_key(username, user_role, prompt):
    return "answer:v2:" + digest(username, user_role, settings.OLLAMA_MODEL,
                                 settings.OLLAMA_NUM_CTX, settings.OLLAMA_NUM_PREDICT, prompt)


def get_cached_query(key):
    try:
        return redis_client.get(key)
    except redis.RedisError:
        logger.warning("Redis unavailable, skipping response lookup")
        return None


def set_cached_query(key, response):
    try:
        redis_client.set(key, response, ex=settings.RESPONSE_TTL_SECONDS)
    except redis.RedisError:
        logger.warning("Redis unavailable, skipping response cache write")
