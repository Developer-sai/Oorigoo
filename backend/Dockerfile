FROM python:3.12-slim

WORKDIR /app

# No native/compiled dependencies by design (see memory_store.py) --
# a slim image with just pip install is sufficient, no build-essential needed.
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY app ./app

RUN mkdir -p /app/data/uploads /app/data/vectorstore /app/data/state
VOLUME ["/app/data"]

ENV OORIGOO_LLM_PROVIDER=heuristic
EXPOSE 8000

CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000", "--workers", "1"]
