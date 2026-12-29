"""Python help for the editor page: one process per open folder, JSON lines on stdin and stdout.

In:  {"id": 1, "do": "complete", "path": "src/a.py", "text": "...", "line": 3, "column": 7}
Out: {"id": 1, "result": ...} or {"id": 1, "error": "..."}

Jedi reads the code without running it. Ruff finds problems and formats. Packages of the project's own virtual
environment are read from their folder; its Python is never started.
"""
from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(sys.argv[1]).resolve()
MOST = 300


def packages() -> list[str]:
    found = []
    for name in (".venv", "venv", "env"):
        found += [str(p) for p in (ROOT / name / "Lib" / "site-packages", *(ROOT / name / "lib").glob("python3*/site-packages")) if p.is_dir()]
    return found


def script(ask: dict):
    import jedi

    global project
    if project is None:
        project = jedi.Project(ROOT, added_sys_path=packages(), load_unsafe_extensions=False)
    return jedi.Script(ask["text"], path=ROOT / ask["path"], project=project)


project = None


def inside(path) -> str | None:
    try:
        return Path(path).resolve().relative_to(ROOT).as_posix() if path else None
    except ValueError:
        return None


def place(name) -> dict | None:
    path = inside(name.module_path)
    return {"path": path, "line": name.line, "column": name.column, "name": name.name} if path and name.line else None


def complete(ask: dict) -> list[dict]:
    return [{"name": c.name, "kind": c.type} for c in script(ask).complete(ask["line"], ask["column"])[:MOST]]


def hover(ask: dict) -> str:
    parts = []
    for name in script(ask).help(ask["line"], ask["column"])[:2]:
        if text := name.docstring():
            head, _, rest = text.partition("\n\n")
            parts.append(f"```python\n{head}\n```\n\n{rest[:3000]}" if "(" in head.split("\n")[0] else text[:3000])
        elif name.type != "keyword":
            parts.append(f"```python\n{name.description}\n```")
    return "\n\n".join(parts)


def signature(ask: dict) -> dict | None:
    found = script(ask).get_signatures(ask["line"], ask["column"])
    if not found:
        return None
    return {"at": found[0].index or 0, "name": found[0].name, "params": [p.to_string() for p in found[0].params],
            "about": found[0].docstring(raw=True)[:1000]}


def definition(ask: dict) -> dict:
    names = script(ask).goto(ask["line"], ask["column"], follow_imports=True, follow_builtin_imports=False)
    found = [p for n in names if (p := place(n))]
    return {"places": found, "outside": bool(names) and not found}


def references(ask: dict) -> list[dict]:
    return [p for n in script(ask).get_references(ask["line"], ask["column"], include_builtins=False)[:1000] if (p := place(n))]


def rename(ask: dict) -> dict:
    changed = script(ask).rename(ask["line"], ask["column"], new_name=ask["name"])
    if changed.get_renames():
        raise ValueError("Tên này là tên tệp. Hãy đổi tên tệp trong cây thư mục.")
    files = {}
    for path, file in changed.get_changed_files().items():
        if (name := inside(path)) is None:
            raise ValueError("Tên này thuộc về một thư viện nên không đổi được.")
        files[name] = file.get_new_code()
    return files


def symbols(ask: dict) -> list[dict]:
    out = []
    for name in script(ask).get_names(all_scopes=True, definitions=True):
        if name.type not in ("class", "function") and (name.type != "statement" or name.parent().type != "module"):
            continue
        start, end = name.get_definition_start_position(), name.get_definition_end_position()
        if start and end:
            holder = name.parent()
            out.append({"name": name.name, "kind": "method" if name.type == "function" and holder and holder.type == "class" else name.type,
                        "in": holder.name if holder and holder.type in ("class", "function") else "", "start": start, "end": end,
                        "line": name.line, "column": name.column})
    return out[:2000]


def ruff(ask: dict, *args: str) -> subprocess.CompletedProcess:
    options = {"creationflags": subprocess.CREATE_NO_WINDOW} if sys.platform == "win32" else {}
    return subprocess.run([sys.executable, "-m", "ruff", *args, "--no-cache", "--stdin-filename", str(ROOT / ask["path"]), "-"],
                          input=ask["text"].encode("utf-8"), capture_output=True, cwd=ROOT, timeout=15, **options)


def problems(ask: dict) -> list[dict]:
    done = ruff(ask, "check", "--quiet", "--output-format", "json")
    if done.returncode not in (0, 1):
        raise ValueError(done.stderr.decode("utf-8", "replace").strip()[-300:] or "ruff không chạy được.")
    return [{"code": p.get("code") or "", "text": p["message"], "from": p["location"], "to": p["end_location"],
             "bad": not p.get("code") or p["code"] in ("F821", "F822", "F823") or p["code"].startswith("E9") or p["code"] == "invalid-syntax"}
            for p in json.loads(done.stdout or b"[]")[:500]]


def tidy(ask: dict) -> str:
    done = ruff(ask, "format", "--quiet")
    if done.returncode:
        raise ValueError("Tệp còn lỗi cú pháp nên chưa định dạng được.")
    return done.stdout.decode("utf-8")


DO = {f.__name__: f for f in (complete, hover, signature, definition, references, rename, symbols, problems)} | {"format": tidy}


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8", newline="\n")
    for line in sys.stdin.buffer:
        ask = json.loads(line)
        try:
            answer = {"id": ask["id"], "result": DO[ask["do"]](ask)}
        except ImportError:
            answer = {"id": ask["id"], "error": "missing"}
        except ValueError as exc:
            answer = {"id": ask["id"], "error": str(exc) or "Không làm được.", "tell": ask["do"] in ("rename", "format")}
        except Exception as exc:  # code that is half written confuses Jedi now and then; the next request may work
            answer = {"id": ask["id"], "error": f"{type(exc).__name__}: {exc}"[:300]}
        print(json.dumps(answer, ensure_ascii=False), flush=True)


main()
