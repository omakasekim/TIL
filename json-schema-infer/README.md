# json-schema-infer

Lattice-Based JSON Schema Draft-07 Synthesis and Numeric Bound Inference.

## Overview

Infers structural JSON Schema specifications from JSON instances using a formal type-lattice unification framework. It synthesizes structural typing, aggregates numeric interval bounds $[\min, \max]$, and infers semantic string formats (RFC 4122 UUID, RFC 3986 URI, RFC 5322 Email).

## Type Lattice

```
                    any (Top)
    /      /       |       |      \       \
 null  boolean  number  string  array  object
    \      \       |       |      /       /
     \      \   integer    |     /       /
                   never (Bottom)
```

`{}` in the output (the `items` of an empty array) means that no value was seen.

## Features

- Formal Lattice Join: Resolves numeric promotions (e.g., $\text{integer} \sqcup \text{number} = \text{number}$).
- Compact Schema Minimization: Joins union variants within `anyOf` arrays, so that each type appears once.
- Nested Arrays and Objects: Every element of an array takes part. A property is `required` only if all objects in the array have it.
- String Formats: A `format` is given only if every string in an array has it. URIs are recognised in the `scheme://` form.
- Zero External Dependencies: Pure standard library implementation.

## Installation

```bash
git clone https://gitlab.com/jk9576/json-schema-infer.git
cd json-schema-infer
pip install -e .
```

## CLI Usage

```bash
echo '[{"id": 1, "email": "a@example.com"}, {"id": 2.5}]' > users.json
json-schema-infer users.json
```

Output:

```json
{
  "$schema": "http://json-schema.org/draft-07/schema#",
  "type": "array",
  "items": {
    "type": "object",
    "properties": {
      "id": {
        "type": "number",
        "minimum": 1,
        "maximum": 2.5
      },
      "email": {
        "type": "string",
        "format": "email"
      }
    },
    "required": [
      "id"
    ]
  }
}
```

The bounds are those of the sample, so a schema made from little data is narrow; `--no-bounds` leaves them out. A missing file, invalid JSON, and `NaN` or `Infinity` (which JSON does not have) print `error: ...` and exit with status 2.

## Python API Usage

```python
from json_schema_infer.infer import infer_schema

print(infer_schema([1, 2.5, None], track_bounds=False))
# {'type': 'array', 'items': {'anyOf': [{'type': 'number'}, {'type': 'null'}]}}
```

## Running Tests

```bash
python -m unittest discover tests
```

## License

MIT License. See LICENSE for details.
