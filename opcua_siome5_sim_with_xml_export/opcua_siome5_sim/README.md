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

## 3) Export live OPC UA server into SiOME / NodeSet2 XML

Use this when you want the OPC UA client side to fetch nodes/tags/values dynamically and create an XML file in the same style as SiOME Format 5 / OPC UA NodeSet2.

```bash
python opcua_to_siome5_xml_exporter.py \
  --endpoint opc.tcp://127.0.0.1:4840/siome5/server/ \
  --template AtlasCopco-Tools.Nodeset2_ToBeWantedSample.xml \
  --output reconstructed_siome5_nodeset.xml
```

Or using IP and port:

```bash
python opcua_to_siome5_xml_exporter.py \
  --ip 127.0.0.1 \
  --port 4840 \
  --template AtlasCopco-Tools.Nodeset2_ToBeWantedSample.xml \
  --output reconstructed_siome5_nodeset.xml
```

### What this exporter writes

The exported XML contains:

- `<UANodeSet>` root
- `<NamespaceUris>` copied from template when provided, otherwise fetched from server
- `<Models>`, `<Aliases>`, `<Extensions>` copied from the SiOME template when provided
- `<UAObject>` entries for object/folder nodes
- `<UAVariable>` entries for variable/tag nodes
- `NodeId`, `BrowseName`, `ParentNodeId`
- `DataType`, `ValueRank`, `AccessLevel`, `UserAccessLevel` where available
- `<DisplayName>` and `<Description>` where available
- `<References>` including inverse parent reference and `HasTypeDefinition`
- `<Value>` for variables where readable

### Important note

A live OPC UA server may not expose the original SiOME generator metadata, model hashes, aliases, or all companion-spec metadata. Therefore, for the closest SiOME Format 5 output, pass the original template using `--template`. The exporter then preserves the SiOME-style header and fills the runtime nodes/tags fetched from the server.
