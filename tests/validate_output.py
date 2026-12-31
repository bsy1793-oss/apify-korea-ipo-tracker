"""Validate dataset items against .actor/dataset_schema.json `fields` (JSON Schema subset).

Usage:
    python3 tests/validate_output.py sample_output.json samples/*.json
    python3 tests/validate_output.py --check-schemas

Exit code 0 when every item is valid. Only a small JSON-Schema subset is implemented:
type (incl. union with null), enum, required, properties, items — which is everything the
dataset schema uses.
"""

from __future__ import annotations

import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCHEMA_PATH = os.path.join(ROOT, ".actor", "dataset_schema.json")
# Apify compiles `fields` with AJV's draft-07 meta-schema only; any other $schema
# (e.g. 2020-12) makes the build fail with "Dataset schema compilation failed".
DRAFT07_URI = "http://json-schema.org/draft-07/schema#"

_TYPE_MAP = {
    "string": str,
    "integer": int,
    "number": (int, float),
    "boolean": bool,
    "array": list,
    "object": dict,
    "null": type(None),
}


def _type_ok(value, type_spec) -> bool:
    types = type_spec if isinstance(type_spec, list) else [type_spec]
    for t in types:
        py = _TYPE_MAP.get(t)
        if py is None:
            continue
        if t == "integer" and isinstance(value, bool):
            continue
        if t == "number" and isinstance(value, bool):
            continue
        if isinstance(value, py):
            return True
    return False


def validate_item(item, schema, path="$") -> list[str]:
    errors: list[str] = []
    if not isinstance(item, dict):
        return [f"{path}: item is not an object"]
    for key in schema.get("required", []):
        if key not in item:
            errors.append(f"{path}: missing required field '{key}'")
    props = schema.get("properties", {})
    for key, value in item.items():
        if key not in props:
            errors.append(f"{path}: unexpected field '{key}'")
            continue
        errors += _validate_value(value, props[key], f"{path}.{key}")
    return errors


def _validate_value(value, spec: dict, path: str) -> list[str]:
    errors: list[str] = []
    t = spec.get("type")
    if t is not None and not _type_ok(value, t):
        errors.append(f"{path}: expected {t}, got {type(value).__name__} ({value!r})")
        return errors
    if value is None:
        return errors
    if "enum" in spec and value not in spec["enum"]:
        errors.append(f"{path}: {value!r} not in enum {spec['enum']}")
    if isinstance(value, dict) and "properties" in spec:
        for k, v in value.items():
            if k not in spec["properties"]:
                errors.append(f"{path}: unexpected nested field '{k}'")
            else:
                errors += _validate_value(v, spec["properties"][k], f"{path}.{k}")
    if isinstance(value, list) and "items" in spec:
        for i, v in enumerate(value):
            errors += _validate_value(v, spec["items"], f"{path}[{i}]")
    return errors


def check_actor_schemas() -> list[str]:
    errors: list[str] = []
    for name in ("actor.json", "input_schema.json", "dataset_schema.json", "output_schema.json"):
        p = os.path.join(ROOT, ".actor", name)
        try:
            with open(p, "r", encoding="utf-8") as fh:
                json.load(fh)
        except Exception as exc:  # noqa: BLE001
            errors.append(f"{name}: invalid JSON: {exc}")
    with open(os.path.join(ROOT, ".actor", "actor.json"), encoding="utf-8") as fh:
        actor = json.load(fh)
    for key in ("actorSpecification", "name", "version"):
        if key not in actor:
            errors.append(f"actor.json: missing '{key}'")
    if actor.get("actorSpecification") != 1:
        errors.append("actor.json: actorSpecification must be 1")
    with open(os.path.join(ROOT, ".actor", "input_schema.json"), encoding="utf-8") as fh:
        inp = json.load(fh)
    if inp.get("schemaVersion") != 1:
        errors.append("input_schema.json: schemaVersion must be 1")
    with open(os.path.join(ROOT, ".actor", "dataset_schema.json"), encoding="utf-8") as fh:
        ds = json.load(fh)
    for key in ("actorSpecification", "fields", "views"):
        if key not in ds:
            errors.append(f"dataset_schema.json: missing '{key}'")
    fields = ds.get("fields") if isinstance(ds.get("fields"), dict) else {}
    if fields.get("$schema") not in (None, DRAFT07_URI):
        errors.append(
            f"dataset_schema.json: fields.$schema must be '{DRAFT07_URI}' or omitted "
            f"(got {fields.get('$schema')!r})"
        )
    with open(os.path.join(ROOT, ".actor", "output_schema.json"), encoding="utf-8") as fh:
        out = json.load(fh)
    if out.get("actorOutputSchemaVersion") != 1:
        errors.append("output_schema.json: actorOutputSchemaVersion must be 1")
    return errors


def validate_file(path: str, schema: dict) -> tuple[int, list[str]]:
    with open(path, "r", encoding="utf-8") as fh:
        items = json.load(fh)
    if not isinstance(items, list):
        return 0, [f"{path}: top-level JSON is not a list"]
    errors: list[str] = []
    for i, item in enumerate(items):
        errors += validate_item(item, schema, f"{os.path.basename(path)}[{i}]")
    return len(items), errors


def main(argv: list[str]) -> int:
    schema_errors = check_actor_schemas()
    if schema_errors:
        print("SCHEMA FILE ERRORS:")
        for e in schema_errors:
            print("  -", e)
        return 1
    if argv and argv[0] == "--check-schemas":
        print("schema files OK (actor.json, input_schema.json, dataset_schema.json, output_schema.json)")
        return 0
    if not argv:
        print(__doc__)
        return 2
    with open(SCHEMA_PATH, encoding="utf-8") as fh:
        schema = json.load(fh)["fields"]
    total, failed = 0, False
    for path in argv:
        n, errors = validate_file(path, schema)
        total += n
        status = "OK" if not errors else f"{len(errors)} error(s)"
        print(f"{path}: {n} items -> {status}")
        for e in errors[:20]:
            print("   ", e)
        failed = failed or bool(errors)
    print(f"TOTAL {total} items validated, {'FAILED' if failed else 'all valid'}")
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
