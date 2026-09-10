FROM python:3.11-slim

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PIP_NO_CACHE_DIR=1

WORKDIR /app

# Install core dependencies first for better layer caching.
COPY requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt

# Real OpenAI provider (LLM_PROVIDER=openai / EMBEDDING_PROVIDER=openai).
# Installed explicitly so the deployed image can use OpenAI without pulling
# the heavy rest of requirements-optional.txt (crawl4ai, playwright, etc.).
RUN pip install --no-cache-dir "openai>=1.30"

COPY . .

EXPOSE 8000

CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
