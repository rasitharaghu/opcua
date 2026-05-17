"""
Utility functions to parse a SiOME / OPC UA NodeSet2 XML file.

Tested with: AtlasCopco-Tools.Nodeset2_ToBeWantedSample.xml
"""
from __future__ import annotations

from dataclasses import dataclass, asdict
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional
import json
import random
import xml.etree.ElementTree as ET

UA_NS = "{http://opcfoundation.org/UA/2011/03/UANodeSet.xsd}"
UAX_NS = "{http://opcfoundation.org/UA/2008/02/Types.xsd}"

@dataclass
class SiomeNode:
    node_class: str              # UAObject / UAVariable
    node_id: str
    browse_name: str
    display_name: str
    parent_node_id: Optional[str]
    data_type: Optional[str] = None
    value_rank: Optional[str] = None
    description: Optional[str] = None
    value: Optional[Any] = None
    access_level: Optional[str] = None
    user_access_level: Optional[str] = None
    path: Optional[str] = None


def _text(el: Optional[ET.Element]) -> Optional[str]:
    if el is None or el.text is None:
        return None
    return el.text.strip()


def _strip_browse_namespace(browse_name: str) -> str:
    # Examples: "4:Assets" -> "Assets", "EnumStrings" -> "EnumStrings"
    return browse_name.split(":", 1)[1] if ":" in browse_name else browse_name


def _extract_value(value_el: Optional[ET.Element]) -> Optional[Any]:
    """Extract simple values from NodeSet <Value>. ExtensionObject is flattened."""
    if value_el is None:
        return None

    # Simple uax values such as <uax:String>, <uax:Double>, <uax:Byte>
    for child in list(value_el):
        tag = child.tag.split("}")[-1]
        if tag.startswith("ListOf"):
            vals = []
            for item in child.iter():
                if item.tag.endswith("Text") and item.text:
                    vals.append(item.text.strip())
            return vals or None
        if tag == "ExtensionObject":
            # Return a readable dict with any useful EUInformation fields.
            out: Dict[str, Any] = {}
            for sub in child.iter():
                name = sub.tag.split("}")[-1]
                if name in {"NamespaceUri", "UnitId", "Text", "Identifier"} and sub.text:
                    # Preserve duplicate Text fields as list.
                    if name in out:
                        if not isinstance(out[name], list):
                            out[name] = [out[name]]
                        out[name].append(sub.text.strip())
                    else:
                        out[name] = sub.text.strip()
            return out or None
        if child.text and child.text.strip():
            txt = child.text.strip()
            if tag in {"Double", "Float"}:
                try: return float(txt)
                except ValueError: return txt
            if tag in {"Byte", "Int16", "Int32", "Int64", "UInt16", "UInt32", "UInt64", "UInteger"}:
                try: return int(txt)
                except ValueError: return txt
            if tag == "Boolean":
                return txt.lower() in {"true", "1"}
            return txt
    return None


def parse_siome_nodeset(xml_path: str | Path) -> List[SiomeNode]:
    """Parse UAObject and UAVariable nodes from a SiOME/NodeSet2 XML file."""
    xml_path = Path(xml_path)
    tree = ET.parse(xml_path)
    root = tree.getroot()
    nodes: List[SiomeNode] = []

    for el in root:
        tag = el.tag.split("}")[-1]
        if tag not in {"UAObject", "UAVariable"}:
            continue
        browse = el.attrib.get("BrowseName", "")
        display = _text(el.find(f"{UA_NS}DisplayName")) or _strip_browse_namespace(browse)
        desc = _text(el.find(f"{UA_NS}Description"))
        value = _extract_value(el.find(f"{UA_NS}Value"))
        nodes.append(SiomeNode(
            node_class=tag,
            node_id=el.attrib.get("NodeId", ""),
            browse_name=browse,
            display_name=display,
            parent_node_id=el.attrib.get("ParentNodeId"),
            data_type=el.attrib.get("DataType"),
            value_rank=el.attrib.get("ValueRank"),
            description=desc,
            value=value,
            access_level=el.attrib.get("AccessLevel"),
            user_access_level=el.attrib.get("UserAccessLevel"),
        ))

    return _attach_paths(nodes)


def _attach_paths(nodes: List[SiomeNode]) -> List[SiomeNode]:
    by_id = {n.node_id: n for n in nodes if n.node_id}
    memo: Dict[str, str] = {}

    def path_for(n: SiomeNode) -> str:
        if n.node_id in memo:
            return memo[n.node_id]
        name = _strip_browse_namespace(n.browse_name) or n.display_name
        parent = by_id.get(n.parent_node_id or "")
        if parent is None:
            path = name
        else:
            path = f"{path_for(parent)}/{name}"
        memo[n.node_id] = path
        return path

    for n in nodes:
        n.path = path_for(n)
    return nodes


def relevant_variables(nodes: Iterable[SiomeNode]) -> List[SiomeNode]:
    """
    Relevant fields = non-metadata UAVariables from DeviceSet / machine model.
    Namespace metadata under Objects.Server.Namespaces is skipped.
    """
    out = []
    for n in nodes:
        if n.node_class != "UAVariable":
            continue
        if n.path and n.path.startswith("http://airbus.com/IJT/AFastening"):
            continue
        if "Objects.Server.Namespaces" in n.node_id:
            continue
        out.append(n)
    return out


def default_value(data_type: Optional[str], existing: Any = None) -> Any:
    if existing is not None:
        return existing
    dt = data_type or "String"
    if dt in {"Double", "Float", "Duration"}:
        return round(random.uniform(0.0, 100.0), 3)
    if dt in {"Byte", "Int16", "Int32", "Int64", "UInt16", "UInt32", "UInt64", "UInteger"}:
        return random.randint(0, 100)
    if dt == "Boolean":
        return False
    if dt in {"DateTime", "UtcTime"}:
        return "2026-01-01T00:00:00Z"
    if dt == "LocalizedText":
        return ""
    if dt == "EnumValueType":
        return "{Value: 0, DisplayName: '', Description: ''}"
    if dt == "EUInformation":
        return json.dumps(existing or {})
    return ""


def to_dicts(nodes: Iterable[SiomeNode]) -> List[Dict[str, Any]]:
    return [asdict(n) for n in nodes]
