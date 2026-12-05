# Pinned by digest so a rebuilt tag can never change the build.
FROM python:3.12.9-slim-bookworm@sha256:48a11b7ba705fd53bf15248d1f94d36c39549903c5d59edcfa2f3f84126e7b44

ENV PYTHONPATH=/app/src \
    PYTHONDONTWRITEBYTECODE=1 \
    PYTHONHASHSEED=0 \
    PYTHONUNBUFFERED=1

WORKDIR /app
COPY src ./src
COPY tests ./tests

CMD ["sh", "-c", "python -m unittest discover -s tests -t . && python -m adversarial_agent --out out"]
