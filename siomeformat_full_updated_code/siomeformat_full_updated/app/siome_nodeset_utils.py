from __future__ import annotations

import json
import re
import xml.etree.ElementTree as ET
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Optional

UA_NS = "http://opcfoundation.org/UA/2011/03/UANodeSet.xsd"
UAX_NS = "http://opcfoundation.org/UA/2008/02/Types.xsd"
NS = {"ua": UA_NS, "uax": UAX_NS}


@dataclass
class NodeDef:
    xml_tag: str
    node_id: str
    browse_name: str
    browse_name_text: str
    browse_ns: int
    parent_node_id: Optional[str]
    data_type: Optional[str] = None
    value_rank: Optional[str] = None
    access_level: Optional[str] = None
    user_access_level: Optional[str] = None
    display_name: str = ""
    description: str = ""
    value: Any = None
    type_definition: Optional[str] = None
    parent_reference_type: str = "HasComponent"
    references: List[Dict[str, str]] = field(default_factory=list)
    children: List[str] = field(default_factory=list)


def local_name(tag: str) -> str:
    return tag.split("}", 1)[-1] if "}" in tag else tag


def strip_browse_ns(browse_name: str) -> str:
    return browse_name.split(":", 1)[1] if ":" in browse_name else browse_name


def browse_ns_index(browse_name: str) -> int:
    if ":" in browse_name:
        p = browse_name.split(":", 1)[0]
        if p.isdigit():
            return int(p)
    return 0


def nodeid_to_string_identifier(node_id: str) -> str:
    """Return string part of a NodeId if possible. ns=6;s=A.B -> A.B"""
    if ";s=" in node_id:
        return node_id.split(";s=", 1)[1]
    return node_id


def remap_nodeid_namespace(node_id: Optional[str], old_ns: int, new_ns: int) -> Optional[str]:
    if not node_id:
        return node_id
    return re.sub(rf"^ns={old_ns};", f"ns={new_ns};", node_id)


def detect_model_namespace_index(nodes: Dict[str, NodeDef]) -> int:
    """Best effort: template usually has main model in highest namespace index, e.g. ns=6."""
    max_ns = 1
    for nid in nodes:
        m = re.match(r"ns=(\d+);", nid)
        if m:
            max_ns = max(max_ns, int(m.group(1)))
    return max_ns


def extract_value(value_el: Optional[ET.Element]) -> Any:
    if value_el is None:
        return None
    if len(value_el) == 0:
        return value_el.text
    first = list(value_el)[0]
    tag = local_name(first.tag)

    # Simple scalar values
    if tag in {
        "Boolean", "Byte", "SByte", "Int16", "UInt16", "Int32", "UInt32", "Int64", "UInt64",
        "UInteger", "Float", "Double", "String", "DateTime", "UtcTime", "Duration"
    }:
        text = first.text or ""
        try:
            if tag == "Boolean":
                return text.lower() == "true"
            if tag in {"Byte", "SByte", "Int16", "UInt16", "Int32", "UInt32", "Int64", "UInt64", "UInteger"}:
                return int(text)
            if tag in {"Float", "Double", "Duration"}:
                return float(text)
        except Exception:
            return text
        return text

    # LocalizedText scalar
    if tag == "LocalizedText":
        text_el = first.find("uax:Text", NS)
        return text_el.text if text_el is not None else ""

    # Lists, e.g. ListOfLocalizedText
    if tag.startswith("ListOf"):
        vals = []
        for child in list(first):
            text_el = child.find("uax:Text", NS)
            vals.append(text_el.text if text_el is not None else (child.text or ""))
        return vals

    # EUInformation / ExtensionObject: keep compact JSON string for simulation.
    if tag == "ExtensionObject":
        compact = {}
        for el in first.iter():
            ln = local_name(el.tag)
            if ln in {"Identifier", "NamespaceUri", "UnitId", "Text"} and el.text:
                compact.setdefault(ln, []).append(el.text) if ln == "Text" else compact.update({ln: el.text})
        return json.dumps(compact, ensure_ascii=False)

    return ET.tostring(value_el, encoding="unicode")


def parse_nodeset(xml_path: Path) -> Dict[str, NodeDef]:
    root = ET.parse(xml_path).getroot()
    nodes: Dict[str, NodeDef] = {}

    for el in list(root):
        tag = local_name(el.tag)
        if tag not in {"UAObject", "UAVariable"}:
            continue

        node_id = el.attrib.get("NodeId")
        browse_name = el.attrib.get("BrowseName", "")
        if not node_id:
            continue

        display_el = el.find("ua:DisplayName", NS)
        desc_el = el.find("ua:Description", NS)
        refs_el = el.find("ua:References", NS)

        parent_id = el.attrib.get("ParentNodeId")
        parent_ref_type = "HasComponent"
        type_def = None
        refs: List[Dict[str, str]] = []

        if refs_el is not None:
            for ref in refs_el.findall("ua:Reference", NS):
                rtype = ref.attrib.get("ReferenceType", "")
                is_forward = ref.attrib.get("IsForward", "true")
                target = (ref.text or "").strip()
                refs.append({"ReferenceType": rtype, "IsForward": is_forward, "Target": target})
                if is_forward == "false" and not parent_id and rtype in {"HasComponent", "HasProperty", "HasAddIn", "Organizes"}:
                    parent_id = target
                    parent_ref_type = rtype
                elif is_forward == "false" and rtype in {"HasComponent", "HasProperty", "HasAddIn", "Organizes"}:
                    parent_ref_type = rtype
                if is_forward != "false" and rtype == "HasTypeDefinition":
                    type_def = target

        n = NodeDef(
            xml_tag=tag,
            node_id=node_id,
            browse_name=browse_name,
            browse_name_text=strip_browse_ns(browse_name),
            browse_ns=browse_ns_index(browse_name),
            parent_node_id=parent_id,
            parent_reference_type=parent_ref_type,
            data_type=el.attrib.get("DataType"),
            value_rank=el.attrib.get("ValueRank"),
            access_level=el.attrib.get("AccessLevel"),
            user_access_level=el.attrib.get("UserAccessLevel"),
            display_name=display_el.text if display_el is not None and display_el.text else strip_browse_ns(browse_name),
            description=desc_el.text if desc_el is not None and desc_el.text else "",
            value=extract_value(el.find("ua:Value", NS)),
            type_definition=type_def,
            references=refs,
        )
        nodes[node_id] = n

    for nid, n in nodes.items():
        if n.parent_node_id in nodes:
            nodes[n.parent_node_id].children.append(nid)
    return nodes


def select_device_set_subtree(nodes: Dict[str, NodeDef], root_contains: str = "Objects.DeviceSet") -> Dict[str, NodeDef]:
    selected = {}
    for nid, n in nodes.items():
        sid = nodeid_to_string_identifier(nid)
        if sid.startswith(root_contains):
            selected[nid] = n
    return selected


def default_value(data_type: Optional[str], xml_value: Any = None) -> Any:
    if xml_value is not None:
        return xml_value
    dt = data_type or "String"
    if dt == "Boolean":
        return False
    if dt in {"Byte", "SByte", "Int16", "UInt16", "Int32", "UInt32", "Int64", "UInt64", "UInteger"}:
        return 0
    if dt in {"Float", "Double", "Duration"}:
        return 0.0
    if dt in {"DateTime", "UtcTime"}:
        return "2026-01-01T00:00:00Z"
    if dt == "LocalizedText":
        return ""
    if dt == "EUInformation":
        return "{}"
    if dt == "EnumValueType":
        return "{}"
    return ""
