from __future__ import annotations

import argparse
import copy
import json
import os
from pathlib import Path
from typing import Any, Dict, List, Optional, Set
import xml.etree.ElementTree as ET

from opcua import Client

from siome_nodeset_common import (
    NS, UA_NS, UAX_NS, append_node_near_parent, clear_value, clone_node_for_new_runtime,
    find_nodes, get_child_text, indent, index_template_nodes, local_browse_name,
    normalized_path_from_nodeid, qn, read_template, replace_value, set_or_create_text,
)


def safe_call(fn, default=None):
    try:
        return fn()
    except Exception:
        return default


def variant_to_python(value: Any) -> Any:
    if value is None:
        return None
    if hasattr(value, "Text"):
        return value.Text
    if isinstance(value, bytes):
        return value.hex()
    try:
        json.dumps(value)
        return value
    except TypeError:
        return str(value)


def qname_to_prefixed(qn_obj) -> str:
    return f"{qn_obj.NamespaceIndex}:{qn_obj.Name}"


def node_class_str(node) -> str:
    cls = safe_call(node.get_node_class, None)
    if cls is None:
        return "Unknown"
    return getattr(cls, "name", str(cls)).replace("NodeClass.", "")


def nodeid_str(node) -> str:
    return node.nodeid.to_string()


def browse_name_str(node) -> str:
    return qname_to_prefixed(node.get_browse_name())


def display_name_str(node) -> str:
    dn = safe_call(node.get_display_name, None)
    return getattr(dn, "Text", None) or safe_call(lambda: node.get_browse_name().Name, "")


def data_type_str(node) -> Optional[str]:
    dt = safe_call(node.get_data_type, None)
    return dt.to_string() if dt else None


def type_definition_str(node) -> Optional[str]:
    td = safe_call(node.get_type_definition, None)
    return td.to_string() if td else None


def read_value(node) -> Any:
    if node_class_str(node) != "Variable":
        return None
    return variant_to_python(safe_call(node.get_value, None))


def get_namespace_array(client: Client) -> List[str]:
    # Standard node Server_NamespaceArray = i=2255
    arr = safe_call(lambda: client.get_node("i=2255").get_value(), None)
    return list(arr) if arr else []


def find_start_nodes(client: Client, start_path: str) -> List[Any]:
    """Find nodes whose NodeId string path contains/ends with start_path under Objects."""
    objects = client.get_objects_node()
    wanted = start_path.strip(".")
    found = []
    visited: Set[str] = set()
    def rec(node, depth=0):
        if depth > 60:
            return
        for child in safe_call(node.get_children, []) or []:
            nid = nodeid_str(child)
            if nid in visited:
                continue
            visited.add(nid)
            path = normalized_path_from_nodeid(nid)
            bname = local_browse_name(safe_call(lambda: browse_name_str(child), ""))
            if path.endswith(wanted) or path.endswith("Objects." + wanted) or bname == wanted:
                found.append(child)
            rec(child, depth + 1)
    rec(objects)
    return found or [objects]


def collect_runtime_nodes(start_nodes: List[Any], max_depth: int) -> Dict[str, Dict[str, Any]]:
    runtime: Dict[str, Dict[str, Any]] = {}
    visited: Set[str] = set()

    def rec(node, parent_nodeid: Optional[str], depth: int):
        if depth > max_depth:
            return
        nid = nodeid_str(node)
        if nid in visited:
            return
        visited.add(nid)
        bname = safe_call(lambda: browse_name_str(node), "")
        item = {
            "nodeid": nid,
            "path": normalized_path_from_nodeid(nid),
            "parent_nodeid": parent_nodeid,
            "browse_name": bname,
            "display_name": display_name_str(node),
            "description": getattr(safe_call(node.get_description, None), "Text", None),
            "node_class": node_class_str(node),
            "data_type": data_type_str(node),
            "type_definition": type_definition_str(node),
            "value": read_value(node),
        }
        if item["path"]:
            runtime[item["path"]] = item
        for child in safe_call(node.get_children, []) or []:
            rec(child, nid, depth + 1)
    for s in start_nodes:
        rec(s, None, 0)
    return runtime


def update_template_node_from_runtime(el: ET.Element, rt: Dict[str, Any], update_values: bool = True, preserve_template_values_when_server_none: bool = True) -> None:
    # Keep template NodeId/BrowseName/ParentNodeId to preserve exact SiOME style, but update text/value from live server.
    set_or_create_text(el, "DisplayName", rt.get("display_name") or local_browse_name(rt.get("browse_name")))
    if rt.get("description"):
        set_or_create_text(el, "Description", rt["description"])
    if el.tag.endswith("UAVariable"):
        if rt.get("data_type"):
            # Use template DataType if already present because it may use aliases like Double/String.
            el.attrib.setdefault("DataType", rt["data_type"])
        if update_values:
            if rt.get("value") is not None:
                replace_value(el, el.attrib.get("DataType") or rt.get("data_type") or "String", rt.get("value"), keep_existing_complex=True)
            elif not preserve_template_values_when_server_none:
                clear_value(el)


def remove_non_runtime_template_nodes(root: ET.Element, runtime_paths: Set[str], keep_header_namespace_metadata: bool) -> int:
    removed = 0
    for el in list(root):
        if el.tag not in {qn(UA_NS, "UAObject"), qn(UA_NS, "UAVariable")}:
            continue
        path = normalized_path_from_nodeid(el.attrib.get("NodeId", ""))
        if keep_header_namespace_metadata and "Objects.Server.Namespaces" in path:
            continue
        if path and path not in runtime_paths:
            root.remove(el)
            removed += 1
    return removed


def add_runtime_nodes_missing_from_template(root: ET.Element, template_index: Dict[str, ET.Element], runtime: Dict[str, Dict[str, Any]]) -> int:
    added = 0
    for path, rt in runtime.items():
        if path in template_index:
            continue
        # Skip root Objects itself and standard server objects.
        if path in {"Objects", "Objects.Server"} or path.startswith("Objects.Server."):
            continue
        new_el = clone_node_for_new_runtime(rt)
        append_node_near_parent(root, new_el, rt.get("parent_nodeid"))
        added += 1
    return added


def write_namespace_array(root: ET.Element, namespace_array: List[str], replace: bool = False) -> None:
    if not namespace_array:
        return
    nsuris = root.find("ua:NamespaceUris", NS)
    if nsuris is None:
        # Place before Models/Aliases if possible.
        nsuris = ET.Element(qn(UA_NS, "NamespaceUris"))
        root.insert(0, nsuris)
    if replace:
        nsuris.clear()
        # OPC UA namespace index 0 is standard; NodeSet NamespaceUris usually omits it.
        for uri in namespace_array[1:]:
            u = ET.SubElement(nsuris, qn(UA_NS, "Uri"))
            u.text = uri


def export_template_merge(endpoint: str, template: str, output: str, start_path: str, add_missing: bool, remove_absent: bool, max_depth: int, replace_namespace_uris: bool) -> Dict[str, Any]:
    tree, root = read_template(template)
    template_index = index_template_nodes(root)

    client = Client(endpoint)
    client.connect()
    try:
        namespace_array = get_namespace_array(client)
        start_nodes = find_start_nodes(client, start_path)
        runtime = collect_runtime_nodes(start_nodes, max_depth=max_depth)
    finally:
        client.disconnect()

    matched = 0
    for path, rt in runtime.items():
        el = template_index.get(path)
        if el is not None:
            update_template_node_from_runtime(el, rt)
            matched += 1

    removed = 0
    if remove_absent:
        removed = remove_non_runtime_template_nodes(root, set(runtime.keys()), keep_header_namespace_metadata=True)

    added = 0
    if add_missing:
        added = add_runtime_nodes_missing_from_template(root, template_index, runtime)

    write_namespace_array(root, namespace_array, replace=replace_namespace_uris)
    indent(root)
    tree.write(output, encoding="utf-8", xml_declaration=True)
    return {
        "endpoint": endpoint,
        "template": template,
        "output": output,
        "runtime_nodes": len(runtime),
        "template_nodes": len(template_index),
        "matched_nodes": matched,
        "added_nodes": added,
        "removed_nodes": removed,
    }


def main():
    ap = argparse.ArgumentParser(description="Template-assisted SiOME Format 5 / NodeSet2 XML exporter.")
    ap.add_argument("--endpoint", required=True, help="OPC UA endpoint, e.g. opc.tcp://127.0.0.1:4840/siome5/server/")
    ap.add_argument("--template", required=True, help="Original SiOME Format 5 NodeSet2 XML template")
    ap.add_argument("--output", required=True, help="Final reconstructed XML")
    ap.add_argument("--start-path", default="DeviceSet", help="Browse start path/name under Objects. Default: DeviceSet")
    ap.add_argument("--add-missing", action="store_true", help="Add server nodes that do not exist in the template")
    ap.add_argument("--remove-absent", action="store_true", help="Remove template nodes that are not present in the runtime server")
    ap.add_argument("--replace-namespace-uris", action="store_true", help="Replace template NamespaceUris with runtime NamespaceArray")
    ap.add_argument("--max-depth", type=int, default=80)
    ap.add_argument("--report", default=None)
    args = ap.parse_args()

    report = export_template_merge(
        endpoint=args.endpoint,
        template=args.template,
        output=args.output,
        start_path=args.start_path,
        add_missing=args.add_missing,
        remove_absent=args.remove_absent,
        max_depth=args.max_depth,
        replace_namespace_uris=args.replace_namespace_uris,
    )
    print(json.dumps(report, indent=2))
    if args.report:
        with open(args.report, "w", encoding="utf-8") as f:
            json.dump(report, f, indent=2)

if __name__ == "__main__":
    main()
