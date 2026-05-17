FROM python:3.10-slim

ENV VENV_PATH=/opt/venv_siomeformat \
    PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

RUN apt-get update && apt-get install -y --no-install-recommends \
    git ca-certificates build-essential \
    && rm -rf /var/lib/apt/lists/*

RUN python -m venv ${VENV_PATH}
ENV PATH="${VENV_PATH}/bin:${PATH}"

# Manual source install from GitHub. This avoids pip requirements resolution issues in locked environments.
RUN mkdir -p /tmp/src \
    && git clone --depth 1 https://github.com/FreeOpcUa/python-opcua.git /tmp/src/python-opcua \
    && pip install --upgrade pip setuptools wheel \
    && pip install /tmp/src/python-opcua \
    && rm -rf /tmp/src

WORKDIR /app
COPY app/ /app/
COPY data/ /data/
RUN mkdir -p /workspace

EXPOSE 4840
CMD ["python", "/app/siome5_simulated_server.py", "--template", "/data/AtlasCopco-Tools.Nodeset2_ToBeWantedSample.xml"]
