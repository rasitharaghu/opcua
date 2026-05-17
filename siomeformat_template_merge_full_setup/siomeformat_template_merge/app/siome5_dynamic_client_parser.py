from __future__ import annotations

import argparse
import json
from typing import Any, Dict, List, Optional, Set

from opcua import Client, ua


def variant_to_python(value: Any) -> Any:
    if hasattr(value, "Text"):
        return value.Text
    if isinstance(value, bytes):
        return value.hex()
    try:
        json.dumps(value)
        return value
    except TypeError:
        return str(value)


def safe_call(fn, default=None):
    try:
        return fn()
    except Exception:
        return default


def nodeid_str(node) -> str:
    return node.nodeid.to_string()


def browse_name_str(node) -> str:
    qn = node.get_browse_name()
    return f"{qn.NamespaceIndex}:{qn.Name}"


def display_name_str(node) -> str:
    dn = safe_call(node.get_display_name, None)
    return getattr(dn, "Text", None) or safe_call(lambda: node.get_browse_name().Name, "")


def data_type_str(node) -> Optional[str]:
    dt = safe_call(node.get_data_type, None)
    return dt.to_string() if dt else None


def type_definition_str(node) -> Optional[str]:
    td = safe_call(node.get_type_definition, None)
    return td.to_string() if td else None


def node_class_str(node) -> str:
    cls = safe_call(node.get_node_class, None)
    if cls is None:
        return "Unknown"
    return getattr(cls, "name", str(cls)).replace("NodeClass.", "")


def read_value(node) -> Any:
    cls = node_class_str(node)
    if cls != "Variable":
        return None
    val = safe_call(node.get_value, None)
    return variant_to_python(val)


def browse_recursive(node, parent_nodeid: Optional[str], visited: Set[str], max_depth: int, depth: int = 0) -> List[Dict[str, Any]]:
    if depth > max_depth:
        return []
    out = []
    children = safe_call(node.get_children, []) or []
    for child in children:
        nid = nodeid_str(child)
        if nid in visited:
            continue
        visited.add(nid)
        item = {
            "nodeid": nid,
            "parent_nodeid": parent_nodeid,
            "browse_name": browse_name_str(child),
            "display_name": display_name_str(child),
            "description": getattr(safe_call(child.get_description, None), "Text", None),
            "node_class": node_class_str(child),
            "data_type": data_type_str(child),
            "type_definition": type_definition_str(child),
            "value": read_value(child),
            "children": []
        }
        item["children"] = browse_recursive(child, nid, visited, max_depth, depth + 1)
        out.append(item)
    return out


def flatten(tree: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    out = []
    def rec(items):
        for it in items:
            clone = dict(it)
            children = clone.pop("children", [])
            out.append(clone)
            rec(children)
    rec(tree)
    return out


def main():
    ap = argparse.ArgumentParser(description="Dynamic OPC UA browser/parser. Exports runtime nodes to JSON.")
    ap.add_argument("--endpoint", required=True, help="Example: opc.tcp://127.0.0.1:4840/siome5/server/")
    ap.add_argument("--output", default="runtime_nodes.json")
    ap.add_argument("--max-depth", type=int, default=30)
    args = ap.parse_args()

    client = Client(args.endpoint)
    client.connect()
    try:
        objects = client.get_objects_node()
        tree = browse_recursive(objects, objects.nodeid.to_string(), set(), args.max_depth)
        flat = flatten(tree)
        payload = {"endpoint": args.endpoint, "nodes": flat, "tree": tree}
        with open(args.output, "w", encoding="utf-8") as f:
            json.dump(payload, f, indent=2, ensure_ascii=False)
        print(f"Wrote {len(flat)} nodes to {args.output}")
    finally:
        client.disconnect()

if __name__ == "__main__":
    main()
