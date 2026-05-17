# Docker image for OPC UA SiOME Format 5 simulator/parser
# Uses manual source installation of FreeOpcUa/python-opcua from GitHub
# inside a Python virtual environment named venv_siomeformat.

FROM python:3.10-slim-bookworm

ENV DEBIAN_FRONTEND=noninteractive
ENV VENV_PATH=/opt/venv_siomeformat
ENV PATH="/opt/venv_siomeformat/bin:${PATH}"
ENV PYTHONUNBUFFERED=1

WORKDIR /workspace

# System packages needed for source install and XML/crypto dependencies.
# Keep this list explicit so it is easier for company security review.
RUN apt-get update && apt-get install -y --no-install-recommends \
    ca-certificates \
    curl \
    git \
    unzip \
    build-essential \
    gcc \
    libffi-dev \
    libssl-dev \
    libxml2-dev \
    libxslt1-dev \
    zlib1g-dev \
    && rm -rf /var/lib/apt/lists/*

# Create virtual environment with the exact requested name.
RUN python -m venv ${VENV_PATH}

# Upgrade base packaging tools only inside venv.
RUN ${VENV_PATH}/bin/python -m pip install --upgrade pip setuptools wheel

# ---- Manual GitHub source installation path ----
# We download the source code archive from GitHub, unzip it, and install locally.
# This avoids a requirements.txt based install and makes the source location explicit.
ARG PYTHON_OPCUA_BRANCH=master
RUN mkdir -p /tmp/src && \
    curl -L "https://github.com/FreeOpcUa/python-opcua/archive/refs/heads/${PYTHON_OPCUA_BRANCH}.zip" \
      -o /tmp/src/python-opcua.zip && \
    unzip /tmp/src/python-opcua.zip -d /tmp/src && \
    cd /tmp/src/python-opcua-${PYTHON_OPCUA_BRANCH} && \
    ${VENV_PATH}/bin/python -m pip install . && \
    rm -rf /tmp/src

# Optional helper packages for XML export / pretty print.
# Installed individually, not through requirements.txt.
RUN ${VENV_PATH}/bin/python -m pip install lxml

# Copy your OPC UA / SiOME scripts here.
COPY app/ /workspace/app/
COPY scripts/ /workspace/scripts/

EXPOSE 4840

# Default command: keep container alive and print instructions.
CMD ["bash", "/workspace/scripts/container_help.sh"]
