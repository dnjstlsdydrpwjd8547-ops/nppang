FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY app ./app

# 배포된 커밋을 /health에 보여주기 위해 빌드 시점에 커밋 해시를 받는다. (키는 절대 이미지에 넣지 않는다)
ARG GIT_SHA=dev
ENV APP_VERSION=$GIT_SHA \
    DB_PATH=/app/data/nbbang.db

RUN useradd --create-home --uid 1000 app && mkdir -p /app/data && chown app:app /app/data
USER app
VOLUME ["/app/data"]

EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=3s --start-period=5s --retries=3 \
  CMD python -c "import urllib.request,sys; sys.exit(0 if urllib.request.urlopen('http://127.0.0.1:8000/health').status==200 else 1)"

CMD ["uvicorn", "app.main:create_default_app", "--factory", "--host", "0.0.0.0", "--port", "8000"]
