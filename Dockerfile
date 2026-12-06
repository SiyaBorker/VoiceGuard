FROM python:3.13-slim-bookworm

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    PYTHONPATH=/app/src \
    HOME=/tmp \
    HYPOTHESIS_STORAGE_DIRECTORY=/tmp/.hypothesis

WORKDIR /app
# Dependencies first, so code edits don't invalidate the pip layer.
COPY requirements.txt requirements-dev.txt ./
RUN pip install -r requirements-dev.txt

COPY . .
# Any uid can run it, so `docker run --user` can write ./out on the host.
RUN chmod -R a+rwX /app

CMD ["sh", "scripts/run.sh"]
