FROM python:3.10-slim

ENV DEBIAN_FRONTEND=noninteractive
ENV VENV_PATH=/opt/venv_siomeformat

RUN apt-get update && apt-get install -y --no-install-recommends \
    git ca-certificates build-essential \
    && rm -rf /var/lib/apt/lists/*

RUN python -m venv ${VENV_PATH}
ENV PATH="${VENV_PATH}/bin:${PATH}"

# Manual source install from GitHub instead of pip requirements install.
# For locked company networks, download this repo as a zip/tar internally and replace the git clone line with COPY.
RUN git clone --depth 1 https://github.com/FreeOpcUa/python-opcua.git /tmp/python-opcua \
    && pip install --upgrade pip setuptools wheel \
    && pip install /tmp/python-opcua \
    && rm -rf /tmp/python-opcua

WORKDIR /app
COPY app/ /app/

EXPOSE 4840
CMD ["python", "siome5_simulated_server.py", "--xml", "/data/AtlasCopco-Tools.Nodeset2_ToBeWantedSample.xml", "--host", "0.0.0.0", "--port", "4840"]
