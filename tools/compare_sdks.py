"""List what has another name in the Go SDK, or is in only one of the two SDKs.

Run it with `make compare-sdks GO_SDK=PATH`, with the path of a checkout of the Go SDK.
"""

import inspect
import re
import sys
import types
from pathlib import Path
from typing import Annotated, Any, Literal, get_args, get_origin

from pydantic import AliasPath, BaseModel

from names import NAMES, snake_case
from subimage import models
from subimage._model import Model
from subimage.resources import Resources

# Go has options for these, such as WithMaxRetries. A timeout is part of its context.
_OPTIONS = {"idempotency_key", "timeout", "max_retries"}

Facts = dict[str, set[str]]


def plain(name: str) -> str:
    """Return what is left of a name without the style of its language."""
    return name.replace("_", "").lower()


def go_facts(types_file: str, services_file: str) -> Facts:
    facts: Facts = {}
    embedded: dict[str, str] = {}
    for name, body in re.findall(r"(?ms)^type (\w+) struct \{\n(.*?)^\}", types_file):
        if name.startswith("Unknown"):
            continue
        facts[f"type {name}"] = fields = set()
        for field, kind, wire in re.findall(
            r'(?m)^\t(\w+)(?: +(\S+))? +`json:"([^",]+)', body
        ):
            if not kind:
                embedded[name] = field
                continue
            clears = " can be null" if kind.startswith("Nullable[") else ""
            fields.add(f"{plain(field)} = {wire}{clears}")
        if page := re.search(r"(?m)^\tPage\[(\w+)\]$", body):
            fields.add(f"page of {page[1]}")
    for name, field in embedded.items():
        facts[f"type {name}"] |= facts[f"type {field}"]
    for name in re.findall(r"(?m)^type (\w+) string$", types_file):
        values = re.findall(rf'(?m)^\t\w+ +{name} += "(.*)"$', types_file)
        facts[f"values {name}"] = set(values)
    for name in re.findall(r"(?m)^type (\w+) interface\{", types_file):
        members = re.findall(rf"(?m)^func \(\*(\w+)\) is{name}\(\)", types_file)
        facts[f"union {name}"] = {m for m in members if not m.startswith("Unknown")}

    queries = {
        name: re.findall(r'(?m)^\t(\w+) .*`query:"', body)
        for name, body in re.findall(
            r"(?ms)^type (\w+) struct \{\n(.*?)^\}", services_file
        )
    }
    for service, name, arguments, returns, body in re.findall(
        r"(?ms)^func \(s \*(\w+)Service\) (\w+)\(ctx context\.Context, (.*?)"
        r"options \.\.\.RequestOption\) (.*?) \{\n(.*?)^\}",
        services_file,
    ):
        fact = facts[f"method {service}.{snake_case(name)}"] = set()
        for argument in filter(None, arguments.split(", ")):
            word, _, kind = argument.partition(" *")
            if kind in queries:
                fact |= {plain(field) for field in queries[kind]}
            elif kind:
                fact.add(f"params {kind}")
            else:
                fact.add(plain(word.removesuffix(" string")))
        fact.add("returns " + re.sub(r"^\(?\*?|, error\)$", "", returns))
        fact |= {
            fact
            for fact, text in (
                ("reads", r"onlyReads: +true"),
                ("idempotency_key", r"takesKey: +true"),
                ("scope of the request", r"takesScope: +true"),
                ("shows a secret once", "ErrSecretLost"),
            )
            if re.search(text, body)
        }
    # A list takes the options of the method that reads one page.
    for name in [name for name in facts if name.endswith("_page")]:
        facts[name.removesuffix("_page")] |= facts[name] & {"scope of the request"}
    return facts


def python_facts() -> Facts:
    facts: Facts = {}
    for name, value in vars(models).items():
        if name in ("UTCDatetime", "Page", "Model") or not name.isidentifier():
            # Python's own time, and a page of one type.
            continue
        if get_origin(value) is Literal:
            facts[f"values {name}"] = set(get_args(value))
        elif get_origin(value) in (Annotated, types.UnionType):
            union = get_args(value)[0] if get_origin(value) is Annotated else value
            facts[f"union {name}"] = {member.__name__ for member in get_args(union)}
        elif isinstance(value, type) and issubclass(value, Model):
            facts[f"type {name}"] = _fields(value)
    for service in vars(Resources(None)).values():  # type: ignore[arg-type]
        for name, method in inspect.getmembers(type(service), inspect.isfunction):
            if not name.startswith("_"):
                key = f"method {type(service).__name__}.{name}"
                facts[key] = _signature(method)
    return facts


def _fields(model: type[BaseModel]) -> set[str]:
    facts = set()
    for base in model.__mro__:
        found = getattr(base, "__pydantic_generic_metadata__", {})
        if found.get("args"):
            facts.add(f"page of {found['args'][0].__name__}")
    for name, field in model.model_fields.items():
        # Go adds the tag of a variant by itself, and has a Page type of its own.
        if (
            get_origin(field.annotation) is Literal
            and len(get_args(field.annotation)) == 1
        ):
            continue
        if name in ("items", "total") and any("page of" in fact for fact in facts):
            continue
        wire: Any = field.validation_alias or name
        if isinstance(wire, AliasPath):
            wire = wire.path[-1]
        clears = " can be null" if name in getattr(model, "_nullable", ()) else ""
        facts.add(f"{plain(name)} = {wire}{clears}")
    return facts


def _signature(method: Any) -> set[str]:
    source = inspect.getsource(method)
    signature = inspect.signature(method)
    names = signature.parameters.keys() - {*_OPTIONS, "self", "params"}
    facts = {"idempotency_key"} & signature.parameters.keys()
    # A list passes the scope on to the method that reads one page.
    if '"X-Scope-Id"' in source or "scope_id=scope_id" in source:
        names -= {"scope_id"}
        facts.add("scope of the request")
    facts |= {plain(name) for name in names}
    if body := signature.parameters.get("params"):
        facts.add(f"params {str(body.annotation).removeprefix('models.')}")
    returns = str(signature.return_annotation).replace("models.", "")
    returns = {
        "None": "error",
        "dict[str, Any]": "json.RawMessage",
        "str": "string",
    }.get(returns, returns)
    returns = re.sub(r"^Iterator\[(.*)\]$", r"iter.Seq2[\1, error]", returns)
    facts.add("returns " + returns.replace(" | str", "").replace("[str", "[string"))
    if "reads=True" in source:
        facts.add("reads")
    if "shown_once=" in source:
        facts.add("shows a secret once")
    return facts


def differences(go: Facts, python: Facts) -> list[str]:
    found = [f"only in Go: {name}" for name in sorted(go.keys() - python.keys())]
    found += [f"only in Python: {name}" for name in sorted(python.keys() - go.keys())]
    for name in sorted(go.keys() & python.keys()):
        for language, only in (
            ("Go", go[name] - python[name]),
            ("Python", python[name] - go[name]),
        ):
            if only:
                found.append(f"only in Go's {name}: {', '.join(sorted(only))}")
                if language == "Python":
                    found[-1] = found[-1].replace("Go's", "Python's", 1)
    return found


def main() -> None:
    if len(sys.argv) != 2:
        sys.exit("Say where the Go SDK is: make compare-sdks GO_SDK=PATH")
    go_sdk = Path(sys.argv[1])
    found = []
    if NAMES.read_bytes() != (go_sdk / "api" / "names.txt").read_bytes():
        found.append("tools/names.txt isn't a copy of api/names.txt in the Go SDK")
    go = go_facts(
        (go_sdk / "types.gen.go").read_text(encoding="utf-8"),
        (go_sdk / "services.gen.go").read_text(encoding="utf-8"),
    )
    python = python_facts()
    found += differences(go, python)
    print(f"Go has {len(go)} names, and Python has {len(python)}.")
    print("\n".join(f"- {each}" for each in found) or "They are the same.")
    sys.exit(bool(found))


if __name__ == "__main__":
    main()
