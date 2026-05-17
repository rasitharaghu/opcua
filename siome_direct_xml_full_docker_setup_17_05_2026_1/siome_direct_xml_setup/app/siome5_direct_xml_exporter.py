#!/usr/bin/env python3
"""
Direct SiOME/NodeSet2 XML exporter.

No intermediate JSON file is generated.

Flow:
  1. Load SiOME Format 5 template XML as an XML tree.
  2. Connect to OPC UA server.
  3. Browse runtime nodes dynamically from a start path, e.g. DeviceSet.
  4. For each runtime node, immediately update matching XML node in the template tree.
  5. Optionally add runtime nodes missing from the template.
  6. Write final reconstructed SiOME-style XML.

Matching order:
  - Relative path, e.g. DeviceSet.UTN_Number.AssetManagement...
  - NodeId, when available in the template
  - BrowseName fallback inside parent path
"""
from __future__ import annotations

import argparse
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict, Optional, List, Set

from opcua import Client, ua

from siome_nodeset_utils import (
    ET,
    UA_NS,
    UAX_NS,
    qn,
    localname,
    clean_browse_name,
    nodeid_to_path,
    path_parent,
    path_leaf,
    parse_template,
    build_template_index,
    ensure_headers,
    set_text_child,
    replace_value_element,
    write_xml,
)


@dataclass
class RuntimeNode:
    path: str
    nodeid: str
    browse_name: str
    display_name: Optional[str]
    description: Optional[str]
    node_class: str
    data_type: Optional[str]
    value: Any
    parent_path: Optional[str]
    type_definition: Optional[str]


def safe_call(fn, default=None):
    try:
        return fn()
    except Exception:
        return default


def variant_type_to_alias(vt) -> str:
    if vt is None:
        return "String"
    name = getattr(vt, "name", None) or str(vt).split(".")[-1]
    mapping = {
        "Boolean": "Boolean", "Byte": "Byte", "SByte": "Byte",
        "Int16": "Int16", "UInt16": "UInt32",
        "Int32": "Int32", "UInt32": "UInt32", "Integer": "Int64", "UInteger": "UInteger",
        "Int64": "Int64", "UInt64": "UInt64", "Float": "Float", "Double": "Double",
        "String": "String", "DateTime": "DateTime", "LocalizedText": "LocalizedText",
    }
    return mapping.get(name, name if name else "String")


def node_class_name(node) -> str:
    nc = safe_call(node.get_node_class, None)
    if nc is None:
        return "Unknown"
    return getattr(nc, "name", str(nc).split(".")[-1])


def read_runtime_node(node, path: str, parent_path: Optional[str]) -> RuntimeNode:
    browse = safe_call(node.get_browse_name, None)
    browse_name = clean_browse_name(str(browse.Name if browse is not None else path_leaf(path)))
    display = safe_call(lambda: node.get_display_name().Text, None)
    desc = safe_call(lambda: node.get_description().Text, None)
    nodeid = node.nodeid.to_string()
    cls = node_class_name(node)
    value = None
    datatype = None
    if cls == "Variable":
        value = safe_call(node.get_value, None)
        vt = safe_call(node.get_data_type_as_variant_type, None)
        datatype = variant_type_to_alias(vt)
    type_def = safe_call(lambda: node.get_type_definition().to_string(), None)
    return RuntimeNode(
        path=path,
        nodeid=nodeid,
        browse_name=browse_name,
        display_name=display,
        description=desc,
        node_class=cls,
        data_type=datatype,
        value=value,
        parent_path=parent_path,
        type_definition=type_def,
    )


def find_child_by_browse(parent, browse_name: str):
    target = browse_name.split("/", 1)[-1]
    for child in safe_call(parent.get_children, []) or []:
        bn = safe_call(child.get_browse_name, None)
        if bn is not None and clean_browse_name(bn.Name) == target:
            return child
    return None


def find_start_node(client: Client, start_path: str):
    """Find node under Objects by browse names, e.g. DeviceSet or DeviceSet.UTN_Number."""
    node = client.get_objects_node()
    if not start_path or start_path in {"Objects", "/"}:
        return node
    parts = [p for p in start_path.replace("Objects.", "").split(".") if p]
    for part in parts:
        nxt = find_child_by_browse(node, part)
        if nxt is None:
            raise RuntimeError(f"Could not find start path part '{part}' under {node}")
        node = nxt
    return node


def browse_and_update_direct(
    node,
    current_path: str,
    parent_path: Optional[str],
    template_index,
    root,
    path_to_xml: Dict[str, Any],
    add_missing: bool,
    visited: Set[str],
    max_depth: int,
    depth: int = 0,
) -> int:
    if depth > max_depth:
        return 0
    nodeid = node.nodeid.to_string()
    if nodeid in visited:
        return 0
    visited.add(nodeid)

    rt = read_runtime_node(node, current_path, parent_path)
    elem = find_matching_template_element(rt, template_index, path_to_xml)
    if elem is None and add_missing:
        elem = create_missing_xml_element(root, rt, path_to_xml)
    if elem is not None:
        update_xml_element_from_runtime(elem, rt)
        path_to_xml[rt.path] = elem

    count = 1
    for child in safe_call(node.get_children, []) or []:
        bn = safe_call(child.get_browse_name, None)
        if bn is None:
            continue
        child_name = clean_browse_name(bn.Name)
        # Avoid exporting OPC UA technical server branches when not explicitly starting there.
        if depth == 0 and child_name in {"Server"}:
            continue
        child_path = f"{current_path}.{child_name}" if current_path else child_name
        count += browse_and_update_direct(
            child,
            child_path,
            current_path,
            template_index,
            root,
            path_to_xml,
            add_missing,
            visited,
            max_depth,
            depth + 1,
        )
    return count


def find_matching_template_element(rt: RuntimeNode, template_index, path_to_xml: Dict[str, Any]):
    # 1) Prefer relative path match.
    if rt.path in template_index.by_path:
        return template_index.by_path[rt.path]
    if rt.path in path_to_xml:
        return path_to_xml[rt.path]
    # 2) NodeId match if server and template share NodeIds.
    if rt.nodeid in template_index.by_nodeid:
        return template_index.by_nodeid[rt.nodeid]
    # 3) BrowseName inside parent path fallback.
    parent = rt.parent_path
    if parent:
        candidate_path = f"{parent}.{rt.browse_name}"
        if candidate_path in template_index.by_path:
            return template_index.by_path[candidate_path]
    return None


def update_xml_element_from_runtime(elem, rt: RuntimeNode):
    # Keep original template NodeId if available; only fill if missing.
    if not elem.get("NodeId"):
        elem.set("NodeId", rt.nodeid)
    if not elem.get("BrowseName"):
        elem.set("BrowseName", rt.browse_name)
    if rt.data_type and localname(elem.tag) == "UAVariable":
        elem.set("DataType", rt.data_type)
    if rt.parent_path and not elem.get("ParentNodeId"):
        # ParentNodeId will be best-effort for newly created nodes. Template nodes usually already have it.
        pass
    if rt.display_name:
        set_text_child(elem, "DisplayName", rt.display_name)
    if rt.description:
        set_text_child(elem, "Description", rt.description)
    if localname(elem.tag) == "UAVariable":
        replace_value_element(elem, rt.data_type or elem.get("DataType") or "String", rt.value)


def create_missing_xml_element(root, rt: RuntimeNode, path_to_xml: Dict[str, Any]):
    tag = "UAVariable" if rt.node_class == "Variable" else "UAObject"
    elem = ET.SubElement(root, qn(UA_NS, tag))
    elem.set("NodeId", rt.nodeid)
    elem.set("BrowseName", rt.browse_name)
    if rt.parent_path and rt.parent_path in path_to_xml:
        parent_nodeid = path_to_xml[rt.parent_path].get("NodeId")
        if parent_nodeid:
            elem.set("ParentNodeId", parent_nodeid)
    if rt.data_type and tag == "UAVariable":
        elem.set("DataType", rt.data_type)
    set_text_child(elem, "DisplayName", rt.display_name or rt.browse_name)
    if rt.description:
        set_text_child(elem, "Description", rt.description)
    refs = ET.SubElement(elem, qn(UA_NS, "References"))
    if elem.get("ParentNodeId"):
        ref = ET.SubElement(refs, qn(UA_NS, "Reference"))
        ref.set("ReferenceType", "HasComponent")
        ref.set("IsForward", "false")
        ref.text = elem.get("ParentNodeId")
    if rt.type_definition:
        ref = ET.SubElement(refs, qn(UA_NS, "Reference"))
        ref.set("ReferenceType", "HasTypeDefinition")
        ref.text = rt.type_definition
    if tag == "UAVariable":
        replace_value_element(elem, rt.data_type or "String", rt.value)
    path_to_xml[rt.path] = elem
    return elem


def main():
    parser = argparse.ArgumentParser(description="Direct OPC UA -> SiOME/NodeSet2 XML exporter with no JSON intermediate.")
    parser.add_argument("--endpoint", required=True, help="OPC UA endpoint, e.g. opc.tcp://localhost:4840/siome5/server/")
    parser.add_argument("--template", required=True, help="SiOME Format 5 / NodeSet2 XML template")
    parser.add_argument("--output", required=True, help="Output reconstructed XML path")
    parser.add_argument("--start-path", default="DeviceSet", help="Browse path under Objects to export, default: DeviceSet")
    parser.add_argument("--add-missing", action="store_true", help="Add runtime nodes not present in template")
    parser.add_argument("--max-depth", type=int, default=100, help="Max browse recursion depth")
    args = parser.parse_args()

    template_path = Path(args.template)
    if not template_path.exists():
        raise FileNotFoundError(template_path)

    tree = parse_template(template_path)
    root = tree.getroot()
    template_index = build_template_index(root)
    path_to_xml = dict(template_index.by_path)

    client = Client(args.endpoint)
    client.connect()
    try:
        namespace_array = safe_call(lambda: client.get_node(ua.ObjectIds.Server_NamespaceArray).get_value(), []) or []
        ensure_headers(root, namespace_array)
        start_node = find_start_node(client, args.start_path)
        # Use requested start path as the runtime relative path to align with template paths.
        start_path = args.start_path.replace("Objects.", "").strip(".")
        visited: Set[str] = set()
        count = browse_and_update_direct(
            start_node,
            start_path,
            path_parent(start_path),
            template_index,
            root,
            path_to_xml,
            args.add_missing,
            visited,
            args.max_depth,
        )
        output = Path(args.output)
        output.parent.mkdir(parents=True, exist_ok=True)
        write_xml(tree, output)
        print(f"[OK] Direct XML export completed")
        print(f"[OK] Runtime nodes browsed: {count}")
        print(f"[OK] Output: {output}")
    finally:
        client.disconnect()


if __name__ == "__main__":
    main()
