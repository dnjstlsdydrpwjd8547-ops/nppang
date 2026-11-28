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
COPY docker-entrypoint.sh /usr/local/bin/docker-entrypoint.sh
VOLUME ["/app/data"]
# 엔트리포인트가 볼륨 권한을 맞추고 uid 1000으로 내려서 실행한다.
ENTRYPOINT ["docker-entrypoint.sh"]

EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=3s --start-period=5s --retries=3 \
  CMD python -c "import urllib.request,sys; sys.exit(0 if urllib.request.urlopen('http://127.0.0.1:8000/health').status==200 else 1)"

# 접근 로그를 끈다: 로그에 /r/<초대코드>가 남으면 CI 로그로 코드가 새어 나갈 수 있다.
CMD ["uvicorn", "app.main:create_default_app", "--factory", "--host", "0.0.0.0", "--port", "8000", "--no-access-log"]
