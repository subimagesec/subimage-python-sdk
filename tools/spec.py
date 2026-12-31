"""Prepare Subimage's public OpenAPI specification for the code generators.

The specification says what the API accepts and returns today. The SDK also has to read
what the API returns later, so this module loosens the schemas that a response can reach:
the API can add a field, an enum value, or a variant of a union at any time.
"""

import copy
from collections.abc import Iterator
from typing import Any

METHODS = ("get", "post", "put", "patch", "delete")

_REF = "#/components/schemas/"

# The API checks these, and its error names the field. A copy in the SDK would keep
# refusing a value after the API starts to allow it.
_CONSTRAINTS = (
    "minimum",
    "maximum",
    "exclusiveMinimum",
    "exclusiveMaximum",
    "minLength",
    "maxLength",
    "minItems",
    "maxItems",
    "minProperties",
    "maxProperties",
    "uniqueItems",
    "pattern",
)
_FORMATS = ("date", "date-time")

# A response field with one of these names prints as asterisks.
SECRETS = ("client_secret", "oauth_key", "password")

# The API answers every inventory operation with one union, whose variants have nothing
# that tells them apart. The path does.
_INVENTORY = {
    "apikeys": "APIKeyResult",
    "certificates": "CertificateResult",
    "coderepositories": "CodeRepositoryResult",
    "computeclusters": "ComputeClusterResult",
    "computeinstances": "ComputeInstanceResult",
    "containerregistries": "ContainerRegistryResult",
    "containers": "ContainerResult",
    "databases": "DatabaseResult",
    "devices": "DeviceResult",
    "dnszones": "DNSZoneResult",
    "functions": "FunctionResult",
    "groups": "GroupResult",
    "loadbalancers": "LoadBalancerResult",
    "networkaccesscontrols": "NetworkAccessControlResult",
    "objectstorage": "ObjectStorageResult",
    "permissionroles": "PermissionRoleResult",
    "publicips": "PublicIPResult",
    "secrets": "SecretResult",
    "serviceaccounts": "ServiceAccountResult",
    "tenants": "TenantResult",
    "thirdpartyapps": "ThirdPartyAppResult",
    "useraccounts": "AccountResult",
    "users": "UserResult",
}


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


def simplify(schema: dict[str, Any]) -> None:
    """Drop what the SDK doesn't use, and write one list of values as one enum."""
    for node in subschemas(schema):
        for keyword in _CONSTRAINTS:
            node.pop(keyword, None)
        if node.get("format") not in _FORMATS:
            node.pop("format", None)
        # A generated title only repeats the name of the field.
        for declared in node.get("properties", {}).values():
            declared.pop("title", None)

        branches = node.get("anyOf", [])
        literals = [branch for branch in branches if _values(branch)]
        if len(literals) > 1:
            values = [value for branch in literals for value in _values(branch)]
            others = [branch for branch in branches if not _values(branch)]
            merged = {"type": "string", "enum": list(dict.fromkeys(values))}
            node["anyOf"] = [merged, *others]


def _values(schema: dict[str, Any]) -> list[str]:
    if schema.get("type") != "string":
        return []
    return schema.get("enum") or ([schema["const"]] if "const" in schema else [])


def split_inventory(spec: dict[str, Any]) -> None:
    """Give each inventory operation a page of its own kind of item."""
    schemas = spec["components"]["schemas"]
    for _, path, operation in operations(spec):
        schema = success_schema(operation)
        if ref_name(schema) != "InventoryPage":
            continue
        kind = path.removeprefix("/api/inventory/")
        if kind not in _INVENTORY:
            raise SystemExit(f"Add the kind of item that {path} lists to _INVENTORY.")
        item = _INVENTORY[kind]
        name = item.removesuffix("Result") + "Page"
        if name in schemas:
            raise SystemExit(f"The specification has a schema {name} of its own.")
        page = copy.deepcopy(schemas["InventoryPage"])
        page["properties"]["items"]["items"] = {"$ref": _REF + item}
        schemas[name] = page
        schema["$ref"] = _REF + name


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


def tag_unions(spec: dict[str, Any]) -> set[tuple[str, str]]:
    """Name the property that tells the variants of a union apart, where one does.

    Return the (schema, property) pairs that hold such a tag.
    """
    schemas = spec["components"]["schemas"]
    pairs = set()
    for root in schemas.values():
        for node in subschemas(root):
            branches = node.get("oneOf") or node.get("anyOf") or []
            names = [name for name in map(ref_name, branches) if name]
            if len(names) < 2:
                continue
            constants = [_constants(schemas[name]) for name in names]
            shared = set.intersection(*(set(each) for each in constants))
            if not shared:
                continue
            tag = min(shared)
            pairs |= {(name, tag) for name in names}
            union = {
                "oneOf": [{"$ref": _REF + name} for name in names],
                "discriminator": {
                    "propertyName": tag,
                    "mapping": {
                        each[tag]: _REF + name
                        for name, each in zip(names, constants, strict=True)
                    },
                },
            }
            others = [branch for branch in branches if ref_name(branch) is None]
            for keyword in ("anyOf", "oneOf", "discriminator"):
                node.pop(keyword, None)
            node.update({"anyOf": [union, *others]} if others else union)
    return pairs


def _constants(schema: dict[str, Any]) -> dict[str, str]:
    return {
        name: declared["const"]
        for name, declared in schema.get("properties", {}).items()
        if isinstance(declared.get("const"), str)
    }


def open_response(schema: dict[str, Any], tags: set[str]) -> None:
    """Accept the fields, values, and union variants that the API adds later."""
    for name in SECRETS:
        for node in subschemas(schema.get("properties", {}).get(name)):
            if node.get("type") == "string":
                node["format"] = "password"
    tag_nodes = {id(schema["properties"][tag]) for tag in tags}
    for node in list(subschemas(schema)):
        if node.get("additionalProperties") is False:
            del node["additionalProperties"]
        if id(node) in tag_nodes:
            continue
        if node.get("type") == "boolean":
            node.pop("const", None)
        elif _values(node):
            _add_fallback(node, {"type": "string"})
        elif sum(ref_name(branch) is not None for branch in _branches(node)) > 1:
            _add_fallback(node, {"type": "object", "additionalProperties": True})


def _branches(node: dict[str, Any]) -> list[dict[str, Any]]:
    return node.get("oneOf") or node.get("anyOf") or []


def _add_fallback(node: dict[str, Any], fallback: dict[str, Any]) -> None:
    choice = dict(node)
    node.clear()
    for keyword in ("description", "default"):
        if keyword in choice:
            node[keyword] = choice.pop(keyword)
    node["anyOf"] = [choice, fallback]


def prepare(spec: dict[str, Any]) -> dict[str, Any]:
    """Change the specification in place, and return the schemas that need a model."""
    schemas = spec["components"]["schemas"]
    drop_deprecated(spec)
    split_inventory(spec)
    pairs = tag_unions(spec)
    bodies = [operation.get("requestBody") for _, _, operation in operations(spec)]
    responses = [operation["responses"] for _, _, operation in operations(spec)]
    returned = reachable(spec, responses)
    sent = reachable(spec, bodies)
    for name, schema in schemas.items():
        simplify(schema)
        if name in returned:
            open_response(schema, {tag for owner, tag in pairs if owner == name})
        if name in returned & sent:
            # The model has to accept the fields that the API adds later, so it can't
            # refuse a misspelled one. It sends that field, and the API refuses it.
            schema["additionalProperties"] = True
    return {name: schemas[name] for name in schemas if name in returned | sent}
