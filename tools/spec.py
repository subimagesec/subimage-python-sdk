"""Read Subimage's public OpenAPI specification for the code generator."""

from collections.abc import Iterator
from typing import Any

METHODS = ("get", "post", "put", "patch", "delete", "head", "options", "trace")

_REF = "#/components/schemas/"


def operations(spec: dict[str, Any]) -> Iterator[tuple[str, str, dict[str, Any]]]:
    for path, item in spec["paths"].items():
        for method in METHODS:
            if method in item:
                yield method.upper(), path, item[method]


def walk(node: Any) -> Iterator[dict[str, Any]]:
    """Yield every JSON object below a node, parents first."""
    if isinstance(node, dict):
        yield node
        for value in node.values():
            yield from walk(value)
    elif isinstance(node, list):
        for value in node:
            yield from walk(value)


def subschemas(schema: Any) -> Iterator[dict[str, Any]]:
    """Yield a schema and the schemas inside it, but not what a reference points to.

    Unlike walk(), this never takes a map of properties for a schema: a field can have
    the name of a keyword, such as `pattern` or `deprecated`.
    """
    if not isinstance(schema, dict):
        return
    yield schema
    yield from subschemas(schema.get("items"))
    yield from subschemas(schema.get("additionalProperties"))
    for keyword in ("anyOf", "oneOf", "allOf"):
        for branch in schema.get(keyword, []):
            yield from subschemas(branch)
    for declared in schema.get("properties", {}).values():
        yield from subschemas(declared)


def reachable(spec: dict[str, Any], *roots: Any) -> set[str]:
    """Return the names of the schemas that the given nodes use."""
    found: set[str] = set()
    pending = list(roots)
    while pending:
        for node in walk(pending.pop()):
            name = ref_name(node)
            if name and name not in found:
                found.add(name)
                pending.append(spec["components"]["schemas"][name])
    return found


def ref_name(node: dict[str, Any]) -> str | None:
    ref = node.get("$ref")
    return ref.removeprefix(_REF) if isinstance(ref, str) else None


def drop_deprecated(spec: dict[str, Any]) -> None:
    """Remove what the API will remove, so that new code can't start to use it."""
    for item in spec["paths"].values():
        for method in METHODS:
            operation = item.get(method)
            if operation is None:
                continue
            if operation.get("deprecated"):
                del item[method]
                continue
            operation["parameters"] = [
                parameter
                for parameter in operation.get("parameters", [])
                if not parameter.get("deprecated")
            ]
    spec["paths"] = {
        path: item
        for path, item in spec["paths"].items()
        if any(method in item for method in METHODS)
    }
    for root in spec["components"]["schemas"].values():
        for schema in subschemas(root):
            properties = schema.get("properties", {})
            gone = {name for name in properties if properties[name].get("deprecated")}
            for name in gone:
                del properties[name]
            if gone and "required" in schema:
                schema["required"] = [
                    name for name in schema["required"] if name not in gone
                ]


def request_schema(operation: dict[str, Any]) -> str | None:
    """Return the name of the schema that an operation takes, if it takes one."""
    body = operation.get("requestBody")
    if not body:
        return None
    name = ref_name(body["content"].get("application/json", {}).get("schema", {}))
    if not name or not body.get("required"):
        raise SystemExit(
            f"The body of {operation['operationId']} isn't a required schema."
        )
    return name


def success_schema(operation: dict[str, Any]) -> dict[str, Any]:
    schemas: list[dict[str, Any]] = [
        content["schema"]
        for status, response in operation["responses"].items()
        if status.startswith("2")
        for content in response.get("content", {}).values()
    ]
    if len(schemas) != 1:
        raise SystemExit(
            f"{operation['operationId']} doesn't have exactly one successful response "
            "with a body. Teach the generator what to do with it."
        )
    return schemas[0]
