#!/usr/bin/env python3
"""
Simulated OPC UA server built from a SiOME/NodeSet2 XML template.

Purpose:
- Create an OPC UA runtime address space similar to the SiOME Format 5 template.
- Useful for testing the direct XML exporter.

Note:
- FreeOpcUa server does not preserve every original XML NodeId exactly when using add_object/add_variable.
- The exporter therefore matches primarily by relative browse path.
"""
from __future__ import annotations

import argparse
import random
import time
from pathlib import Path
from typing import Dict, Any, Optional

from opcua import Server, ua

from siome_nodeset_utils import (
    parse_template,
    build_template_index,
    clean_browse_name,
    nodeid_to_path,
    path_parent,
    path_leaf,
    localname,
    qn,
    UA_NS,
    get_text_child,
)


def default_value(datatype: str, path: str) -> Any:
    leaf = path_leaf(path).lower()
    if "status" in leaf:
        return "RUNNING"
    if "serial" in leaf:
        return "SIM-SN-001"
    if "manufacturer" in leaf:
        return ua.LocalizedText("Simulated Manufacturer")
    if "model" in leaf:
        return ua.LocalizedText("Simulated Model")
    if "temperature" in leaf:
        return 35.0 + random.random() * 5.0
    if "speed" in leaf:
        return 1200.0
    if datatype in {"Boolean"}:
        return True
    if datatype in {"Byte", "Int16", "Int32", "Int64", "UInt32", "UInteger"}:
        return 0
    if datatype in {"Double", "Float", "Duration"}:
        return 0.0
    if datatype in {"DateTime", "UtcTime"}:
        return ua.get_win_epoch()
    if datatype == "LocalizedText":
        return ua.LocalizedText("")
    return ""


def variant_type_for(datatype: str):
    mapping = {
        "Boolean": ua.VariantType.Boolean,
        "Byte": ua.VariantType.Byte,
        "Int16": ua.VariantType.Int16,
        "Int32": ua.VariantType.Int32,
        "UInt32": ua.VariantType.UInt32,
        "Int64": ua.VariantType.Int64,
        "UInt64": ua.VariantType.UInt64,
        "Double": ua.VariantType.Double,
        "Float": ua.VariantType.Float,
        "String": ua.VariantType.String,
        "DateTime": ua.VariantType.DateTime,
        "UtcTime": ua.VariantType.DateTime,
        "LocalizedText": ua.VariantType.LocalizedText,
        "Duration": ua.VariantType.Double,
    }
    return mapping.get(datatype, ua.VariantType.String)


def load_nodes_from_template(template_path: Path):
    tree = parse_template(template_path)
    root = tree.getroot()
    nodes = []
    for elem in root.iter():
        kind = localname(elem.tag)
        if kind not in {"UAObject", "UAVariable"}:
            continue
        nodeid = elem.get("NodeId") or ""
        p = nodeid_to_path(nodeid)
        if not p or not p.startswith("DeviceSet"):
            continue
        nodes.append({
            "kind": kind,
            "path": p,
            "browse_name": clean_browse_name(elem.get("BrowseName") or path_leaf(p)),
            "datatype": elem.get("DataType", "String"),
            "display_name": get_text_child(elem, "DisplayName") or clean_browse_name(elem.get("BrowseName") or path_leaf(p)),
            "description": get_text_child(elem, "Description"),
        })
    # Sort by depth so parents are created before children.
    nodes.sort(key=lambda n: (n["path"].count("."), n["kind"] != "UAObject"))
    return nodes


def build_server_from_template(server: Server, template_path: Path, namespace_uri: str):
    idx = server.register_namespace(namespace_uri)
    objects = server.get_objects_node()
    path_to_node: Dict[str, Any] = {}

    for n in load_nodes_from_template(template_path):
        p = n["path"]
        parent_path = path_parent(p)
        parent = objects if parent_path is None else path_to_node.get(parent_path)
        if parent is None:
            # Create missing parent folders if template had gaps.
            parts = p.split(".")
            cur_path = ""
            cur = objects
            for part in parts[:-1]:
                cur_path = part if not cur_path else f"{cur_path}.{part}"
                if cur_path not in path_to_node:
                    path_to_node[cur_path] = cur.add_object(idx, part)
                cur = path_to_node[cur_path]
            parent = cur
        try:
            if n["kind"] == "UAObject":
                node = parent.add_object(idx, n["browse_name"])
            else:
                value = default_value(n["datatype"], p)
                node = parent.add_variable(idx, n["browse_name"], value, varianttype=variant_type_for(n["datatype"]))
                node.set_writable()
            path_to_node[p] = node
        except Exception as exc:
            print(f"[WARN] Could not create {p}: {exc}")

    return path_to_node


def update_dynamic_values(path_to_node: Dict[str, Any]):
    for p, node in path_to_node.items():
        if "Temperature" in p:
            try:
                node.set_value(30.0 + random.random() * 15.0)
            except Exception:
                pass
        elif p.endswith("ActStatus"):
            try:
                node.set_value(random.choice(["RUNNING", "IDLE", "READY", "FAULT_FREE"]))
            except Exception:
                pass
        elif p.endswith("OperationCycleCounter") or p.endswith("ServiceCycleCount"):
            try:
                val = node.get_value() or 0
                node.set_value(int(val) + 1)
            except Exception:
                pass


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--template", default="/data/AtlasCopco-Tools.Nodeset2_ToBeWantedSample.xml")
    parser.add_argument("--endpoint", default="opc.tcp://0.0.0.0:4840/siome5/server/")
    parser.add_argument("--namespace-uri", default="http://airbus.com/IJT/AFastening")
    parser.add_argument("--update-period", type=float, default=2.0)
    args = parser.parse_args()

    template_path = Path(args.template)
    if not template_path.exists():
        raise FileNotFoundError(template_path)

    server = Server()
    server.set_endpoint(args.endpoint)
    server.set_server_name("SiOME Format 5 Simulated OPC UA Server")

    path_to_node = build_server_from_template(server, template_path, args.namespace_uri)

    server.start()
    print(f"[OK] OPC UA server started at {args.endpoint}")
    print(f"[OK] Created {len(path_to_node)} nodes from template")
    try:
        while True:
            update_dynamic_values(path_to_node)
            time.sleep(args.update_period)
    finally:
        server.stop()


if __name__ == "__main__":
    main()
