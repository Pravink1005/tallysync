"""Catch "name is not defined" mistakes before they ship.

v2.0.6 shipped with Edit/Delete bill crashing on a missing import; a static
check finds that kind of bug in a second, without running the code.
"""

from pathlib import Path

import pytest

pyflakes_api = pytest.importorskip("pyflakes.api")
from pyflakes import messages  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
CHECKED = [ROOT / "backend" / "app", ROOT / "src", ROOT / "desktop_app.py"]
SERIOUS = (messages.UndefinedName, messages.UndefinedLocal, messages.UndefinedExport,
           messages.DuplicateArgument, messages.ReturnOutsideFunction)


class _Collect:
    def __init__(self):
        self.found = []

    def flake(self, message):
        if isinstance(message, SERIOUS):
            self.found.append(f"{message.filename}:{message.lineno}: {message.message % message.message_args}")

    def unexpectedError(self, filename, msg):
        self.found.append(f"{filename}: {msg}")

    def syntaxError(self, filename, msg, lineno, offset, text):
        self.found.append(f"{filename}:{lineno}: syntax error: {msg}")


def test_no_undefined_names_or_syntax_errors():
    report = _Collect()
    for target in CHECKED:
        files = [target] if target.is_file() else sorted(target.rglob("*.py"))
        for f in files:
            pyflakes_api.check(f.read_text(encoding="utf-8"), str(f.relative_to(ROOT)), report)
    assert not report.found, "\n".join(report.found)
