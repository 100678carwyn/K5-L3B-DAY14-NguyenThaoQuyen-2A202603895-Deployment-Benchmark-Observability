"""
Rate limiting (tiêu chí 7).

  • Mỗi API key tối đa RATE_LIMIT_PER_MINUTE request trong 60 giây (sliding window)
  • Vượt giới hạn → HTTP 429 kèm header Retry-After
  • State lưu trong Redis (sorted set) nên mọi worker / instance dùng chung
    và vẫn còn sau khi restart agent
"""
import hashlib
import time
import uuid

import redis
from fastapi import HTTPException

from app.config import settings
from app.redis_client import r

WINDOW_SECONDS = 60


def check_rate_limit(key: str) -> None:
    if r is None:
        raise HTTPException(status_code=503, detail="Rate limiter unavailable")

    # Băm key để không lưu API key nguyên văn trong Redis
    redis_key = "rate:" + hashlib.sha256(key.encode()).hexdigest()[:16]
    now = time.time()
    member = f"{now}:{uuid.uuid4().hex}"  # mỗi request một member duy nhất

    try:
        pipe = r.pipeline(transaction=True)  # MULTI/EXEC: 4 lệnh chạy nguyên khối
        pipe.zremrangebyscore(redis_key, 0, now - WINDOW_SECONDS)  # bỏ request cũ hơn 60s
        pipe.zadd(redis_key, {member: now})                        # ghi request này
        pipe.zcard(redis_key)                                      # đếm trong cửa sổ
        pipe.expire(redis_key, WINDOW_SECONDS + 1)                 # key tự dọn khi không dùng
        _, _, count, _ = pipe.execute()

        if count > settings.rate_limit_per_minute:
            r.zrem(redis_key, member)  # request bị chặn không được tính vào cửa sổ
            oldest = r.zrange(redis_key, 0, 0, withscores=True)
            retry_after = 1
            if oldest:
                retry_after = max(1, int(oldest[0][1] + WINDOW_SECONDS - now) + 1)
            raise HTTPException(
                status_code=429,
                detail={
                    "error": "Rate limit exceeded",
                    "limit": settings.rate_limit_per_minute,
                    "window_seconds": WINDOW_SECONDS,
                    "retry_after_seconds": retry_after,
                },
                headers={"Retry-After": str(retry_after)},
            )
    except redis.RedisError:
        # Không kiểm soát được tốc độ thì từ chối (fail closed) thay vì mở toang
        raise HTTPException(status_code=503, detail="Rate limiter unavailable")
