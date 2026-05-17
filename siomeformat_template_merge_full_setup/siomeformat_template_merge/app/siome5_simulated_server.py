from __future__ import annotations

import argparse
import random
import time
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple
import xml.etree.ElementTree as ET

from opcua import Server, ua

from siome_nodeset_common import NS, UA_NS, find_nodes, get_child_text, local_browse_name, normalized_path_from_nodeid, read_template


def datatype_default(dtype: str, display_name: str) -> Any:
    name = (dtype or "String").split(":")[-1]
    lname = display_name.lower()
    if name in {"Double", "Float"}:
        if "temperature" in lname:
            return 25.0 + random.random() * 10
        if "speed" in lname:
            return 1200.0
        if "torque" in lname:
            return 3.5
        return 0.0
    if name in {"Int16", "Int32", "Int64", "UInt16", "UInt32", "UInt64", "UInteger"}:
        return 0
    if name == "Byte":
        return 0
    if name == "Boolean":
        return False
    if name in {"DateTime", "UtcTime"}:
        return ua.get_win_epoch()
    if name == "LocalizedText":
        return ua.LocalizedText("SIMULATED")
    return "SIMULATED"


def read_value_from_template(el: ET.Element) -> Optional[Any]:
    val = el.find("ua:Value", NS)
    if val is None or len(val) == 0:
        return None
    child = val[0]
    tag = child.tag.split("}")[-1]
    txt = child.text
    if tag in {"Double", "Float"}:
        return float(txt or 0)
    if tag in {"Int16", "Int32", "Int64", "UInt16", "UInt32", "UInt64", "Byte", "SByte"}:
        return int(txt or 0)
    if tag == "Boolean":
        return str(txt).lower() == "true"
    if tag == "LocalizedText":
        text_el = child.find("uax:Text", {"uax": "http://opcfoundation.org/UA/2008/02/Types.xsd"})
        return ua.LocalizedText(text_el.text if text_el is not None else "")
    if tag == "String":
        return txt or ""
    # Complex ExtensionObject/List values are not directly created in the simple simulator.
    return None


def load_template_nodes(template_path: str):
    _, root = read_template(template_path)
    nodes = []
    for el in find_nodes(root):
        nodeid = el.attrib.get("NodeId", "")
        path = normalized_path_from_nodeid(nodeid)
        # Only simulate the actual equipment tree by default.
        if not path.startswith("Objects.DeviceSet"):
            continue
        nodes.append({
            "xml_tag": el.tag.split("}")[-1],
            "nodeid": nodeid,
            "path": path,
            "parent_nodeid": el.attrib.get("ParentNodeId"),
            "parent_path": normalized_path_from_nodeid(el.attrib.get("ParentNodeId", "")),
            "browse_name": el.attrib.get("BrowseName", ""),
            "display_name": get_child_text(el, "DisplayName") or local_browse_name(el.attrib.get("BrowseName")),
            "description": get_child_text(el, "Description"),
            "data_type": el.attrib.get("DataType"),
            "value": read_value_from_template(el),
        })
    return nodes


def make_nodeid(idx: int, path: str) -> ua.NodeId:
    # python-opcua cannot always create arbitrary namespace index from XML safely.
    # We keep the path in string NodeId; namespace index is runtime namespace.
    return ua.NodeId(path, idx)


def build_server_from_template(server: Server, template_path: str, namespace_uri: str) -> None:
    idx = server.register_namespace(namespace_uri)
    objects = server.get_objects_node()
    created: Dict[str, Any] = {"Objects": objects}

    nodes = load_template_nodes(template_path)
    nodes.sort(key=lambda x: x["path"].count("."))

    # Ensure Objects.DeviceSet folder exists even when template parent is a standard DeviceSet node.
    deviceset = None
    for n in nodes:
        if n["path"] == "Objects.DeviceSet.UTN_Number":
            deviceset = objects.add_object(idx, "DeviceSet")
            created["Objects.DeviceSet"] = deviceset
            break

    for n in nodes:
        parent_path = n["parent_path"]
        if n["path"].startswith("Objects.DeviceSet.") and parent_path == "":
            parent_path = "Objects.DeviceSet"
        parent = created.get(parent_path) or objects
        browse_local = local_browse_name(n["browse_name"]) or n["display_name"]
        try:
            if n["xml_tag"] == "UAObject":
                node = parent.add_object(make_nodeid(idx, n["path"]), browse_local)
            else:
                value = n["value"]
                if value is None:
                    value = datatype_default(n.get("data_type") or "String", n["display_name"])
                node = parent.add_variable(make_nodeid(idx, n["path"]), browse_local, value)
                node.set_writable()
            created[n["path"]] = node
        except Exception as e:
            print(f"WARN: Could not create {n['path']}: {e}")


def main():
    ap = argparse.ArgumentParser(description="Simulated OPC UA server from SiOME NodeSet2 XML template.")
    ap.add_argument("--template", default="/data/AtlasCopco-Tools.Nodeset2_ToBeWantedSample.xml")
    ap.add_argument("--host", default="0.0.0.0")
    ap.add_argument("--port", type=int, default=4840)
    ap.add_argument("--path", default="/siome5/server/")
    ap.add_argument("--namespace-uri", default="http://airbus.com/IJT/AFastening")
    args = ap.parse_args()

    server = Server()
    endpoint = f"opc.tcp://{args.host}:{args.port}{args.path}"
    server.set_endpoint(endpoint)
    server.set_server_name("SiOME Format 5 Simulated OPC UA Server")
    build_server_from_template(server, args.template, args.namespace_uri)
    server.start()
    print(f"Server running at {endpoint}")
    try:
        while True:
            time.sleep(1)
    finally:
        server.stop()

if __name__ == "__main__":
    main()
