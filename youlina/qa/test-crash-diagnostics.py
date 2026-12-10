#!/usr/bin/env python3
"""Dependency-light regression tests for Youlina crash-diagnostic persistence."""
from __future__ import annotations

import ast
import contextlib
from datetime import datetime
import io
import os
from pathlib import Path
import sys
import tempfile
import traceback

PROGRAM_DIR = Path(__file__).resolve().parent.parent
SOURCE = PROGRAM_DIR / "youlina.py"
CRASH_DIAGNOSTIC_NAME = "youlina-crash-diagnostic.log"


def _load_diagnostic_functions():
    source_text = SOURCE.read_text(encoding="utf-8")
    tree = ast.parse(source_text, filename=str(SOURCE))
    wanted = {"_crash_diagnostic_path", "_record_unhandled_exception", "_write_console_line"}
    nodes = [node for node in tree.body if isinstance(node, ast.FunctionDef) and node.name in wanted]
    assert {node.name for node in nodes} == wanted
    module = ast.Module(body=nodes, type_ignores=[])
    ast.fix_missing_locations(module)
    namespace = {
        "Path": Path,
        "datetime": datetime,
        "os": os,
        "sys": sys,
        "traceback": traceback,
        "CRASH_DIAGNOSTIC_NAME": CRASH_DIAGNOSTIC_NAME,
    }
    exec(compile(module, str(SOURCE), "exec"), namespace)
    return namespace, tree


def _synthetic_exception():
    try:
        raise RuntimeError("synthetic diagnostic crash")
    except RuntimeError:
        return sys.exc_info()


def _assert_hooks_preserve_original_exception(tree: ast.Module) -> None:
    installer = next(
        node for node in tree.body
        if isinstance(node, ast.FunctionDef) and node.name == "_install_crash_diagnostics"
    )
    nested = {
        node.name: node for node in installer.body
        if isinstance(node, ast.FunctionDef)
    }
    main_hook = nested["exception_hook"]
    thread_hook = nested["thread_exception_hook"]

    main_calls = [ast.unparse(node.func) for node in ast.walk(main_hook) if isinstance(node, ast.Call)]
    thread_calls = [ast.unparse(node.func) for node in ast.walk(thread_hook) if isinstance(node, ast.Call)]
    assert "_record_unhandled_exception" in main_calls
    assert "sys.__excepthook__" in main_calls
    assert main_calls.index("_record_unhandled_exception") < main_calls.index("sys.__excepthook__")
    assert "_record_unhandled_exception" in thread_calls
    assert "threading.__excepthook__" in thread_calls
    assert thread_calls.index("_record_unhandled_exception") < thread_calls.index("threading.__excepthook__")


def main() -> int:
    namespace, tree = _load_diagnostic_functions()
    record = namespace["_record_unhandled_exception"]
    exc_type, exc_value, exc_tb = _synthetic_exception()

    with tempfile.TemporaryDirectory(prefix="youlina-crash-qa-") as temp:
        config = Path(temp) / "config"
        namespace["CONFIG_DIRECTORY"] = config
        stderr = io.StringIO()
        with contextlib.redirect_stderr(stderr):
            result = record(exc_type, exc_value, exc_tb, context="QA success")
        diagnostic = config / CRASH_DIAGNOSTIC_NAME
        assert result is True
        assert diagnostic.is_file()
        content = diagnostic.read_text(encoding="utf-8")
        assert "UNHANDLED EXCEPTION" in content
        assert "QA success" in content
        assert "RuntimeError: synthetic diagnostic crash" in content
        message = stderr.getvalue()
        assert f"Unhandled exception logged to {diagnostic}" in message
        assert "Failed to save crash diagnostic" not in message

    with tempfile.TemporaryDirectory(prefix="youlina-crash-qa-") as temp:
        blocked = Path(temp) / "blocked"
        blocked.write_text("not a directory", encoding="utf-8")
        namespace["CONFIG_DIRECTORY"] = blocked
        intended = blocked / CRASH_DIAGNOSTIC_NAME
        stderr = io.StringIO()
        with contextlib.redirect_stderr(stderr):
            result = record(exc_type, exc_value, exc_tb, context="QA failure")
        assert result is False
        message = stderr.getvalue()
        assert f"Failed to save crash diagnostic to {intended}:" in message
        assert "Unhandled exception logged to" not in message
        assert not intended.exists()

    _assert_hooks_preserve_original_exception(tree)
    print("Youlina crash diagnostics QA: PASS")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
