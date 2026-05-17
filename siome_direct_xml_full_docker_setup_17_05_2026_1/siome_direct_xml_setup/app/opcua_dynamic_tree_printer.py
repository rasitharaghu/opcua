#!/usr/bin/env python3
"""Small diagnostic tool to print the OPC UA runtime tree. No JSON output."""
from __future__ import annotations
import argparse
from opcua import Client


def clean(name: str) -> str:
    return name.split(":", 1)[1] if ":" in name else name


def walk(node, depth=0, max_depth=5):
    if depth > max_depth:
        return
    try:
        bn = node.get_browse_name()
        val = ""
        try:
            if node.get_node_class().name == "Variable":
                val = f" = {node.get_value()}"
        except Exception:
            pass
        print("  " * depth + f"- {clean(bn.Name)} [{node.nodeid.to_string()}]{val}")
        for c in node.get_children():
            walk(c, depth + 1, max_depth)
    except Exception as exc:
        print("  " * depth + f"[WARN] {exc}")


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--endpoint", required=True)
    p.add_argument("--max-depth", type=int, default=6)
    args = p.parse_args()
    client = Client(args.endpoint)
    client.connect()
    try:
        walk(client.get_objects_node(), 0, args.max_depth)
    finally:
        client.disconnect()


if __name__ == "__main__":
    main()
