FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1

WORKDIR /app

# Install package metadata and source
COPY pyproject.toml README.md ./
COPY src ./src

RUN pip install --upgrade pip \
    && pip install --no-cache-dir .

# Run as non-root user for CI/CD safety
RUN useradd --create-home --shell /bin/bash apoptosis \
    && chown -R apoptosis:apoptosis /app

USER apoptosis

ENTRYPOINT ["apoptosis"]
CMD ["--help"]
