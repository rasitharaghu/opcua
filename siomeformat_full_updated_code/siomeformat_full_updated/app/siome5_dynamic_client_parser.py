from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any, Dict, List, Optional, Set

from opcua import Client, ua


def safe(fn, default=None):
    try:
        return fn()
    except Exception:
        return default


def qname_to_name(qn) -> str:
    return qn.Name if qn else ""


def value_to_jsonable(v: Any):
    if isinstance(v, (str, int, float, bool)) or v is None:
        return v
    if isinstance(v, list):
        return [value_to_jsonable(x) for x in v]
    if hasattr(v, "Text"):
        return v.Text
    return str(v)


def datatype_name(node) -> Optional[str]:
    vt = safe(node.get_data_type_as_variant_type)
    if vt is not None:
        return getattr(vt, "name", str(vt)).split(".")[-1]
    dt = safe(lambda: node.get_data_type().to_string())
    return dt


def browse_recursive(node, path: str, rows: List[Dict[str, Any]], visited: Set[str], depth: int, max_depth: int):
    if depth > max_depth:
        return
    nid = node.nodeid.to_string()
    if nid in visited:
        return
    visited.add(nid)

    bn = safe(node.get_browse_name)
    name = qname_to_name(bn) or nid
    nc = safe(node.get_node_class)
    node_class = str(nc).split(".")[-1] if nc else "Unknown"
    current_path = f"{path}/{name}" if path else name

    row = {
        "path": current_path,
        "browse_name": name,
        "qualified_browse_name": f"{getattr(bn, 'NamespaceIndex', 0)}:{name}" if bn else name,
        "node_id": nid,
        "node_class": node_class,
    }

    if nc == ua.NodeClass.Variable:
        row["value"] = value_to_jsonable(safe(node.get_value))
        row["data_type"] = datatype_name(node)
        row["associated_group"] = path
    rows.append(row)

    for child in safe(node.get_children, []) or []:
        browse_recursive(child, current_path, rows, visited, depth + 1, max_depth)


def parse(endpoint: str, output: Path, start_path: str, max_depth: int):
    client = Client(endpoint)
    client.connect()
    try:
        start = client.get_objects_node()
        # Optional path under Objects, e.g. DeviceSet
        if start_path:
            for part in [p for p in start_path.split("/") if p]:
                found = None
                for c in start.get_children():
                    bn = safe(c.get_browse_name)
                    if bn and bn.Name == part:
                        found = c
                        break
                if found is None:
                    raise RuntimeError(f"Could not find browse path under Objects: {start_path}")
                start = found

        rows: List[Dict[str, Any]] = []
        browse_recursive(start, "Objects" if start_path else "", rows, set(), 0, max_depth)
        payload = {"endpoint": endpoint, "start_path": f"Objects/{start_path}" if start_path else "Objects", "node_count": len(rows), "nodes": rows}
        output.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")
        print(f"Fetched {len(rows)} nodes -> {output}")
    finally:
        client.disconnect()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--endpoint", default="opc.tcp://127.0.0.1:4840/siome5/server/")
    ap.add_argument("--output", default="fetched_nodes.json")
    ap.add_argument("--start-path", default="DeviceSet", help="Browse path under Objects. Use empty string to export all Objects.")
    ap.add_argument("--max-depth", type=int, default=50)
    args = ap.parse_args()
    parse(args.endpoint, Path(args.output), args.start_path, args.max_depth)


if __name__ == "__main__":
    main()
