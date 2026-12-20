"""Shared Redis client for rate limits and health checks."""
import os
import redis

redis_client = redis.Redis.from_url(
    os.getenv("REDIS_URL", "redis://localhost:6379/0"), socket_timeout=1, socket_connect_timeout=1,
    decode_responses=True,
)
