FROM python:3.12-slim

RUN apt-get update \
    && apt-get install -y --no-install-recommends tmux git nodejs npm ca-certificates tzdata \
    && npm install -g @openai/codex \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app

COPY requirements.txt /app/requirements.txt
RUN pip install --no-cache-dir -r /app/requirements.txt

COPY app /app/app

ENV PYTHONUNBUFFERED=1

CMD ["python", "-m", "app.main"]
