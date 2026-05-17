# SiOME Format 5 OPC UA Simulator + Template-Assisted XML Reconstruction

This package implements the approach:

```text
SiOME Format 5 XML template + live OPC UA runtime values/model -> final SiOME-like NodeSet2 XML
```

The important point is:

- The OPC UA server is dynamically browsed for runtime nodes, names, hierarchy, datatypes and values.
- The XML template is used to preserve the exact SiOME/NodeSet2 structure, header, aliases, extensions, namespace style and ordering.
- The final XML is therefore much closer to the original SiOME export than a no-template export.

## Files

```text
app/siome5_simulated_server.py          # Simulated OPC UA server built from the SiOME template
app/siome5_dynamic_client_parser.py     # Generic OPC UA browser -> JSON
app/siome5_template_merge_exporter.py   # Main final XML exporter: template + runtime server merge
app/siome_nodeset_common.py             # Shared XML utilities
Dockerfile                              # Manual GitHub source install into venv_siomeformat
docker-compose.yml                      # Server + exporter services
data/AtlasCopco-Tools.Nodeset2_ToBeWantedSample.xml
workspace/                              # Generated files
```

## Build

```bash
docker compose build
```

The Dockerfile creates a virtual environment:

```text
/opt/venv_siomeformat
```

and installs `opcua` manually from GitHub source:

```text
https://github.com/FreeOpcUa/python-opcua
```

## Start the simulated server

```bash
docker compose up siome-opcua-server
```

Endpoint from host:

```text
opc.tcp://127.0.0.1:4840/siome5/server/
```

Endpoint from another compose service:

```text
opc.tcp://siome-opcua-server:4840/siome5/server/
```

## Export final reconstructed SiOME XML

Open another terminal:

```bash
docker compose run --rm siome-xml-exporter
```

Output:

```text
workspace/final_reconstructed_siome5.xml
workspace/export_report.json
```

## Manual exporter command

```bash
docker compose exec siome-opcua-server \
  python /app/siome5_template_merge_exporter.py \
  --endpoint opc.tcp://localhost:4840/siome5/server/ \
  --template /data/AtlasCopco-Tools.Nodeset2_ToBeWantedSample.xml \
  --output /workspace/final_reconstructed_siome5.xml \
  --start-path DeviceSet \
  --add-missing \
  --report /workspace/export_report.json
```

## Parse server to JSON for debugging

```bash
docker compose exec siome-opcua-server \
  python /app/siome5_dynamic_client_parser.py \
  --endpoint opc.tcp://localhost:4840/siome5/server/ \
  --output /workspace/runtime_nodes.json
```

## How the final XML merge works

1. Load the SiOME template XML.
2. Connect to OPC UA server.
3. Browse dynamically from `Objects/DeviceSet`.
4. Match runtime nodes to template nodes by normalized NodeId path, for example:

```text
Objects.DeviceSet.UTN_Number.AssetManagement.Assets.Tools.0.Parameters.MaxSpeed
```

5. Preserve the template XML element shape:

```xml
<UAVariable DataType="Double" NodeId="..." BrowseName="5:MaxSpeed" ParentNodeId="...">
```

6. Update live values/display text from server.
7. Optionally add newly discovered runtime nodes not present in the template with `--add-missing`.

## Important limitation

This gives the closest practical SiOME-like XML output.

It can preserve SiOME header sections from the template, including:

- `NamespaceUris`
- `Models`
- `Aliases`
- `Extensions`
- original SiOME style and ordering

But if the server exposes runtime nodes that do not exist in the template, those added nodes cannot have original SiOME generator metadata because that metadata does not exist at runtime.

## Host manual install without Docker

```bash
./install_from_github_manual.sh
source venv_siomeformat/bin/activate
python app/siome5_simulated_server.py --template data/AtlasCopco-Tools.Nodeset2_ToBeWantedSample.xml
```
