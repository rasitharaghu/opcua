from __future__ import annotations

import argparse
import copy
import xml.dom.minidom as minidom
import xml.etree.ElementTree as ET
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict, List, Optional, Set

from opcua import Client, ua

UA_NS = "http://opcfoundation.org/UA/2011/03/UANodeSet.xsd"
UAX_NS = "http://opcfoundation.org/UA/2008/02/Types.xsd"
SI_NS = "http://www.siemens.com/OPCUA/2017/SimaticNodeSetExtensions"
XSI_NS = "http://www.w3.org/2001/XMLSchema-instance"

ET.register_namespace("", UA_NS)
ET.register_namespace("uax", UAX_NS)
ET.register_namespace("si", SI_NS)
ET.register_namespace("xsi", XSI_NS)


def qn(ns: str, tag: str) -> str:
    return f"{{{ns}}}{tag}"


def safe(fn, default=None):
    try:
        return fn()
    except Exception:
        return default


@dataclass
class NodeRecord:
    node_class: str
    node_id: str
    browse_name: str
    display_name: str
    description: Optional[str]
    parent_node_id: Optional[str]
    parent_ref: str
    data_type: Optional[str] = None
    value_rank: Optional[int] = None
    access_level: Optional[int] = None
    user_access_level: Optional[int] = None
    value: Any = None
    type_definition: Optional[str] = None


def browse_name_xml(node) -> str:
    bn = safe(node.get_browse_name)
    if not bn:
        return node.nodeid.to_string()
    return f"{bn.NamespaceIndex}:{bn.Name}" if bn.NamespaceIndex else bn.Name


def display_name(node) -> str:
    dn = safe(node.get_display_name)
    if dn and getattr(dn, "Text", None):
        return dn.Text
    bn = safe(node.get_browse_name)
    return bn.Name if bn else node.nodeid.to_string()


def description(node) -> Optional[str]:
    d = safe(node.get_description)
    return d.Text if d and getattr(d, "Text", None) else None


def node_class_name(node) -> Optional[str]:
    nc = safe(node.get_node_class)
    if nc == ua.NodeClass.Object:
        return "UAObject"
    if nc == ua.NodeClass.Variable:
        return "UAVariable"
    return None


def datatype_name(node) -> Optional[str]:
    vt = safe(node.get_data_type_as_variant_type)
    if vt is not None:
        name = getattr(vt, "name", str(vt)).split(".")[-1]
        # Keep OPC UA alias spelling.
        return name
    return safe(lambda: node.get_data_type().to_string())


def attr_int(node, attr_id) -> Optional[int]:
    dv = safe(lambda: node.get_attribute(attr_id))
    try:
        v = dv.Value.Value
        if hasattr(v, "value"):
            return int(v.value)
        return int(v)
    except Exception:
        return None


def type_definition(node) -> Optional[str]:
    td = safe(node.get_type_definition)
    return td.to_string() if td is not None else None


def find_child_by_browse_name(parent, name: str):
    for c in safe(parent.get_children, []) or []:
        bn = safe(c.get_browse_name)
        if bn and bn.Name == name:
            return c
    return None


def resolve_start_node(client: Client, start_path: str):
    node = client.get_objects_node()
    for part in [p for p in start_path.split("/") if p]:
        node = find_child_by_browse_name(node, part)
        if node is None:
            raise RuntimeError(f"Could not find start path under Objects: {start_path}")
    return node


def browse(node, records: Dict[str, NodeRecord], visited: Set[str], parent_id: Optional[str], parent_ref: str, depth: int, max_depth: int):
    if depth > max_depth:
        return
    nid = node.nodeid.to_string()
    if nid in visited:
        return
    visited.add(nid)

    nc = node_class_name(node)
    if nc:
        rec = NodeRecord(
            node_class=nc,
            node_id=nid,
            browse_name=browse_name_xml(node),
            display_name=display_name(node),
            description=description(node),
            parent_node_id=parent_id,
            parent_ref=parent_ref,
            type_definition=type_definition(node),
        )
        if nc == "UAVariable":
            rec.data_type = datatype_name(node)
            rec.value = safe(node.get_value)
            rec.value_rank = attr_int(node, ua.AttributeIds.ValueRank)
            rec.access_level = attr_int(node, ua.AttributeIds.AccessLevel)
            rec.user_access_level = attr_int(node, ua.AttributeIds.UserAccessLevel)
        records[nid] = rec

    for child in safe(node.get_children, []) or []:
        # Old python-opcua get_children() does not tell whether it was HasComponent or HasProperty.
        # Infer HasProperty for children under variables; otherwise HasComponent.
        child_ref = "HasProperty" if nc == "UAVariable" else "HasComponent"
        browse(child, records, visited, nid, child_ref, depth + 1, max_depth)


def serialize_value(el: ET.Element, data_type: Optional[str], value: Any):
    if value is None:
        return
    value_el = ET.SubElement(el, qn(UA_NS, "Value"))

    if isinstance(value, ua.LocalizedText):
        lt = ET.SubElement(value_el, qn(UAX_NS, "LocalizedText"))
        text = ET.SubElement(lt, qn(UAX_NS, "Text"))
        text.text = value.Text or ""
        return

    if isinstance(value, list):
        item_type = data_type or "String"
        list_el = ET.SubElement(value_el, qn(UAX_NS, f"ListOf{item_type}"))
        for item in value:
            item_el = ET.SubElement(list_el, qn(UAX_NS, item_type))
            item_el.text = str(item)
        return

    dt = data_type or "String"
    allowed = {"Boolean", "Byte", "SByte", "Int16", "UInt16", "Int32", "UInt32", "Int64", "UInt64", "UInteger", "Float", "Double", "String", "DateTime", "UtcTime", "Duration"}
    if dt not in allowed:
        dt = "String"
    child = ET.SubElement(value_el, qn(UAX_NS, dt))
    if isinstance(value, bool):
        child.text = "true" if value else "false"
    else:
        child.text = str(value)


def copy_header_from_template(root: ET.Element, template: Optional[Path]):
    if not template:
        return False
    src = ET.parse(template).getroot()
    copied = False
    for child in list(src):
        local = child.tag.split("}")[-1]
        if local in {"NamespaceUris", "Models", "Aliases", "Extensions"}:
            root.append(copy.deepcopy(child))
            copied = True
    return copied


def add_generated_header(root: ET.Element, namespace_array: List[str]):
    ns_el = ET.SubElement(root, qn(UA_NS, "NamespaceUris"))
    # NodeSet NamespaceUris excludes the standard ns=0 URI in many exports.
    for uri in namespace_array[1:] if len(namespace_array) > 1 else namespace_array:
        if uri:
            u = ET.SubElement(ns_el, qn(UA_NS, "Uri"))
            u.text = uri

    aliases = ET.SubElement(root, qn(UA_NS, "Aliases"))
    basic = {
        "Boolean": "i=1", "Byte": "i=3", "Int16": "i=4", "Int32": "i=6", "UInt32": "i=7",
        "Int64": "i=8", "Double": "i=11", "DateTime": "i=13", "String": "i=12",
        "LocalizedText": "i=21", "UInteger": "i=28", "Duration": "i=290", "UtcTime": "i=294",
        "HasComponent": "i=47", "HasProperty": "i=46", "HasTypeDefinition": "i=40",
    }
    for alias, value in basic.items():
        a = ET.SubElement(aliases, qn(UA_NS, "Alias"), {"Alias": alias})
        a.text = value


def append_record(root: ET.Element, r: NodeRecord, include_values: bool):
    attrs = {"NodeId": r.node_id, "BrowseName": r.browse_name}
    if r.parent_node_id:
        attrs["ParentNodeId"] = r.parent_node_id
    if r.node_class == "UAVariable" and r.data_type:
        attrs["DataType"] = r.data_type
    if r.value_rank is not None and r.value_rank != -1:
        attrs["ValueRank"] = str(r.value_rank)
    if r.access_level is not None:
        attrs["AccessLevel"] = str(r.access_level)
    if r.user_access_level is not None:
        attrs["UserAccessLevel"] = str(r.user_access_level)

    el = ET.SubElement(root, qn(UA_NS, r.node_class), attrs)
    dn = ET.SubElement(el, qn(UA_NS, "DisplayName"))
    dn.text = r.display_name
    if r.description:
        de = ET.SubElement(el, qn(UA_NS, "Description"))
        de.text = r.description

    refs = ET.SubElement(el, qn(UA_NS, "References"))
    if r.parent_node_id:
        ref = ET.SubElement(refs, qn(UA_NS, "Reference"), {"ReferenceType": r.parent_ref, "IsForward": "false"})
        ref.text = r.parent_node_id
    if r.type_definition:
        ref = ET.SubElement(refs, qn(UA_NS, "Reference"), {"ReferenceType": "HasTypeDefinition"})
        ref.text = r.type_definition

    if include_values and r.node_class == "UAVariable":
        serialize_value(el, r.data_type, r.value)


def export(endpoint: str, output: Path, start_path: str, template: Optional[Path], max_depth: int, include_values: bool):
    client = Client(endpoint)
    client.connect()
    try:
        ns_array = safe(lambda: client.get_node(ua.NodeId(2255, 0)).get_value(), []) or []
        start = resolve_start_node(client, start_path)
        records: Dict[str, NodeRecord] = {}
        browse(start, records, set(), None, "Organizes", 0, max_depth)

        root = ET.Element(qn(UA_NS, "UANodeSet"), {
            "LastModified": "2026-05-17T00:00:00Z",
            qn(XSI_NS, "schemaLocation"): "http://opcfoundation.org/UA/2011/03/UANodeSet.xsd UANodeSet.xsd",
        })
        copied = copy_header_from_template(root, template)
        if not copied:
            add_generated_header(root, ns_array)

        # Include selected root and descendants. This avoids unrelated Server/Namespaces nodes.
        for r in records.values():
            append_record(root, r, include_values)

        raw = ET.tostring(root, encoding="utf-8", xml_declaration=True)
        pretty = minidom.parseString(raw).toprettyxml(indent="    ", encoding="utf-8")
        output.write_bytes(pretty)
        print(f"Exported {len(records)} nodes from Objects/{start_path} -> {output}")
    finally:
        client.disconnect()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--endpoint", default="opc.tcp://127.0.0.1:4840/siome5/server/")
    ap.add_argument("--output", default="reconstructed_siome5_nodeset.xml")
    ap.add_argument("--start-path", default="DeviceSet", help="Browse path under Objects to export. Use DeviceSet for your SiOME model.")
    ap.add_argument("--template", help="Optional SiOME XML template. Only header sections are copied; nodes are fetched from OPC UA server.")
    ap.add_argument("--max-depth", type=int, default=50)
    ap.add_argument("--no-values", action="store_true", help="Export structure only, without runtime <Value> elements")
    args = ap.parse_args()
    export(args.endpoint, Path(args.output), args.start_path, Path(args.template) if args.template else None, args.max_depth, not args.no_values)


if __name__ == "__main__":
    main()
