"""
Export a live OPC UA server address space into a SiOME / OPC UA NodeSet2-style XML.

This script is intended to be used together with:
  - siome5_simulated_server.py
  - siome5_dynamic_client_parser.py

What it does:
  1. Connects to an OPC UA endpoint by --endpoint or --ip/--port.
  2. Recursively browses from Objects.
  3. Fetches node attributes: NodeId, BrowseName, DisplayName, Description,
     NodeClass, DataType, ValueRank, AccessLevel, UserAccessLevel, Value.
  4. Fetches parent-child references and type definition where available.
  5. Writes a UANodeSet XML file that follows the same style as SiOME Format 5
     / OPC UA NodeSet2 XML.

Important practical note:
  A live OPC UA server does not always expose every original SiOME XML section
  such as <Extensions>, SiOME generator hash, and aliases. If --template is
  provided, this exporter copies those header sections from the original SiOME
  XML and then writes the dynamically fetched runtime nodes.

Example:
  python opcua_to_siome5_xml_exporter.py \
      --endpoint opc.tcp://127.0.0.1:4840/siome5/server/ \
      --template AtlasCopco-Tools.Nodeset2_ToBeWantedSample.xml \
      --output reconstructed_siome5_nodeset.xml
"""
from __future__ import annotations

import argparse
import copy
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Optional, Set, Tuple
import xml.dom.minidom as minidom
import xml.etree.ElementTree as ET

from opcua import Client, ua

UA_NS = "http://opcfoundation.org/UA/2011/03/UANodeSet.xsd"
UAX_NS = "http://opcfoundation.org/UA/2008/02/Types.xsd"
SI_NS = "http://www.siemens.com/OPCUA/2017/SimaticNodeSetExtensions"
XSI_NS = "http://www.w3.org/2001/XMLSchema-instance"
XSD_NS = "http://www.w3.org/2001/XMLSchema"

ET.register_namespace("", UA_NS)
ET.register_namespace("uax", UAX_NS)
ET.register_namespace("si", SI_NS)
ET.register_namespace("xsi", XSI_NS)
ET.register_namespace("xsd", XSD_NS)


@dataclass
class ExportedNode:
    node_class: str
    node_id: str
    browse_name: str
    display_name: str
    parent_node_id: Optional[str]
    parent_reference_type: str = "HasComponent"
    data_type: Optional[str] = None
    value_rank: Optional[int] = None
    access_level: Optional[int] = None
    user_access_level: Optional[int] = None
    description: Optional[str] = None
    value: Any = None
    type_definition: Optional[str] = None
    children: List[str] = field(default_factory=list)


def qn(ns: str, tag: str) -> str:
    return f"{{{ns}}}{tag}"


def clean_endpoint(ip: Optional[str], port: int, endpoint: Optional[str]) -> str:
    if endpoint:
        return endpoint
    if not ip:
        raise SystemExit("Provide either --endpoint or --ip")
    return f"opc.tcp://{ip}:{port}/siome5/server/"


def browse_name_to_xml(bn: ua.QualifiedName) -> str:
    # SiOME NodeSet XML uses BrowseName like "4:Temperature" when namespace index is non-zero.
    if bn.NamespaceIndex and bn.NamespaceIndex > 0:
        return f"{bn.NamespaceIndex}:{bn.Name}"
    return bn.Name


def variant_type_to_nodeset_datatype(vtype: ua.VariantType) -> str:
    mapping = {
        ua.VariantType.Boolean: "Boolean",
        ua.VariantType.SByte: "SByte",
        ua.VariantType.Byte: "Byte",
        ua.VariantType.Int16: "Int16",
        ua.VariantType.UInt16: "UInt16",
        ua.VariantType.Int32: "Int32",
        ua.VariantType.UInt32: "UInt32",
        ua.VariantType.Int64: "Int64",
        ua.VariantType.UInt64: "UInt64",
        ua.VariantType.Float: "Float",
        ua.VariantType.Double: "Double",
        ua.VariantType.String: "String",
        ua.VariantType.DateTime: "DateTime",
        ua.VariantType.LocalizedText: "LocalizedText",
        ua.VariantType.ByteString: "ByteString",
    }
    return mapping.get(vtype, getattr(vtype, "name", "String"))


def safe_get(callable_obj, default=None):
    try:
        return callable_obj()
    except Exception:
        return default


def read_display_name(node) -> str:
    dn = safe_get(node.get_display_name)
    if dn is not None and getattr(dn, "Text", None):
        return dn.Text
    bn = safe_get(node.get_browse_name)
    return bn.Name if bn else ""


def read_description(node) -> Optional[str]:
    desc = safe_get(node.get_description)
    if desc is not None and getattr(desc, "Text", None):
        return desc.Text
    return None


def read_data_type(node) -> Optional[str]:
    # Prefer VariantType name because it maps to NodeSet aliases like Double/String.
    vtype = safe_get(node.get_data_type_as_variant_type)
    if vtype is not None:
        return variant_type_to_nodeset_datatype(vtype)
    dt_nodeid = safe_get(lambda: node.get_data_type().to_string())
    return dt_nodeid


def read_value(node) -> Any:
    return safe_get(node.get_value, None)


def get_type_definition_nodeid(node) -> Optional[str]:
    td = safe_get(node.get_type_definition)
    try:
        return td.to_string() if td is not None else None
    except Exception:
        return None


def get_value_rank(node) -> Optional[int]:
    attr = safe_get(lambda: node.get_attribute(ua.AttributeIds.ValueRank))
    try:
        return int(attr.Value.Value)
    except Exception:
        return None


def get_access_level(node, attr_id: ua.AttributeIds) -> Optional[int]:
    attr = safe_get(lambda: node.get_attribute(attr_id))
    try:
        value = attr.Value.Value
        if isinstance(value, int):
            return value
        if hasattr(value, "value"):
            return int(value.value)
        return int(value)
    except Exception:
        return None


def get_node_class_name(node) -> Optional[str]:
    nc = safe_get(node.get_node_class)
    if nc == ua.NodeClass.Object:
        return "UAObject"
    if nc == ua.NodeClass.Variable:
        return "UAVariable"
    return None


def browse_tree(node, nodes: Dict[str, ExportedNode], visited: Set[str], parent_node_id: Optional[str],
                max_depth: int, depth: int = 0) -> None:
    if depth > max_depth:
        return

    node_id = node.nodeid.to_string()
    if node_id in visited:
        return
    visited.add(node_id)

    node_class = get_node_class_name(node)
    if node_class in {"UAObject", "UAVariable"}:
        bn = safe_get(node.get_browse_name)
        browse_name = browse_name_to_xml(bn) if bn else node_id
        item = ExportedNode(
            node_class=node_class,
            node_id=node_id,
            browse_name=browse_name,
            display_name=read_display_name(node),
            description=read_description(node),
            parent_node_id=parent_node_id,
            type_definition=get_type_definition_nodeid(node),
        )
        if node_class == "UAVariable":
            item.data_type = read_data_type(node)
            item.value = read_value(node)
            item.value_rank = get_value_rank(node)
            item.access_level = get_access_level(node, ua.AttributeIds.AccessLevel)
            item.user_access_level = get_access_level(node, ua.AttributeIds.UserAccessLevel)
        nodes[node_id] = item

    children = safe_get(node.get_children, []) or []
    for child in children:
        child_id = child.nodeid.to_string()
        if node_id in nodes:
            nodes[node_id].children.append(child_id)
        browse_tree(child, nodes, visited, node_id, max_depth, depth + 1)


def copy_template_header(template: Optional[Path], root: ET.Element) -> None:
    """Copy NamespaceUris, Models, Aliases, Extensions from a SiOME XML template if supplied."""
    if not template:
        return
    src_root = ET.parse(template).getroot()
    wanted = {"NamespaceUris", "Models", "Aliases", "Extensions"}
    for child in list(src_root):
        local = child.tag.split("}")[-1]
        if local in wanted:
            root.append(copy.deepcopy(child))


def add_namespace_uris_if_missing(root: ET.Element, namespace_array: List[str]) -> None:
    if root.find(qn(UA_NS, "NamespaceUris")) is not None:
        return
    ns_el = ET.SubElement(root, qn(UA_NS, "NamespaceUris"))
    for uri in namespace_array:
        if uri:
            uri_el = ET.SubElement(ns_el, qn(UA_NS, "Uri"))
            uri_el.text = uri


def serialize_value(parent: ET.Element, data_type: Optional[str], value: Any) -> None:
    if value is None:
        return
    value_el = ET.SubElement(parent, qn(UA_NS, "Value"))
    dt = data_type or type(value).__name__

    if isinstance(value, ua.LocalizedText):
        lt = ET.SubElement(value_el, qn(UAX_NS, "LocalizedText"))
        text = ET.SubElement(lt, qn(UAX_NS, "Text"))
        text.text = value.Text or ""
        return

    if isinstance(value, list):
        # Generic list serialization. Useful for arrays and enum strings.
        list_tag = f"ListOf{dt if dt else 'String'}"
        list_el = ET.SubElement(value_el, qn(UAX_NS, list_tag))
        for item in value:
            item_el = ET.SubElement(list_el, qn(UAX_NS, dt if dt else "String"))
            item_el.text = str(item)
        return

    tag = dt
    # Normalize common Python runtime values from simplified simulator.
    if isinstance(value, bool):
        tag = "Boolean"
        text_value = "true" if value else "false"
    elif isinstance(value, int) and dt in {"Byte", "SByte", "Int16", "UInt16", "Int32", "UInt32", "Int64", "UInt64", "UInteger"}:
        text_value = str(value)
    elif isinstance(value, float) and dt in {"Float", "Double", "Duration"}:
        text_value = str(value)
    else:
        tag = tag if tag in {"Boolean", "Byte", "SByte", "Int16", "UInt16", "Int32", "UInt32", "Int64", "UInt64", "UInteger", "Float", "Double", "String", "DateTime", "UtcTime", "Duration"} else "String"
        text_value = str(value)

    child = ET.SubElement(value_el, qn(UAX_NS, tag))
    child.text = text_value


def append_node_xml(root: ET.Element, n: ExportedNode) -> None:
    attrs: Dict[str, str] = {
        "NodeId": n.node_id,
        "BrowseName": n.browse_name,
    }
    if n.parent_node_id:
        attrs["ParentNodeId"] = n.parent_node_id
    if n.node_class == "UAVariable" and n.data_type:
        attrs["DataType"] = n.data_type
    if n.node_class == "UAVariable" and n.value_rank is not None and n.value_rank != -1:
        attrs["ValueRank"] = str(n.value_rank)
    if n.access_level is not None:
        attrs["AccessLevel"] = str(n.access_level)
    if n.user_access_level is not None:
        attrs["UserAccessLevel"] = str(n.user_access_level)

    el = ET.SubElement(root, qn(UA_NS, n.node_class), attrs)
    dn = ET.SubElement(el, qn(UA_NS, "DisplayName"))
    dn.text = n.display_name or n.browse_name.split(":", 1)[-1]
    if n.description:
        desc = ET.SubElement(el, qn(UA_NS, "Description"))
        desc.text = n.description

    refs_el = ET.SubElement(el, qn(UA_NS, "References"))
    if n.parent_node_id:
        parent_ref = ET.SubElement(refs_el, qn(UA_NS, "Reference"), {
            "ReferenceType": n.parent_reference_type,
            "IsForward": "false",
        })
        parent_ref.text = n.parent_node_id
    if n.type_definition:
        type_ref = ET.SubElement(refs_el, qn(UA_NS, "Reference"), {
            "ReferenceType": "HasTypeDefinition",
        })
        type_ref.text = n.type_definition

    if n.node_class == "UAVariable":
        serialize_value(el, n.data_type, n.value)


def export_nodeset(endpoint: str, output: Path, template: Optional[Path], max_depth: int) -> None:
    client = Client(endpoint)
    client.connect()
    try:
        ns_array = safe_get(lambda: client.get_node(ua.NodeId(2255, 0)).get_value(), []) or []
        objects = client.get_objects_node()
        nodes: Dict[str, ExportedNode] = {}
        browse_tree(objects, nodes, set(), None, max_depth)

        root = ET.Element(qn(UA_NS, "UANodeSet"), {
            "LastModified": "2026-05-16T00:00:00Z",
            qn(XSI_NS, "schemaLocation"): "http://opcfoundation.org/UA/2011/03/UANodeSet.xsd UANodeSet.xsd",
        })
        copy_template_header(template, root)
        add_namespace_uris_if_missing(root, ns_array)

        # Do not export the standard Objects folder itself; export its children and descendants.
        for node_id, n in list(nodes.items()):
            if node_id == "i=85":  # Objects folder
                continue
            append_node_xml(root, n)

        rough = ET.tostring(root, encoding="utf-8", xml_declaration=True)
        pretty = minidom.parseString(rough).toprettyxml(indent="    ", encoding="utf-8")
        output.write_bytes(pretty)
        print(f"Exported {len(nodes) - 1} nodes to {output}")
    finally:
        client.disconnect()


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--ip", help="OPC UA server IP, e.g. 127.0.0.1")
    ap.add_argument("--port", type=int, default=4840)
    ap.add_argument("--endpoint", help="Full OPC UA endpoint. Overrides --ip/--port")
    ap.add_argument("--template", help="Optional original SiOME Format 5 / NodeSet2 XML template. Header sections are copied.")
    ap.add_argument("--output", default="reconstructed_siome5_nodeset.xml")
    ap.add_argument("--max-depth", type=int, default=20)
    args = ap.parse_args()

    endpoint = clean_endpoint(args.ip, args.port, args.endpoint)
    export_nodeset(endpoint, Path(args.output), Path(args.template) if args.template else None, args.max_depth)


if __name__ == "__main__":
    main()
