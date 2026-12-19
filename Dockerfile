# One place to choose the Python version for both stages.
ARG PYTHON_VERSION=3.14

# Stage 1: build the spendlens wheel.
FROM python:${PYTHON_VERSION}-slim AS builder
WORKDIR /build
RUN pip install --no-cache-dir build
COPY pyproject.toml README.md ./
COPY src/ src/
RUN python -m build --wheel --outdir /dist

# Stage 2: a small runtime image with only the installed package.
FROM python:${PYTHON_VERSION}-slim AS runtime
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1
WORKDIR /app
COPY --from=builder /dist/*.whl /tmp/
RUN pip install --no-cache-dir /tmp/*.whl && rm /tmp/*.whl \
    && useradd --create-home --uid 10001 spendlens
USER spendlens
ENTRYPOINT ["spendlens"]
CMD ["info"]
