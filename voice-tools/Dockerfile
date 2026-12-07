FROM ghcr.io/astral-sh/uv:python3.13-bookworm-slim

ENV UV_HTTP_TIMEOUT=300
RUN uv pip install --system edge-tts==7.4.2 faster-whisper==1.2.1

ENV HF_HOME=/cache/huggingface
WORKDIR /work
