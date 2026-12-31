# One place to choose the Python version for both stages.
ARG PYTHON_VERSION=3.14

# Stage 1: build the spendlens wheel.
FROM python:${PYTHON_VERSION}-slim AS builder
WORKDIR /build
RUN pip install --no-cache-dir build
COPY pyproject.toml README.md ./
COPY src/ src/
RUN python -m build --wheel --outdir /dist

# Stage 2: a small runtime image with the package, the web API and the receipt reader.
FROM python:${PYTHON_VERSION}-slim AS runtime
LABEL org.opencontainers.image.source="https://github.com/idvipul/spend-lens"
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1
WORKDIR /app
COPY --from=builder /dist/*.whl /tmp/
RUN pip install --no-cache-dir "$(ls /tmp/*.whl)[api,ai]" && rm /tmp/*.whl \
    && useradd --create-home --uid 10001 spendlens
# Never root: the app runs as this user, and on Azure the data share is mounted as it.
USER spendlens
EXPOSE 8000
ENTRYPOINT ["spendlens"]
# `spendlens serve` runs the web app; the default only prints the version.
CMD ["info"]
