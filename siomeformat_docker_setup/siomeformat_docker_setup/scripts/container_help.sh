#!/usr/bin/env bash
set -e

echo "============================================================"
echo "OPC UA SiOME Format 5 container is ready"
echo "Python venv: /opt/venv_siomeformat"
echo "Python: $(which python)"
echo "Pip:    $(which pip)"
echo "============================================================"
echo ""
echo "Useful commands inside container:"
echo "  source /opt/venv_siomeformat/bin/activate"
echo "  python -c 'import opcua; print(opcua)'"
echo ""
echo "Run simulator example:"
echo "  python siome5_simulated_server.py --xml AtlasCopco-Tools.Nodeset2_ToBeWantedSample.xml --endpoint opc.tcp://0.0.0.0:4840/siome5/server/"
echo ""
echo "Run parser/exporter example:"
echo "  python opcua_to_siome5_xml_exporter.py --endpoint opc.tcp://host.docker.internal:4840/siome5/server/ --output /workspace/output/reconstructed_siome5_nodeset.xml"
echo ""
echo "Container will stay alive for interactive use. Press Ctrl+C to stop."
echo "============================================================"
tail -f /dev/null
