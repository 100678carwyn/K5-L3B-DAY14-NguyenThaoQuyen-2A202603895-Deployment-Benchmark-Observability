"""
Kết nối Redis dùng chung cho rate limiter và cost guard.

- redis.from_url() chỉ tạo client, KHÔNG kết nối ngay, nên app vẫn khởi động được khi Redis chưa sẵn sàng.
- Timeout ngắn để /ready trả lời nhanh (503) thay vì treo khi Redis mất.
"""
import redis

from app.config import settings

r = (
    redis.from_url(
        settings.redis_url,
        decode_responses=True,
        socket_connect_timeout=1,
        socket_timeout=1,
    )
    if settings.redis_url
    else None
)


def redis_healthy() -> bool:
    """Dùng cho GET /ready: ping được Redis thì True, mọi lỗi kết nối thì False."""
    if r is None:
        return False
    try:
        return bool(r.ping())
    except redis.RedisError:
        return False
