"""
OPC UA simulated server that creates a simplified SiOME Format 5-style
address space from a NodeSet2 XML template.

Run:
  python siome5_simulated_server.py --xml AtlasCopco-Tools.Nodeset2_ToBeWantedSample.xml --host 0.0.0.0 --port 4840

Endpoint:
  opc.tcp://<host>:4840/siome5/server/
"""
from __future__ import annotations

import argparse
import random
import time
from pathlib import Path
from typing import Dict

from opcua import Server, ua
from siome_nodeset_utils import parse_siome_nodeset, relevant_variables, default_value


def opcua_variant_type(data_type: str | None) -> ua.VariantType:
    mapping = {
        "Boolean": ua.VariantType.Boolean,
        "Byte": ua.VariantType.Byte,
        "Int16": ua.VariantType.Int16,
        "Int32": ua.VariantType.Int32,
        "Int64": ua.VariantType.Int64,
        "UInt16": ua.VariantType.UInt16,
        "UInt32": ua.VariantType.UInt32,
        "UInt64": ua.VariantType.UInt64,
        "UInteger": ua.VariantType.UInt32,
        "Double": ua.VariantType.Double,
        "Float": ua.VariantType.Float,
        "String": ua.VariantType.String,
        "DateTime": ua.VariantType.String,      # simplified for simulation
        "UtcTime": ua.VariantType.String,       # simplified for simulation
        "LocalizedText": ua.VariantType.String, # simplified for simulation
        "Duration": ua.VariantType.Double,
        "EnumValueType": ua.VariantType.String, # simplified for simulation
        "EUInformation": ua.VariantType.String, # simplified for simulation
    }
    return mapping.get(data_type or "String", ua.VariantType.String)


def build_server_from_template(xml_path: Path, host: str, port: int) -> Server:
    nodes = relevant_variables(parse_siome_nodeset(xml_path))

    server = Server()
    endpoint = f"opc.tcp://{host}:{port}/siome5/server/"
    server.set_endpoint(endpoint)
    server.set_server_name("SiOME Format 5 Simulated OPC UA Server")
    idx = server.register_namespace("http://airbus.com/IJT/AFastening/simulation")

    objects = server.get_objects_node()
    root = objects.add_folder(idx, "DeviceSet")

    folder_cache: Dict[str, object] = {"DeviceSet": root}
    variable_nodes = []

    for n in nodes:
        # Start at Objects.DeviceSet.* when available.
        if not n.path:
            continue
        parts = n.path.split("/")
        try:
            dev_idx = parts.index("UTN_Number")
            relative = ["UTN_Number"] + parts[dev_idx + 1:]
        except ValueError:
            relative = parts[-4:]  # fallback

        *folders, leaf = relative
        current_path = "DeviceSet"
        parent = root
        for folder in folders:
            current_path += f"/{folder}"
            if current_path not in folder_cache:
                folder_cache[current_path] = parent.add_folder(idx, folder)
            parent = folder_cache[current_path]

        value = default_value(n.data_type, n.value)
        vtype = opcua_variant_type(n.data_type)
        try:
            var = parent.add_variable(idx, leaf, ua.Variant(value, vtype))
        except Exception:
            # Fallback to string if a value cannot be converted to requested type.
            var = parent.add_variable(idx, leaf, str(value))
        var.set_writable()
        variable_nodes.append((var, n.data_type, leaf))

    # Store variable handles for runtime updates.
    server._siome_sim_variables = variable_nodes  # type: ignore[attr-defined]
    return server


def update_dynamic_values(server: Server) -> None:
    for var, data_type, leaf in getattr(server, "_siome_sim_variables", []):
        name = leaf.lower()
        try:
            if data_type in {"Double", "Float", "Duration"}:
                var.set_value(round(random.uniform(0, 100), 3))
            elif data_type in {"Byte", "Int16", "Int32", "Int64", "UInt16", "UInt32", "UInt64", "UInteger"}:
                var.set_value(random.randint(0, 100))
            elif "status" in name:
                var.set_value(random.choice(["READY", "RUNNING", "ERROR", "IDLE"]))
            elif data_type == "Boolean":
                var.set_value(random.choice([True, False]))
        except Exception:
            pass


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--xml", required=True, help="Path to SiOME / NodeSet2 XML template")
    ap.add_argument("--host", default="0.0.0.0")
    ap.add_argument("--port", type=int, default=4840)
    ap.add_argument("--update-period", type=float, default=1.0)
    args = ap.parse_args()

    server = build_server_from_template(Path(args.xml), args.host, args.port)
    server.start()
    print(f"Server started at opc.tcp://{args.host}:{args.port}/siome5/server/")
    print("Press Ctrl+C to stop.")
    try:
        while True:
            update_dynamic_values(server)
            time.sleep(args.update_period)
    finally:
        server.stop()


if __name__ == "__main__":
    main()
