from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Tuple
import copy
import re
import xml.etree.ElementTree as ET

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

NS = {"ua": UA_NS, "uax": UAX_NS, "si": SI_NS}

NODE_TAGS = {f"{{{UA_NS}}}UAObject", f"{{{UA_NS}}}UAVariable"}


def qn(ns: str, tag: str) -> str:
    return f"{{{ns}}}{tag}"


def strip_ns(tag: str) -> str:
    return tag.split("}", 1)[-1] if "}" in tag else tag


def local_browse_name(browse_name: Optional[str]) -> str:
    if not browse_name:
        return ""
    return browse_name.split(":", 1)[-1]


def nodeid_to_path(nodeid: str) -> str:
    """Extract Objects.* path from a string NodeId if possible."""
    if not nodeid:
        return ""
    if ";s=" in nodeid:
        s = nodeid.split(";s=", 1)[1]
    else:
        s = nodeid
    idx = s.find("Objects.")
    return s[idx:] if idx >= 0 else s


def normalized_path_from_nodeid(nodeid: str) -> str:
    path = nodeid_to_path(nodeid)
    # Normalize namespace metadata path separately and runtime Objects path normally.
    return path.strip("/")


def indent(elem: ET.Element, level: int = 0) -> None:
    i = "\n" + level * "    "
    if len(elem):
        if not elem.text or not elem.text.strip():
            elem.text = i + "    "
        for child in elem:
            indent(child, level + 1)
        if not child.tail or not child.tail.strip():
            child.tail = i
    if level and (not elem.tail or not elem.tail.strip()):
        elem.tail = i


def read_template(path: str | Path) -> Tuple[ET.ElementTree, ET.Element]:
    tree = ET.parse(str(path))
    return tree, tree.getroot()


def find_nodes(root: ET.Element) -> List[ET.Element]:
    return [el for el in root.iter() if el.tag in NODE_TAGS]


def index_template_nodes(root: ET.Element) -> Dict[str, ET.Element]:
    out: Dict[str, ET.Element] = {}
    for el in find_nodes(root):
        nodeid = el.attrib.get("NodeId", "")
        path = normalized_path_from_nodeid(nodeid)
        if path:
            out[path] = el
    return out


def get_child_text(el: ET.Element, child_name: str) -> Optional[str]:
    c = el.find(f"ua:{child_name}", NS)
    if c is None:
        return None
    return c.text


def set_or_create_text(el: ET.Element, child_name: str, text: str) -> None:
    c = el.find(f"ua:{child_name}", NS)
    if c is None:
        refs = el.find("ua:References", NS)
        insert_idx = list(el).index(refs) if refs is not None else 0
        c = ET.Element(qn(UA_NS, child_name))
        el.insert(insert_idx, c)
    c.text = text


def remove_child(el: ET.Element, child_name: str) -> None:
    c = el.find(f"ua:{child_name}", NS)
    if c is not None:
        el.remove(c)


def clear_value(el: ET.Element) -> None:
    v = el.find("ua:Value", NS)
    if v is not None:
        el.remove(v)


def simple_value_element(data_type: str, value: Any) -> ET.Element:
    val_el = ET.Element(qn(UA_NS, "Value"))
    dt = (data_type or "String").split(":")[-1]
    dt = dt if not dt.startswith("i=") else "String"
    if dt in {"Double", "Float"}:
        child = ET.SubElement(val_el, qn(UAX_NS, "Double" if dt == "Double" else "Float"))
        child.text = str(float(value)) if value not in (None, "") else "0"
    elif dt in {"Int16", "Int32", "Int64", "UInt16", "UInt32", "UInt64", "Byte", "SByte", "UInteger"}:
        tag = "UInt32" if dt == "UInteger" else dt
        child = ET.SubElement(val_el, qn(UAX_NS, tag))
        child.text = str(int(value)) if value not in (None, "") else "0"
    elif dt == "Boolean":
        child = ET.SubElement(val_el, qn(UAX_NS, "Boolean"))
        child.text = "true" if bool(value) else "false"
    elif dt in {"DateTime", "UtcTime"}:
        child = ET.SubElement(val_el, qn(UAX_NS, "DateTime"))
        child.text = str(value) if value not in (None, "") else "1970-01-01T00:00:00Z"
    elif dt == "LocalizedText":
        child = ET.SubElement(val_el, qn(UAX_NS, "LocalizedText"))
        text = ET.SubElement(child, qn(UAX_NS, "Text"))
        text.text = str(value) if value is not None else ""
    else:
        child = ET.SubElement(val_el, qn(UAX_NS, "String"))
        child.text = str(value) if value is not None else ""
    return val_el


def replace_value(el: ET.Element, data_type: str, value: Any, keep_existing_complex: bool = True) -> None:
    """Replace simple values. For complex ExtensionObject/List values, preserve template value unless value is available."""
    existing = el.find("ua:Value", NS)
    if keep_existing_complex and existing is not None:
        # Preserve ExtensionObject/ListOf* structures from template; these are often SiOME/companion spec data.
        if len(existing) and strip_ns(existing[0].tag).startswith(("ExtensionObject", "ListOf")):
            return
    clear_value(el)
    if value is None:
        return
    el.append(simple_value_element(data_type, value))


def clone_node_for_new_runtime(runtime_node: Dict[str, Any]) -> ET.Element:
    tag = qn(UA_NS, "UAVariable" if runtime_node.get("node_class") == "Variable" else "UAObject")
    el = ET.Element(tag)
    nodeid = runtime_node.get("nodeid", "")
    browse = runtime_node.get("browse_name", runtime_node.get("display_name", ""))
    parent = runtime_node.get("parent_nodeid")
    el.attrib["NodeId"] = nodeid
    el.attrib["BrowseName"] = browse
    if parent:
        el.attrib["ParentNodeId"] = parent
    if tag.endswith("UAVariable"):
        el.attrib["DataType"] = runtime_node.get("data_type") or "String"
    set_or_create_text(el, "DisplayName", runtime_node.get("display_name") or local_browse_name(browse))
    desc = runtime_node.get("description")
    if desc:
        set_or_create_text(el, "Description", desc)
    refs = ET.SubElement(el, qn(UA_NS, "References"))
    if parent:
        r = ET.SubElement(refs, qn(UA_NS, "Reference"), {"ReferenceType": runtime_node.get("parent_ref_type") or "HasComponent", "IsForward": "false"})
        r.text = parent
    td = runtime_node.get("type_definition")
    if td:
        r = ET.SubElement(refs, qn(UA_NS, "Reference"), {"ReferenceType": "HasTypeDefinition"})
        r.text = td
    if tag.endswith("UAVariable"):
        replace_value(el, runtime_node.get("data_type") or "String", runtime_node.get("value"), keep_existing_complex=False)
    return el


def append_node_near_parent(root: ET.Element, new_el: ET.Element, parent_nodeid: Optional[str]) -> None:
    nodes = find_nodes(root)
    if not parent_nodeid:
        root.append(new_el)
        return
    parent_idx = None
    for i, el in enumerate(list(root)):
        if el.attrib.get("NodeId") == parent_nodeid:
            parent_idx = i
    if parent_idx is None:
        root.append(new_el)
    else:
        root.insert(parent_idx + 1, new_el)
