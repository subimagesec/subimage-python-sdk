"""Read `names.txt`, which decides the public names of every Subimage SDK.

The file is an exact copy of `api/names.txt` in the Go SDK, so its names have the form
that Go uses. Types keep it here, and methods, arguments, and fields become snake_case.
"""

import re
from dataclasses import dataclass, field
from pathlib import Path

NAMES = Path(__file__).with_name("names.txt")


@dataclass
class Method:
    service: str
    name: str
    item: str = ""
    reads: bool = False
    shows_once: str = ""

    @property
    def is_list(self) -> bool:
        return self.name.startswith("List")


@dataclass
class Field:
    name: str
    is_secret: bool = False
    embed: bool = False


@dataclass
class Names:
    """What the file decides. A place is SCHEMA.FIELD or OPERATION.PARAMETER."""

    methods: dict[str, Method] = field(default_factory=dict)
    types: dict[str, str] = field(default_factory=dict)
    enums: dict[str, str] = field(default_factory=dict)
    added_values: dict[str, list[str]] = field(default_factory=dict)
    unions: dict[str, str] = field(default_factory=dict)
    fields: dict[str, Field] = field(default_factory=dict)
    typed: set[str] = field(default_factory=set)
    nullable: dict[str, bool] = field(default_factory=dict)
    notes: dict[str, str] = field(default_factory=dict)
    unused: set[tuple[str, str]] = field(default_factory=set)
    """The lines that the specification didn't need yet."""

    def use(self, section: str, key: str) -> None:
        self.unused.discard((section, key))

    def field_name(self, place: str, name: str) -> str:
        if place not in self.fields:
            return name
        self.use("fields", place)
        return self.fields[place].name


def read_names(text: str | None = None) -> Names:
    names = Names()
    section = ""
    text = NAMES.read_text(encoding="utf-8") if text is None else text
    for number, line in enumerate(text.splitlines(), 1):
        words = line.split()
        if not words or line.startswith("#"):
            continue
        if line.startswith("["):
            section = line.strip("[] ")
            continue
        try:
            _add(names, section, words)
        except ValueError as error:
            raise SystemExit(f"names.txt, line {number}: {error}") from None
    return names


def _add(names: Names, section: str, words: list[str]) -> None:
    first, second, *rest = words
    keys = [first]
    match section:
        case "operations":
            service, name = first.split(".")
            method = Method(service, name)
            for option in rest:
                match option.split("="):
                    case ["reads"]:
                        method.reads = True
                    case ["item", schema]:
                        method.item = schema
                    case ["shows-once", secret]:
                        method.shows_once = secret
                    case ["params", _]:
                        # Python has a named argument for each query parameter instead.
                        pass
                    case _:
                        raise ValueError(f"unknown option {option!r}")
            names.methods[second] = method
            keys = [second]
        case "types":
            names.types[first] = second
        case "enums" | "unions":
            keys = [word for word in words[1:] if not word.startswith("+")]
            places = names.enums if section == "enums" else names.unions
            places.update(dict.fromkeys(keys, first))
            added = [word[1:] for word in words[1:] if word.startswith("+")]
            if added:
                names.added_values[first] = added
        case "fields":
            named = Field(second if "embed" in rest else snake_case(second))
            for option in rest:
                match option.split("="):
                    case ["embed"]:
                        named.embed = True
                    case ["type", kind]:
                        # The other types are for Go only.
                        named.is_secret = kind == "Secret"
                        names.typed.add(first)
                    case _:
                        raise ValueError(f"unknown option {option!r}")
            names.fields[first] = named
        case "nullable":
            if second not in ("yes", "no"):
                raise ValueError("the answer is yes or no")
            names.nullable[first] = second == "yes"
        case "notes":
            names.notes[first] = " ".join(words[1:])
        case "words":
            # Only for the capital letters of Go.
            return
        case _:
            raise ValueError(f"unknown section {section!r}")
    for key in keys:
        if (section, key) in names.unused:
            raise ValueError(f"{key} is there twice")
        names.unused.add((section, key))


def snake_case(name: str) -> str:
    for word in ("IPs", "M2M", "OAuth"):
        name = name.replace(word, word.capitalize())
    boundary = r"(?<=[a-z0-9])(?=[A-Z])|(?<=[A-Z])(?=[A-Z][a-z])"
    return re.sub(boundary, "_", name).lower()
