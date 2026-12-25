
from collections import OrderedDict
from threading import Lock
from time import monotonic
from redis.exceptions import RedisError
from app.cache import redis_client

_fallback = OrderedDict()
_lock = Lock()


def local_limit(key, limit, window):
    """Bound memory and fail closed on overflow during Redis outages."""
    with _lock:
        now = monotonic()
        while _fallback and next(iter(_fallback.values()))[0] <= now:
            _fallback.popitem(last=False)
        expiry, count = _fallback.get(key, (now + window, 0))
        if expiry <= now:
            _fallback.pop(key, None)
            expiry, count = now + window, 0
        if key not in _fallback and len(_fallback) >= 10000:
            return False
        if count >= limit:
            return False
        _fallback[key] = (expiry, count + 1)
        return True



def check_rate_limit(key: str, limit: int = 5, window: int = 60):
    """
    Allow a maximum number of requests within a time window.

    limit: maximum requests
    window: window duration in seconds
    """

    lua_script = """
    local current = redis.call('INCR', KEYS[1])

    if current == 1 then
        redis.call('EXPIRE', KEYS[1], ARGV[1])
    end

    return current
    """

    try:
        current = redis_client.eval(
            lua_script,
            1,
            key,
            window
        )

        return current <= limit

    except RedisError:
        return local_limit(key, limit, window)
