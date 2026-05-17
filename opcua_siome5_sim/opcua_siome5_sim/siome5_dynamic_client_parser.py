"""
Client-side parser that accepts OPC UA server IP/endpoint, browses the source
address space, and fetches fields matching/resembling the SiOME template.

Run against simulator:
  python siome5_dynamic_client_parser.py --endpoint opc.tcp://127.0.0.1:4840/siome5/server/ --template AtlasCopco-Tools.Nodeset2_ToBeWantedSample.xml --output fetched_fields.json

Run against real server by IP:
  python siome5_dynamic_client_parser.py --ip 192.168.1.10 --port 4840 --template AtlasCopco-Tools.Nodeset2_ToBeWantedSample.xml
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any, Dict, List, Optional, Set

from opcua import Client, ua
from siome_nodeset_utils import parse_siome_nodeset, relevant_variables


def clean_name(name: str) -> str:
    return name.split(":", 1)[1] if ":" in name else name


def node_browse_name(node) -> str:
    try:
        return clean_name(node.get_browse_name().Name)
    except Exception:
        return "<unknown>"


def read_node_value(node) -> Any:
    try:
        value = node.get_value()
        if hasattr(value, "to_string"):
            return value.to_string()
        return value
    except Exception as exc:
        return f"<read_error: {exc}>"


def get_node_data_type(node) -> Optional[str]:
    try:
        return node.get_data_type_as_variant_type().name
    except Exception:
        return None


def browse_recursive(node, path: str, out: List[Dict[str, Any]], max_depth: int, depth: int = 0) -> None:
    if depth > max_depth:
        return
    try:
        children = node.get_children()
    except Exception:
        return

    for child in children:
        name = node_browse_name(child)
        child_path = f"{path}/{name}" if path else name
        try:
            node_class = child.get_node_class()
        except Exception:
            node_class = None

        item: Dict[str, Any] = {
            "path": child_path,
            "browse_name": name,
            "node_id": child.nodeid.to_string(),
            "node_class": str(node_class).split(".")[-1] if node_class else None,
        }
        if node_class == ua.NodeClass.Variable:
            item["value"] = read_node_value(child)
            item["data_type"] = get_node_data_type(child)
        out.append(item)
        browse_recursive(child, child_path, out, max_depth, depth + 1)


def template_field_names(template: Path) -> Set[str]:
    return {clean_name(n.browse_name) for n in relevant_variables(parse_siome_nodeset(template))}


def associated_field_group(path: str) -> str:
    """Return the parent folder path, used to group associated fields."""
    return path.rsplit("/", 1)[0] if "/" in path else ""


def filter_template_matches(browsed: List[Dict[str, Any]], names: Set[str]) -> List[Dict[str, Any]]:
    matches = []
    for item in browsed:
        if item.get("node_class") != "Variable":
            continue
        if item.get("browse_name") in names:
            item = dict(item)
            item["associated_group"] = associated_field_group(item["path"])
            matches.append(item)
    return matches


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--ip", help="OPC UA server IP, e.g. 127.0.0.1")
    ap.add_argument("--port", type=int, default=4840)
    ap.add_argument("--endpoint", help="Full OPC UA endpoint. Overrides --ip/--port")
    ap.add_argument("--template", required=True, help="SiOME Format 5 XML template")
    ap.add_argument("--max-depth", type=int, default=12)
    ap.add_argument("--output", default="siome5_fetched_fields.json")
    args = ap.parse_args()

    endpoint = args.endpoint or f"opc.tcp://{args.ip}:{args.port}/siome5/server/"
    if not args.endpoint and not args.ip:
        raise SystemExit("Provide either --endpoint or --ip")

    template_names = template_field_names(Path(args.template))

    client = Client(endpoint)
    client.connect()
    try:
        objects = client.get_objects_node()
        browsed: List[Dict[str, Any]] = []
        browse_recursive(objects, "Objects", browsed, args.max_depth)
        matches = filter_template_matches(browsed, template_names)

        result = {
            "endpoint": endpoint,
            "template": str(args.template),
            "matched_field_count": len(matches),
            "fields": matches,
        }
        Path(args.output).write_text(json.dumps(result, indent=2, default=str), encoding="utf-8")
        print(json.dumps(result, indent=2, default=str))
    finally:
        client.disconnect()


if __name__ == "__main__":
    main()
