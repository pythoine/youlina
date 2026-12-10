#!/usr/bin/env python3
"""Dependency-light regression tests for Youlindo -> Youlina config migration."""
from __future__ import annotations

from pathlib import Path
from tempfile import TemporaryDirectory
import sys

PROGRAM_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROGRAM_DIR))
from config_migration import migrate_legacy_config  # noqa: E402


def main() -> int:
    with TemporaryDirectory(prefix="youlina-config-migration-") as temp:
        root = Path(temp)
        legacy = root / "youlindo" / "youlindo.conf"
        new = root / "youlina" / "youlina.conf"
        legacy.parent.mkdir(parents=True)
        legacy.write_text("[General]\ndownload_folder=/tmp/legacy-media\nsidebar_width=360\n", encoding="utf-8")
        original = legacy.read_bytes()

        migrated, error = migrate_legacy_config(new, legacy)
        assert migrated is True and error == ""
        assert new.read_bytes() == original
        assert legacy.read_bytes() == original

        # Existing Youlina configuration wins and is never overwritten by legacy data.
        new.write_text("[General]\ndownload_folder=/tmp/youlina-media\n", encoding="utf-8")
        legacy.write_text("[General]\ndownload_folder=/tmp/changed-legacy\n", encoding="utf-8")
        expected_new = new.read_bytes()
        expected_legacy = legacy.read_bytes()
        migrated, error = migrate_legacy_config(new, legacy)
        assert migrated is False and error == ""
        assert new.read_bytes() == expected_new
        assert legacy.read_bytes() == expected_legacy

    with TemporaryDirectory(prefix="youlina-config-no-legacy-") as temp:
        root = Path(temp)
        new = root / "youlina" / "youlina.conf"
        legacy = root / "youlindo" / "youlindo.conf"
        migrated, error = migrate_legacy_config(new, legacy)
        assert migrated is False and error == ""
        assert not new.exists()

    print("Youlina config migration QA: PASS")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
