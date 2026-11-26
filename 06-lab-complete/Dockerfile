# ============================================================
# Production Dockerfile — multi-stage, slim, non-root, có HEALTHCHECK
# Build từ thư mục 06-lab-complete:  docker build -t agent .
# ============================================================

# ── Stage 1: builder — cài dependencies vào một virtualenv ──
FROM python:3.11-slim AS builder

WORKDIR /build
RUN python -m venv /opt/venv
ENV PATH="/opt/venv/bin:$PATH"

# requirements.txt copy TRƯỚC code để tận dụng layer cache
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt


# ── Stage 2: runtime — chỉ chứa thứ cần để CHẠY ──
FROM python:3.11-slim AS runtime

RUN groupadd -r agent && useradd -r -g agent -d /app agent

WORKDIR /app
COPY --from=builder /opt/venv /opt/venv
COPY app/ ./app/
COPY utils/ ./utils/
RUN chown -R agent:agent /app

USER agent

ENV PATH="/opt/venv/bin:$PATH" \
    PYTHONPATH=/app \
    PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PORT=8000

EXPOSE 8000

# slim không có curl → dùng Python; đọc cổng từ biến PORT
HEALTHCHECK --interval=30s --timeout=5s --start-period=10s --retries=3 \
    CMD ["python", "-c", "import os,urllib.request; urllib.request.urlopen('http://localhost:'+os.environ.get('PORT','8000')+'/health', timeout=3)"]

# `exec` thay shell bằng uvicorn → uvicorn là PID 1, nhận SIGTERM khi `docker stop`
CMD ["sh", "-c", "exec uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-8000} --workers 2"]
