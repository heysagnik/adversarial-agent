FROM python:3.12.9-slim-bookworm

ENV PYTHONPATH=/app/src \
    PYTHONDONTWRITEBYTECODE=1 \
    PYTHONHASHSEED=0 \
    PYTHONUNBUFFERED=1

WORKDIR /app
COPY src ./src
COPY tests ./tests

CMD ["sh", "-c", "python -m unittest discover -s tests -t . && python -m mm --out out"]
