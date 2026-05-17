FROM python:3.10-slim

ENV VENV_PATH=/opt/venv_siomeformat
ENV PATH="$VENV_PATH/bin:$PATH"
ENV PYTHONUNBUFFERED=1

RUN apt-get update && apt-get install -y --no-install-recommends \
    git \
    ca-certificates \
    build-essential \
    libxml2-dev \
    libxslt1-dev \
    && rm -rf /var/lib/apt/lists/*

RUN python -m venv $VENV_PATH \
    && $VENV_PATH/bin/python -m pip install --upgrade pip setuptools wheel

# Manual source install of FreeOpcUa/python-opcua from GitHub.
# This avoids depending on a pre-built PyPI wheel and matches imports: from opcua import Client, Server, ua
RUN mkdir -p /opt/src \
    && git clone --depth 1 https://github.com/FreeOpcUa/python-opcua.git /opt/src/python-opcua \
    && cd /opt/src/python-opcua \
    && $VENV_PATH/bin/pip install .

COPY requirements.txt /tmp/requirements.txt
RUN $VENV_PATH/bin/pip install -r /tmp/requirements.txt

WORKDIR /app
COPY app/ /app/

EXPOSE 4840

CMD ["python", "/app/siome5_simulated_server.py", "--template", "/data/AtlasCopco-Tools.Nodeset2_ToBeWantedSample.xml"]
