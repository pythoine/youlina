"""Dependency-light legacy preference migration for the Youlindo -> Youlina rebrand."""
from __future__ import annotations

from pathlib import Path
import shutil


def migrate_legacy_config(new_config: Path, legacy_config: Path) -> tuple[bool, str]:
    """Copy legacy preferences once without deleting or overwriting either profile.

    Returns ``(migrated, error_message)``. Existing Youlina configuration always
    wins. The legacy Youlindo file is never removed or modified.
    """
    new_config = Path(new_config)
    legacy_config = Path(legacy_config)
    if new_config.exists() or not legacy_config.is_file():
        return False, ""
    try:
        new_config.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        shutil.copy2(legacy_config, new_config)
        try:
            new_config.chmod(0o600)
        except OSError:
            pass
    except OSError as exc:
        return False, f"Could not import legacy Youlindo preferences from {legacy_config}: {exc}"
    return True, ""
