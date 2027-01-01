import math
import re
from typing import Any, Dict, Iterable, List


class TypeLattice:
    """
    Implements a bounded semi-lattice for JSON data types:
    Top (any) -> {null, boolean, number -> integer, string, array, object} -> Bottom (never)
    """

    @classmethod
    def unify_types(cls, type_a: str, type_b: str) -> str:
        if type_a == type_b:
            return type_a
        # Integer is a subtype of number
        if {type_a, type_b} == {"integer", "number"}:
            return "number"
        return "anyOf"


UUID_REGEX = re.compile(r"[0-9a-f]{8}-(?:[0-9a-f]{4}-){3}[0-9a-f]{12}", re.IGNORECASE)
URI_REGEX = re.compile(
    r"[a-z][a-z0-9+.-]*://(?:[a-z0-9._~:/?#\[\]@!$&'()*+,;=-]|%[0-9a-f]{2})+", re.IGNORECASE)
EMAIL_REGEX = re.compile(
    r"[a-z0-9!#$%&'*+/=?^_`{|}~-]+(?:\.[a-z0-9!#$%&'*+/=?^_`{|}~-]+)*"
    r"@[a-z0-9](?:[a-z0-9-]*[a-z0-9])?(?:\.[a-z0-9](?:[a-z0-9-]*[a-z0-9])?)+", re.IGNORECASE)


def infer_format(text: str) -> str:
    """The JSON Schema format that text has, or '' if none is recognised."""
    if UUID_REGEX.fullmatch(text):
        return "uuid"
    if URI_REGEX.fullmatch(text):
        return "uri"
    if EMAIL_REGEX.fullmatch(text):
        return "email"
    return ""


def join_schemas(schemas: Iterable[Dict[str, Any]]) -> Dict[str, Any]:
    """
    The least schema made by infer_schema that accepts whatever any of the given
    ones accepts. {} stands for 'no value seen' (the items of an empty array)
    and is the neutral element. Each type appears at most once in an anyOf.
    """
    merged: Dict[str, Dict[str, Any]] = {}  # one variant for each type, in order of appearance
    for schema in schemas:
        for variant in schema.get("anyOf", [schema] if schema else []):
            kind = variant["type"]
            for known in merged:
                if TypeLattice.unify_types(known, kind) != "anyOf":
                    merged[known] = _join_same_type(merged[known], variant)
                    break
            else:
                merged[kind] = variant
    variants = list(merged.values())
    if not variants:
        return {}
    return variants[0] if len(variants) == 1 else {"anyOf": variants}


def _join_same_type(a: Dict[str, Any], b: Dict[str, Any]) -> Dict[str, Any]:
    kind = TypeLattice.unify_types(a["type"], b["type"])
    out: Dict[str, Any] = {"type": kind}
    if kind in ("integer", "number"):
        if "minimum" in a and "minimum" in b:
            out["minimum"] = min(a["minimum"], b["minimum"])
            out["maximum"] = max(a["maximum"], b["maximum"])
    elif kind == "string":
        # A format holds only if every string has it.
        if "format" in a and a["format"] == b.get("format"):
            out["format"] = a["format"]
    elif kind == "array":
        out["items"] = join_schemas([a["items"], b["items"]])
    elif kind == "object":
        properties = dict(a["properties"])
        for name, schema in b["properties"].items():
            properties[name] = join_schemas([properties[name], schema]) if name in properties else schema
        out["properties"] = properties
        out["required"] = sorted(set(a["required"]) & set(b["required"]))
    return out


def infer_schema(data: Any, track_bounds: bool = True) -> Dict[str, Any]:
    """
    Infers a draft-07 schema that accepts data. The elements of an array are
    joined into one 'items' schema: bounds cover all numbers, and an object
    property is required only if every object in the array has it.
    Raises TypeError for a value that JSON cannot hold.
    """
    if data is None:
        return {"type": "null"}
    elif isinstance(data, bool):
        return {"type": "boolean"}
    elif isinstance(data, (int, float)):
        schema: Dict[str, Any] = {"type": "integer" if isinstance(data, int) else "number"}
        if schema["type"] == "number" and not math.isfinite(data):
            raise ValueError(f"JSON has no number for {data}")
        if track_bounds:
            schema["minimum"] = data
            schema["maximum"] = data
        return schema
    elif isinstance(data, str):
        schema = {"type": "string"}
        fmt = infer_format(data)
        if fmt:
            schema["format"] = fmt
        return schema
    elif isinstance(data, (list, tuple)):
        items: List[Dict[str, Any]] = [infer_schema(x, track_bounds=track_bounds) for x in data]
        return {"type": "array", "items": join_schemas(items)}
    elif isinstance(data, dict):
        return {
            "type": "object",
            "properties": {k: infer_schema(v, track_bounds=track_bounds) for k, v in data.items()},
            "required": sorted(data),
        }
    raise TypeError(f"not a JSON value: {type(data).__name__}")
