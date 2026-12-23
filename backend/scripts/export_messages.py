"""Every English sentence the server can show an officer, for the Hindi screens.

    python -m scripts.export_messages          # rewrite frontend/src/lib/server-messages.json
    python -m scripts.export_messages --check  # exit 1 if it is out of date (tests run this)

Read from the code itself: the text of every exception raised in app/ (what HTTP errors
carry as "detail"), and the details server health writes. A message with values in it
(an f-string) becomes a pattern with {} where each value goes. The frontend translates a
message from the server by exact text, then by pattern (src/lib/server-text.ts), and
`npm run check:hi` fails while any of these has no Hindi.

Left out: messages only machines read (camera uploads, the Indicus helpline bot).
"""

from __future__ import annotations

import ast
import json
import sys
from pathlib import Path

APP = Path(__file__).resolve().parents[1] / "app"
OUT = Path(__file__).resolve().parents[2] / "frontend" / "src" / "lib" / "server-messages.json"
MACHINE_ONLY = {"api/v1/ingest.py", "api/v1/helpline.py"}


def _text(node: ast.AST) -> str | None:
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return node.value
    if isinstance(node, ast.JoinedStr):
        return "".join(v.value if isinstance(v, ast.Constant) else "{}" for v in node.values)
    if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Add):  # "a" + f"b"
        a, b = _text(node.left), _text(node.right)
        return a + b if a is not None and b is not None else None
    return None


def _wanted(s: str | None) -> bool:
    # A sentence: has a space and a letter outside the placeholders.
    return bool(s) and " " in s.strip() and any(c.isalpha() for c in s.replace("{}", ""))


def collect() -> list[str]:
    found: set[str] = set()
    for f in sorted(APP.rglob("*.py")):
        rel = f.relative_to(APP).as_posix()
        if rel in MACHINE_ONLY:
            continue
        tree = ast.parse(f.read_text())
        for node in ast.walk(tree):
            if isinstance(node, ast.Raise) and isinstance(node.exc, ast.Call):
                for a in node.exc.args:
                    if _wanted(t := _text(a)):
                        found.add(t)
        if rel == "services/server_health.py":
            # out["disk"] = (ok, "detail"), and the age words _age returns.
            for node in ast.walk(tree):
                if isinstance(node, ast.Tuple) and len(node.elts) == 2 and _wanted(t := _text(node.elts[1])):
                    found.add(t)
                if isinstance(node, ast.Return) and isinstance(node.value, ast.Constant) and _text(node.value):
                    found.add(node.value.value)  # "never"
                if isinstance(node, ast.IfExp):  # each whole alternative, as shown
                    for sub in (node.body, node.orelse):
                        if (t := _text(sub)) is not None and any(c.isalpha() for c in t):
                            found.add(t)
    return sorted(found)


def main() -> int:
    msgs = collect()
    body = json.dumps(msgs, ensure_ascii=False, indent=1) + "\n"
    if "--check" in sys.argv:
        if not OUT.exists() or OUT.read_text() != body:
            print(f"{OUT.name} is out of date: run python -m scripts.export_messages")
            return 1
        return 0
    OUT.write_text(body)
    print(f"{len(msgs)} messages ({sum('{}' in m for m in msgs)} with values) -> {OUT}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
