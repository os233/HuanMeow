"""Check the PI V2 JSON and node references used by HuanMeow's offline probes."""

import argparse
import json
import sys
from pathlib import Path


def read_object(path):
    def unique_keys(pairs):
        result = {}
        for key, value in pairs:
            if key in result:
                raise ValueError(f"duplicate JSON key {key!r}")
            result[key] = value
        return result

    try:
        data = json.loads(path.read_text(encoding="utf-8"), object_pairs_hook=unique_keys)
    except ValueError as error:
        raise ValueError(f"{path}: {error}") from error
    if not isinstance(data, dict):
        raise ValueError(f"{path}: expected a JSON object")
    return data


def required_list(obj, field, where):
    if not isinstance(obj, dict) or not isinstance(obj.get(field), list) or not obj[field]:
        raise ValueError(f"{where}.{field}: expected a non-empty array")
    return obj[field]


def check_recognition(rule, where, nodes):
    if isinstance(rule, str):
        check_target(rule, where, nodes)
        return
    if not isinstance(rule, dict) or not rule.get("type"):
        raise ValueError(f"{where}: expected a node name or inline recognition")
    if rule["type"] == "And":
        params = required_list(rule.get("param"), "all_of", f"{where}.param")
        for index, child in enumerate(params):
            location = f"{where}.param.all_of[{index}]"
            # MaaFramework 6.0.0 treated bare type/param children as DirectHit.
            if not isinstance(child, str):
                raise ValueError(f"{location}: expected a named recognition node")
            check_target(child, location, nodes)
            target = nodes[child][1].get("recognition")
            if not isinstance(target, dict) or not target.get("type"):
                raise ValueError(f"{location}: {child!r} needs an explicit recognition type")
            if target["type"] == "DirectHit":
                raise ValueError(f"{location}: {child!r} uses unconditional DirectHit")


def check_target(target, where, nodes):
    if not isinstance(target, str) or target not in nodes:
        raise ValueError(f"{where}: unknown node {target!r}")


def check_probe(root):
    interface = root / "interface.json"
    pi = read_object(interface)
    if pi.get("interface_version") != 2:
        raise ValueError(f"{interface}: expected interface_version 2")
    tasks = required_list(pi, "task", interface)
    nodes = {}
    for index, resource in enumerate(required_list(pi, "resource", interface)):
        where = f"{interface}.resource[{index}]"
        for path in required_list(resource, "path", where):
            if not isinstance(path, str) or not path:
                raise ValueError(f"{where}.path: invalid resource path {path!r}")
            pipeline = root / path / "pipeline"
            files = sorted(pipeline.rglob("*.json"))
            if not files:
                raise ValueError(f"{pipeline}: no pipeline JSON files found")
            for file in files:
                for name, node in read_object(file).items():
                    if name in nodes:
                        raise ValueError(f"{file}: duplicate node {name!r}, first in {nodes[name][0]}")
                    if not name or not isinstance(node, dict):
                        raise ValueError(f"{file}: invalid node {name!r}")
                    nodes[name] = (file, node)

    for index, task in enumerate(tasks):
        if not isinstance(task, dict):
            raise ValueError(f"{interface}.task[{index}]: expected an object")
        check_target(task.get("entry"), f"{interface}.task[{index}].entry", nodes)
    for name, (file, node) in nodes.items():
        where = f"{file}.{name}"
        targets = node.get("next", [])
        if not isinstance(targets, list):
            raise ValueError(f"{where}.next: expected an array")
        for index, target in enumerate(targets):
            check_target(target, f"{where}.next[{index}]", nodes)
        if "recognition" in node:
            check_recognition(node["recognition"], f"{where}.recognition", nodes)
    print(f"{root}: {len(tasks)} tasks, {len(nodes)} nodes")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("roots", nargs="*", type=Path, default=[Path("."), Path("probes/clients")],
                        help="probe directories containing interface.json (default: . and probes/clients)")
    try:
        for root in parser.parse_args().roots:
            check_probe(root)
    except (OSError, ValueError) as error:
        print(f"ERROR: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
