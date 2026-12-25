"""Redis handles rate limits, health checks and optional streamed redirects."""
import os
import redis
from redis.backoff import NoBackoff
from redis.retry import Retry

redis_client = redis.Redis.from_url(
    os.getenv("REDIS_URL", "redis://localhost:6379/0"),
    retry=Retry(NoBackoff(), 0),
    socket_timeout=1,
    socket_connect_timeout=1,
    decode_responses=True,
)
