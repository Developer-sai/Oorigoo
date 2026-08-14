# Built with a repo-root build context (see ../docker-compose.yml), not
# ./backend -- so ../agents (the built-in agentskills.io skill packages,
# a sibling of backend/, not inside it) can be copied in below. All COPY
# sources are therefore repo-root-relative, e.g. `backend/app`, not `app`.
FROM python:3.12-slim

WORKDIR /app

# No native/compiled dependencies by design (see memory_store.py) --
# a slim image with just pip install is sufficient, no build-essential needed.
COPY backend/requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY backend/app ./app
# See app/core/config.py's AGENTS_DIR fallback: /app/agents (a sibling of
# /app/app inside the container) is exactly the path it checks when the
# repo-root-relative `agents/` (BASE_DIR.parent, the local-dev layout)
# isn't present.
COPY agents ./agents

RUN mkdir -p /app/data/uploads /app/data/vectorstore /app/data/state
VOLUME ["/app/data"]

ENV OORIGOO_LLM_PROVIDER=heuristic
EXPOSE 8000

CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000", "--workers", "1"]
