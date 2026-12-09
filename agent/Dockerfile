# Servix agent. Build context is the repository root so the official schema can be copied in and
# used for runtime validation:  docker build -f agent/Dockerfile .
FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    TICKET_SCHEMA_PATH=/srv/schema/ticket.schema.json

WORKDIR /srv

COPY agent/requirements.txt ./requirements.txt
RUN pip install -r requirements.txt

COPY schema/ticket.schema.json schema/thread.schema.json ./schema/
# Demo conversations for the cockpit (thread files only; labels are never copied into the image).
COPY dev/labelled/threads ./demo_threads/labelled/threads
COPY dev/unlabelled/threads ./demo_threads/unlabelled/threads
COPY agent/servix ./servix
ENV DEMO_THREADS_DIR=/srv/demo_threads

RUN useradd --create-home --uid 10001 servix
USER servix

EXPOSE 8000
HEALTHCHECK --interval=10s --timeout=4s --start-period=5s --retries=5 \
  CMD python -c "import os,urllib.request; urllib.request.urlopen('http://127.0.0.1:%s/health' % os.getenv('PORT','8000'), timeout=3)"

# One worker on purpose: demo state and per-thread locks are in-process (see docs/PLAN.md).
CMD ["sh", "-c", "exec uvicorn servix.main:app --host 0.0.0.0 --port ${PORT:-8000} --workers 1 --no-access-log"]
