"""Copy Subimage's public OpenAPI specification into this repository."""

import argparse
import json
import urllib.request
from pathlib import Path

from generate import SPEC
from spec import operations

PUBLIC_SPEC = "https://docs.subimage.io/api/openapi-public.json"


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--from", dest="source", help="a file, instead of the public URL"
    )
    source = parser.parse_args().source
    if source:
        raw = Path(source).read_bytes()
    else:
        with urllib.request.urlopen(PUBLIC_SPEC, timeout=60) as response:
            raw = response.read()
    spec = json.loads(raw)
    if not spec.get("openapi", "").startswith("3.1") or not any(operations(spec)):
        raise SystemExit("This isn't an OpenAPI 3.1 specification with operations.")
    SPEC.write_text(json.dumps(spec, indent=2, ensure_ascii=False) + "\n")


if __name__ == "__main__":
    main()
