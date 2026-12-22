FROM python:3.12-slim

ARG APP_VERSION=1.0

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PORT=8080 \
    APP_VERSION=${APP_VERSION}

RUN apt-get update \
    && apt-get upgrade -y \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app

COPY app/ ./app/

USER 10001:10001

EXPOSE 8080

CMD ["python", "-m", "app.main"]