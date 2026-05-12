FROM python:3.12-slim AS base

# Rust toolchain (needed to compile the PyO3 adapter_core extension)
RUN apt-get update && apt-get install -y --no-install-recommends \
    curl build-essential pkg-config libssl-dev \
    && curl https://sh.rustup.rs -sSf | sh -s -- -y --default-toolchain stable \
    && rm -rf /var/lib/apt/lists/*

ENV PATH="/root/.cargo/bin:${PATH}"

WORKDIR /app

# Python dependencies
COPY api/requirements.txt /app/requirements.txt
RUN pip install --no-cache-dir -r requirements.txt

# Build Rust extension into a wheel and install it
COPY adapter/rust /app/adapter/rust
WORKDIR /app/adapter/rust
RUN maturin build --release && pip install --no-cache-dir target/wheels/*.whl

WORKDIR /app

# Copy application code
COPY api /app/api
COPY adapter /app/adapter
COPY warehouse /app/warehouse

ENV PYTHONPATH=/app
EXPOSE 8000
