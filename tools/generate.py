"""Generate the models from `spec/openapi.json`.

Run it with `make generate`.
"""

import json
import re
import subprocess
import tempfile
from pathlib import Path
from typing import Any

from spec import prepare

ROOT = Path(__file__).resolve().parents[1]
SPEC = ROOT / "spec" / "openapi.json"
PACKAGE = ROOT / "src" / "subimage"


def main() -> None:
    spec = json.loads(SPEC.read_text())
    models = prepare(spec)
    write_models(
        {**spec, "paths": {}, "components": {"schemas": models}}, PACKAGE / "models.py"
    )
    subprocess.run(["ruff", "check", "--quiet", "--fix", PACKAGE], check=True)
    subprocess.run(["ruff", "format", "--quiet", PACKAGE], check=True)


def write_models(spec: dict[str, Any], output: Path) -> None:
    with tempfile.TemporaryDirectory() as directory:
        prepared = Path(directory) / "openapi.json"
        prepared.write_text(json.dumps(spec))
        # The options are in pyproject.toml.
        subprocess.run(
            ["datamodel-codegen", "--input", prepared, "--output", output],
            check=True,
            cwd=ROOT,
        )
    # Pydantic would read the source file again on import to find the docstrings.
    text = output.read_text().replace("        use_attribute_docstrings=True,\n", "")
    text = text.replace("    model_config = ConfigDict(\n    )\n", "")
    # The API leaves the time zone out of some times. They are all in UTC.
    text = re.sub(r"(?m)^(    \w+: .*)\bdatetime\b", r"\1UTCDatetime", text)
    text = text.replace(
        "from __future__ import annotations\n",
        "from __future__ import annotations\nfrom subimage._model import UTCDatetime\n",
        1,
    )
    output.write_text(text)


if __name__ == "__main__":
    main()
