FROM ghcr.io/astral-sh/uv:0.11.3 AS uv
FROM python:3.13-slim

ENV PYTHONUNBUFFERED=1 \
    UV_PYTHON_DOWNLOADS=never \
    PATH="/app/.venv/bin:$PATH"
WORKDIR /app
COPY --from=uv /uv /usr/local/bin/uv

COPY pyproject.toml uv.lock ./
RUN uv sync --frozen --no-dev

COPY greenspec/ greenspec/
COPY examples/ examples/
COPY knowledge/ knowledge/
COPY master_environmental_dataset.csv ./
RUN python greenspec/data/prepare.py \
    && useradd --create-home greenspec \
    && chown greenspec:greenspec /app \
    && chown -R greenspec:greenspec /app/knowledge

USER greenspec
EXPOSE 8000
# Trust X-Forwarded-For so /chat's per-client limit sees the real user, not the nginx container.
# Safe here: the API port is published on 127.0.0.1 only and nginx overwrites the header.
CMD ["uvicorn", "api.main:app", "--app-dir", "greenspec", "--host", "0.0.0.0", "--port", "8000", "--proxy-headers", "--forwarded-allow-ips", "*"]
