# factory-base: the one image every factory job runs in.
# Pinned on purpose: same tools, same versions, every run.
FROM node:20.20-bookworm-slim

RUN apt-get update \
 && apt-get install -y --no-install-recommends git curl ca-certificates jq python3 python3-pip python3-venv \
 && rm -rf /var/lib/apt/lists/*

# Claude Code CLI, pinned to the version verified on this machine.
RUN npm install -g @anthropic-ai/claude-code@2.1.332 \
 && npm cache clean --force

# Python toolchain for the factory stack (Python, FastAPI, pytest).
RUN python3 -m venv /opt/py && /opt/py/bin/pip install --no-cache-dir \
    fastapi==0.115.6 pytest==8.3.4 httpx==0.28.1 uvicorn==0.34.0 pyyaml==6.0.2

# v2 quality gates: coverage, property tests, mutation score, SAST, UI evidence.
RUN apt-get update && apt-get install -y --no-install-recommends libatomic1 \
 && /opt/py/bin/pip install --no-cache-dir \
    pytest-cov==7.1.0 hypothesis==6.177.1 mutmut==3.10.0 bandit==1.9.4 playwright==1.66.1 \
    python-multipart==0.0.37 jinja2==3.1.6 \
 && PLAYWRIGHT_BROWSERS_PATH=/opt/ms-playwright /opt/py/bin/playwright install --with-deps chromium \
 && rm -rf /var/lib/apt/lists/*
ENV PLAYWRIGHT_BROWSERS_PATH=/opt/ms-playwright

# Secret scanning.
RUN curl -fsSL https://github.com/gitleaks/gitleaks/releases/download/v8.30.1/gitleaks_8.30.1_linux_arm64.tar.gz \
    | tar -xz -C /usr/local/bin gitleaks && gitleaks version
ENV PATH=/opt/py/bin:$PATH

# Jobs must never inherit the company gateway: the agent talks to Anthropic
# directly, with the key injected from a masked CI variable.
ENV ANTHROPIC_BASE_URL=
RUN git config --system user.name "factory-bot" && git config --system user.email "factory-bot@gitlab.localhost"

WORKDIR /work
