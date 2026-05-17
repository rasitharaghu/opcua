"""
Utilities for SiOME/OPC UA NodeSet2 XML handling.
Designed for template-assisted direct XML export: OPC UA runtime -> SiOME-style XML.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, Optional, Iterable, Any

try:
    from lxml import etree as ET
except Exception:  # pragma: no cover
    import xml.etree.ElementTree as ET  # type: ignore

UA_NS = "http://opcfoundation.org/UA/2011/03/UANodeSet.xsd"
UAX_NS = "http://opcfoundation.org/UA/2008/02/Types.xsd"
SI_NS = "http://www.siemens.com/OPCUA/2017/SimaticNodeSetExtensions"

NSMAP = {
    None: UA_NS,
    "uax": UAX_NS,
    "si": SI_NS,
    "xsi": "http://www.w3.org/2001/XMLSchema-instance",
    "xsd": "http://www.w3.org/2001/XMLSchema",
}

BASIC_ALIASES = {
    "Boolean": "i=1",
    "Byte": "i=3",
    "Int16": "i=4",
    "Int32": "i=6",
    "UInt32": "i=7",
    "Int64": "i=8",
    "UInt64": "i=9",
    "Float": "i=10",
    "Double": "i=11",
    "String": "i=12",
    "DateTime": "i=13",
    "LocalizedText": "i=21",
    "UInteger": "i=28",
    "Duration": "i=290",
    "UtcTime": "i=294",
    "EUInformation": "i=887",
    "EnumValueType": "i=7594",
    "HasProperty": "i=46",
    "HasComponent": "i=47",
    "HasTypeDefinition": "i=40",
    "HasAddIn": "i=17604",
    "HasInterface": "i=17603",
}


def qn(ns: str, name: str) -> str:
    return f"{{{ns}}}{name}"


def localname(tag: str) -> str:
    return tag.rsplit("}", 1)[-1]


def clean_browse_name(browse_name: str) -> str:
    """Remove namespace index prefix from BrowseName, e.g. '4:Parameters' -> 'Parameters'."""
    if browse_name is None:
        return ""
    return browse_name.split(":", 1)[1] if ":" in browse_name else browse_name


def nodeid_to_path(nodeid: str) -> Optional[str]:
    """Extract relative path from string NodeId like ns=6;s=Objects.DeviceSet.X.Y -> DeviceSet.X.Y."""
    if not nodeid:
        return None
    m = re.search(r"s=Objects\.(.+)$", nodeid)
    if not m:
        return None
    return m.group(1)


def path_parent(path: str) -> Optional[str]:
    if not path or "." not in path:
        return None
    return path.rsplit(".", 1)[0]


def path_leaf(path: str) -> str:
    return path.rsplit(".", 1)[-1]


def get_text_child(elem, child_name: str) -> Optional[str]:
    child = elem.find(qn(UA_NS, child_name))
    if child is not None and child.text is not None:
        return child.text
    return None


@dataclass
class TemplateIndex:
    by_path: Dict[str, Any]
    by_nodeid: Dict[str, Any]


def parse_template(template_path: str | Path):
    parser = None
    try:
        parser = ET.XMLParser(remove_blank_text=False)  # type: ignore[arg-type]
    except TypeError:
        parser = None
    if parser is not None:
        tree = ET.parse(str(template_path), parser)
    else:
        tree = ET.parse(str(template_path))
    return tree


def build_template_index(root) -> TemplateIndex:
    by_path: Dict[str, Any] = {}
    by_nodeid: Dict[str, Any] = {}
    for elem in root.iter():
        if localname(elem.tag) not in {"UAObject", "UAVariable"}:
            continue
        nodeid = elem.get("NodeId")
        if nodeid:
            by_nodeid[nodeid] = elem
            p = nodeid_to_path(nodeid)
            if p:
                by_path[p] = elem
    return TemplateIndex(by_path=by_path, by_nodeid=by_nodeid)


def ensure_child(parent, name: str):
    child = parent.find(qn(UA_NS, name))
    if child is None:
        child = ET.SubElement(parent, qn(UA_NS, name))
    return child


def set_text_child(parent, name: str, text: Optional[str]):
    if text is None:
        return
    child = ensure_child(parent, name)
    child.text = str(text)


def remove_child(parent, name: str):
    child = parent.find(qn(UA_NS, name))
    if child is not None:
        parent.remove(child)


def python_value_to_uax_tag(data_type: str, value: Any) -> tuple[str, str]:
    """Map OPC UA datatype name to UAX XML value tag and string text."""
    dt = str(data_type or "String")
    if value is None:
        return "String", ""
    # FreeOpcUa may return LocalizedText objects, datetime, or lists.
    if isinstance(value, (list, tuple)):
        return "String", ",".join(str(v) for v in value)
    if dt in {"Boolean"}:
        return "Boolean", "true" if bool(value) else "false"
    if dt in {"Byte", "SByte", "Int16", "UInt16", "Int32", "UInt32", "Int64", "UInt64", "Integer", "UInteger"}:
        try:
            return dt if dt in BASIC_ALIASES else "Int64", str(int(value))
        except Exception:
            return "String", str(value)
    if dt in {"Float", "Double", "Duration"}:
        try:
            return dt if dt in BASIC_ALIASES else "Double", str(float(value))
        except Exception:
            return "String", str(value)
    if dt in {"DateTime", "UtcTime"}:
        if hasattr(value, "isoformat"):
            return "DateTime", value.isoformat()
        return "DateTime", str(value)
    if dt == "LocalizedText":
        text = getattr(value, "Text", None) or getattr(value, "text", None) or str(value)
        return "LocalizedText", str(text)
    if dt == "String":
        return "String", str(value)
    # Complex types are kept as readable string unless template already has a complex Value.
    return "String", str(value)


def replace_value_element(var_elem, data_type: str, value: Any, preserve_complex_template: bool = True):
    """Replace/create <Value> for a UAVariable.

    For complex template values (ExtensionObject/ListOfLocalizedText), preserve template by default
    if runtime value cannot be serialized cleanly.
    """
    old_value = var_elem.find(qn(UA_NS, "Value"))
    if preserve_complex_template and old_value is not None and len(old_value):
        dt = str(data_type or var_elem.get("DataType") or "")
        if dt in {"EUInformation", "EnumValueType", "LocalizedText"} and value in (None, ""):
            return
    if old_value is not None:
        var_elem.remove(old_value)
    value_elem = ET.SubElement(var_elem, qn(UA_NS, "Value"))
    tag, text = python_value_to_uax_tag(data_type, value)
    if tag == "LocalizedText":
        lt = ET.SubElement(value_elem, qn(UAX_NS, "LocalizedText"))
        txt = ET.SubElement(lt, qn(UAX_NS, "Text"))
        txt.text = text
    else:
        child = ET.SubElement(value_elem, qn(UAX_NS, tag))
        child.text = text


def create_minimal_nodeset_root():
    return ET.Element(qn(UA_NS, "UANodeSet"), nsmap=NSMAP)  # type: ignore[call-arg]


def ensure_headers(root, namespace_uris: Iterable[str]):
    nsuris = root.find(qn(UA_NS, "NamespaceUris"))
    if nsuris is None:
        nsuris = ET.Element(qn(UA_NS, "NamespaceUris"))
        root.insert(0, nsuris)
    existing = {u.text for u in nsuris.findall(qn(UA_NS, "Uri"))}
    for uri in namespace_uris:
        if uri and uri not in existing:
            u = ET.SubElement(nsuris, qn(UA_NS, "Uri"))
            u.text = uri
            existing.add(uri)
    aliases = root.find(qn(UA_NS, "Aliases"))
    if aliases is None:
        aliases = ET.SubElement(root, qn(UA_NS, "Aliases"))
        for alias, nodeid in BASIC_ALIASES.items():
            a = ET.SubElement(aliases, qn(UA_NS, "Alias"))
            a.set("Alias", alias)
            a.text = nodeid


def write_xml(tree, output_path: str | Path):
    try:
        tree.write(str(output_path), encoding="utf-8", xml_declaration=True, pretty_print=True)  # type: ignore[call-arg]
    except TypeError:
        tree.write(str(output_path), encoding="utf-8", xml_declaration=True)
