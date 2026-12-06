FROM python:3.11-slim-bookworm@sha256:ef56ae98435cc40d8a27020b0b32a9941515acd5840f0fba34858bb34dd362d1
ENV PIP_DISABLE_PIP_VERSION_CHECK=1 PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1
WORKDIR /opt/alfworld
RUN apt-get update && apt-get install -y --no-install-recommends build-essential cmake && rm -rf /var/lib/apt/lists/*
COPY setup.py pyproject.toml MANIFEST.in LICENSE requirements*.txt ./
COPY alfworld alfworld
COPY scripts scripts
COPY configs/base_config.yaml configs/base_config.yaml
RUN pip install --no-cache-dir . && pip check && python -c "from alfworld.agents.environment import get_environment; print(get_environment('AlfredTWEnv'))"
