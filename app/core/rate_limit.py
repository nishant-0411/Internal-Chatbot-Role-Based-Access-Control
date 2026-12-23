"""Atomic, per-account rolling quota for authenticated chat requests."""
from uuid import uuid4

import redis
from fastapi import HTTPException

from app.core import cache
from app.core.config import settings

# Redis time avoids skew between workers. Unique members preserve simultaneous hits.
WINDOW = """
local clock = redis.call('TIME')
local now = tonumber(clock[1]) * 1000000 + tonumber(clock[2])
local width = tonumber(ARGV[2]) * 1000000
redis.call('ZREMRANGEBYSCORE', KEYS[1], '-inf', now - width)
if redis.call('ZCARD', KEYS[1]) >= tonumber(ARGV[1]) then
    local oldest = redis.call('ZRANGE', KEYS[1], 0, 0, 'WITHSCORES')
    return math.ceil((tonumber(oldest[2]) + width - now) / 1000000)
end
redis.call('ZADD', KEYS[1], now, ARGV[3])
redis.call('EXPIRE', KEYS[1], ARGV[2])
return 0
"""


def enforce_chat_limit(username: str):
    key = "limit:chat:" + cache.digest(username)
    try:
        retry = cache.redis_client.eval(WINDOW, 1, key, settings.CHAT_LIMIT,
                                        settings.CHAT_WINDOW_SECONDS, uuid4().hex)
    except redis.RedisError as exc:
        raise HTTPException(503, "Chat quota service unavailable",
                            headers={"Retry-After": "1"}) from exc
    if retry:
        raise HTTPException(429, "Chat request limit reached",
                            headers={"Retry-After": str(retry)})
