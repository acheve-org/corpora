"""Every import in the code, the tests and the scripts points at something that exists, imports inside functions included.

Ruff does not resolve imports, and an import inside a function body fails only when that function runs (the ingest and
lemmafix modules have several). This reads the source instead of importing it, so it also covers code the test
suite never reaches. It keeps module moves (e.g. into subpackages) honest.
"""
import ast
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SRC = ROOT / "src"
SOURCES = [
    *sorted((SRC / "corpora").rglob("*.py")),
    *sorted((ROOT / "tests").rglob("*.py")),
    *sorted((ROOT / "scripts").rglob("*.py")),
]


def _module_file(dotted: str) -> Path | None:
    """The file of an absolute module name (package or module), or None when it is not ours."""
    base = ROOT if dotted.split(".")[0] == "tests" else SRC
    path = base.joinpath(*dotted.split("."))
    if (path / "__init__.py").is_file():
        return path / "__init__.py"
    if path.with_suffix(".py").is_file():
        return path.with_suffix(".py")
    if path.is_dir():
        return path               # a namespace package (corpora has no __init__.py)
    return None


def _bindings(file: Path) -> set[str]:
    """Names a module defines at its top level (also inside if/try/with blocks)."""
    names: set[str] = set()

    def visit(body):
        for node in body:
            if isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef | ast.ClassDef):
                names.add(node.name)
            elif isinstance(node, ast.Assign):
                for target in node.targets:
                    names.update(n.id for n in ast.walk(target) if isinstance(n, ast.Name))
            elif isinstance(node, ast.AnnAssign | ast.AugAssign):
                names.update(n.id for n in ast.walk(node.target) if isinstance(n, ast.Name))
            elif isinstance(node, ast.Import | ast.ImportFrom):
                names.update((a.asname or a.name).split(".")[0] for a in node.names)
            elif isinstance(node, ast.For):
                names.update(n.id for n in ast.walk(node.target) if isinstance(n, ast.Name))
                visit(node.body)
            elif isinstance(node, ast.If | ast.While):
                visit(node.body)
                visit(node.orelse)
            elif isinstance(node, ast.Try):
                for part in (node.body, node.orelse, node.finalbody, *[h.body for h in node.handlers]):
                    visit(part)
            elif isinstance(node, ast.With):
                visit(node.body)

    visit(ast.parse(file.read_text(encoding="utf-8")).body)
    return names


def _package_of(file: Path) -> str:
    """The dotted package a file's relative imports start from."""
    base = SRC if SRC in file.parents else ROOT
    parts = list(file.relative_to(base).with_suffix("").parts)
    return ".".join(parts[:-1])


def _problems(file: Path) -> list[str]:
    found = []
    where = file.relative_to(ROOT)
    for node in ast.walk(ast.parse(file.read_text(encoding="utf-8"))):
        if isinstance(node, ast.Import):
            for alias in node.names:
                top = alias.name.split(".")[0]
                if top in ("corpora", "tests") and not _module_file(alias.name):
                    found.append(f"{where}:{node.lineno}: import {alias.name}: no such module")
        elif isinstance(node, ast.ImportFrom):
            if node.level:
                parts = _package_of(file).split(".") if _package_of(file) else []
                parts = parts[: len(parts) - (node.level - 1)] if node.level > 1 else parts
                module = ".".join([*parts, *([node.module] if node.module else [])])
            else:
                module = node.module or ""
                if module.split(".")[0] not in ("corpora", "tests"):
                    continue                  # third party or standard library
            target = _module_file(module) if module else None
            if module and target is None:
                found.append(f"{where}:{node.lineno}: from {'.' * node.level}{node.module or ''}: no such module")
                continue
            for alias in node.names:
                if alias.name == "*":
                    continue
                if _module_file(f"{module}.{alias.name}" if module else alias.name):
                    continue                  # a submodule
                if target is not None and target.is_file() and alias.name in _bindings(target):
                    continue
                found.append(f"{where}:{node.lineno}: cannot import {alias.name} from {module or '.'}")
    return found


def test_every_import_resolves():
    problems = [p for f in SOURCES for p in _problems(f)]
    assert not problems, "\n" + "\n".join(problems)


def test_the_resolver_flags_a_broken_import():
    """Guards the test above: a bad name, a bad module and a bad import inside a function are all reported."""
    bad = ROOT / "tests" / "_tmp_resolver_probe.py"
    bad.write_text(
        "from corpora import db, no_such_module\n"
        "from corpora.db import no_such_name\n"
        "import corpora.no_such_module\n"
        "def f():\n"
        "    from corpora import also_missing\n",
        encoding="utf-8",
    )
    try:
        found = _problems(bad)
    finally:
        bad.unlink()
    assert len(found) == 4, found
