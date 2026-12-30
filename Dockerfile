FROM python:3.12-slim

RUN apt-get update && apt-get install -y --no-install-recommends git && rm -rf /var/lib/apt/lists/*

WORKDIR /app
COPY requirements.lock ./
RUN pip install --no-cache-dir --require-hashes -r requirements.lock
COPY src ./src

ENV PYTHONPATH=/app/src PYTHONSAFEPATH=1 PYTHONDONTWRITEBYTECODE=1
RUN useradd --create-home agent
USER agent
WORKDIR /repo

ENTRYPOINT ["python", "-m", "bfa"]
