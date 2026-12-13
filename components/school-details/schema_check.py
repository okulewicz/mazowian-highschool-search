"""Minimal JSON Schema checker for the school-data-format schemas (no third-party packages).

Supports the keywords those schemas use: ``$ref`` to ``#/$defs/...``, ``type`` (single or
list), ``enum``, ``const``, ``required``, ``properties``, ``items``, ``pattern``,
``minLength``, ``maxItems``, ``minimum`` and ``maximum``. Unknown keywords are ignored
and unknown properties are allowed, like in the schemas. It is a producer-side guard
for CI and the local publisher, not a general validator.
"""
import json
import os
import re

SCHEMA_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "school-data-format", "schemas")
TYPES = {
    "object": lambda v: isinstance(v, dict),
    "array": lambda v: isinstance(v, list),
    "string": lambda v: isinstance(v, str),
    "number": lambda v: isinstance(v, (int, float)) and not isinstance(v, bool),
    "integer": lambda v: isinstance(v, int) and not isinstance(v, bool),
    "boolean": lambda v: isinstance(v, bool),
    "null": lambda v: v is None,
}


def load_schema(name, schema_dir=SCHEMA_DIR):
    with open(os.path.join(schema_dir, name + ".schema.json"), encoding="utf-8") as f:
        return json.load(f)


def validate(instance, schema, root=None, path="$"):
    """Return a list of ``path: message`` errors (empty when valid)."""
    root = root or schema
    if "$ref" in schema:
        target = root
        for part in schema["$ref"].lstrip("#/").split("/"):
            target = target[part]
        return validate(instance, target, root, path)
    errors = []
    if "type" in schema:
        wanted = schema["type"] if isinstance(schema["type"], list) else [schema["type"]]
        if not any(TYPES[t](instance) for t in wanted):
            return ["%s: expected %s" % (path, "/".join(wanted))]
    if "const" in schema and (instance != schema["const"] or isinstance(instance, bool)):
        errors.append("%s: expected %r" % (path, schema["const"]))
    if "enum" in schema and instance not in schema["enum"]:
        errors.append("%s: %r not in enum" % (path, instance))
    if isinstance(instance, str):
        if len(instance) < schema.get("minLength", 0):
            errors.append("%s: too short" % path)
        if "pattern" in schema and not re.search(schema["pattern"], instance):
            errors.append("%s: does not match %s" % (path, schema["pattern"]))
    if TYPES["number"](instance):
        if "minimum" in schema and instance < schema["minimum"]:
            errors.append("%s: below minimum" % path)
        if "maximum" in schema and instance > schema["maximum"]:
            errors.append("%s: above maximum" % path)
    if isinstance(instance, dict):
        for name in schema.get("required", []):
            if name not in instance:
                errors.append("%s: missing %s" % (path, name))
        for name, sub in schema.get("properties", {}).items():
            if name in instance:
                errors += validate(instance[name], sub, root, "%s.%s" % (path, name))
    if isinstance(instance, list):
        if "maxItems" in schema and len(instance) > schema["maxItems"]:
            errors.append("%s: too many items" % path)
        if "items" in schema:
            for index, item in enumerate(instance):
                errors += validate(item, schema["items"], root, "%s[%d]" % (path, index))
    return errors
