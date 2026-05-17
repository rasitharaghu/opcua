# SiOME Format 5 OPC UA Simulation + Dynamic Client Parser

This package contains:

1. `siome5_simulated_server.py`  
   Creates a simplified OPC UA simulated server from a SiOME / NodeSet2 XML template.

2. `siome5_dynamic_client_parser.py`  
   Accepts an OPC UA server endpoint/IP, browses the source address space, and fetches fields matching the SiOME template.

3. `siome_nodeset_utils.py`  
   Shared parser for `UAObject` and `UAVariable` nodes in the XML template.

## Install

```bash
python -m venv .venv
source .venv/bin/activate   # Windows: .venv\Scripts\activate
pip install -r requirements.txt
```

## Run the simulator

```bash
python siome5_simulated_server.py \
  --xml AtlasCopco-Tools.Nodeset2_ToBeWantedSample.xml \
  --host 0.0.0.0 \
  --port 4840
```

Endpoint:

```text
opc.tcp://127.0.0.1:4840/siome5/server/
```

## Run the dynamic client parser

```bash
python siome5_dynamic_client_parser.py \
  --endpoint opc.tcp://127.0.0.1:4840/siome5/server/ \
  --template AtlasCopco-Tools.Nodeset2_ToBeWantedSample.xml \
  --output fetched_fields.json
```

Or using server IP:

```bash
python siome5_dynamic_client_parser.py \
  --ip 192.168.1.10 \
  --port 4840 \
  --template AtlasCopco-Tools.Nodeset2_ToBeWantedSample.xml
```

## What is dynamic here?

The field names are not hard-coded. They are parsed from the SiOME XML template, then the client browses the OPC UA server recursively and fetches matching variables and values.

## Important limitation

This simulator recreates a practical browsable server model from the XML. It does not fully import every official OPC UA companion-spec type dependency. For a full standards-compliant NodeSet import, the server must load all required NodeSets mentioned in the XML model dependencies.
