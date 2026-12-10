#!/usr/bin/env python3
"""Canonical source and freezer entry point for Youlina."""
from __future__ import annotations

import json
import sys
from pathlib import Path


def _component_metadata() -> dict:
    manifest_path = Path(__file__).resolve().parent / "suite-pythoine-component.json"
    try:
        metadata = json.loads(manifest_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise SystemExit(f"Could not read Youlina component metadata: {exc}") from exc
    if not isinstance(metadata, dict):
        raise SystemExit("Could not read Youlina component metadata: root value is not an object")
    return metadata


def main(argv: list[str] | None = None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)

    # Keep version discovery dependency-light for source/factory validation.
    if "--version" in args:
        metadata = _component_metadata()
        try:
            name = str(metadata["name"])
            version = str(metadata["version"])
        except (KeyError, TypeError, ValueError) as exc:
            raise SystemExit(f"Could not read Youlina version metadata: {exc}") from exc
        print(f"{name} {version}")
        return 0

    # The root launcher is the real freezer-analysis entry.  Import the package
    # normally so generic freezing tools can discover the application graph.
    from youlina.youlina import main as application_main

    return application_main(args)


if __name__ == "__main__":
    raise SystemExit(main())
