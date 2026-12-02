"""
Changed files

Where the changes a run selects properties by (``minigun.footprint``)
come from: a list of paths (``listed``), or git (``since``), which finds
every file changed since the merge base of a reference and ``HEAD``: in
commits, staged, unstaged or untracked.

A footprint holds the files whose functions a property ran, so a change
inside a function body reaches exactly the properties whose footprints
hold its file. A change outside function bodies (a constant, a class
attribute, a decorator, an import) may reach any property reading the
module, ran or not, so it also reaches the properties whose footprints
import the file (``importers``). Git keeps the old version of each file,
so ``since`` tells the two apart (``module_level_changed``); a listed
file may have changed anywhere and counts as changed outside function
bodies. A function that runs while a module is imported computes that
module's module-level values, so a change to its file also reaches the
properties whose footprints hold or import that module
(``Changes.computes``).
"""

from __future__ import annotations

import ast
import os
import subprocess
from collections.abc import Iterable, Mapping
from pathlib import Path

from minigun.footprint import Changes

__all__ = [
    "ChangesError",
    "listed",
    "since",
    "module_level_changed",
    "import_graph",
    "importers",
]


class ChangesError(Exception):
    """The changed files cannot be found."""


def _relative(root: Path, path: Path) -> str:
    return Path(os.path.relpath(path.resolve(), root.resolve())).as_posix()


def listed(root: Path, paths: Iterable[str | os.PathLike[str]]) -> Changes:
    """The changes of listed paths, relative to the current directory or
    absolute; each counts as changed outside function bodies."""
    files = frozenset(_relative(root, Path(path)) for path in paths)
    count = len(files)
    return Changes(
        files, files, f"in {count} listed file{'s' if count != 1 else ''}"
    )


###############################################################################
# Git
###############################################################################
def _git(directory: Path, *arguments: str) -> bytes:
    try:
        completed = subprocess.run(
            ["git", "-C", str(directory), *arguments],
            capture_output=True,
            check=False,
        )
    except FileNotFoundError:
        raise ChangesError(
            "git is not installed, so changes cannot be found with it"
        ) from None
    if completed.returncode != 0:
        message = completed.stderr.decode(errors="replace").strip()
        raise ChangesError(f"git {arguments[0]} failed: {message}")
    return completed.stdout


def _paths(output: bytes) -> list[str]:
    return [
        p for p in output.decode("utf-8", "surrogateescape").split("\0") if p
    ]


def _old(top: Path, base: str, path: str) -> str | None:
    completed = subprocess.run(
        ["git", "-C", str(top), "show", f"{base}:{path}"],
        capture_output=True,
        check=False,
    )
    if completed.returncode != 0:
        return None
    return completed.stdout.decode("utf-8", "replace")


def _new(path: Path) -> str | None:
    try:
        return path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return None


def since(
    root: Path, ref: str, computes: Mapping[str, Iterable[str]] | None = None
) -> Changes:
    """The files changed since the merge base of ``ref`` and ``HEAD``, in
    the working tree, untracked files included, relative to ``root``.

    Renames count as the removal of one file and the addition of another.

    :param computes: For a file whose functions ran while modules were
        imported, the files of those modules, relative to ``root``
        (``minigun.footprint.computing``); kept for the changed files.

    :raises ChangesError: When git is missing, ``root`` is not in a git
        repository, or ``ref`` names no commit.
    """
    top = Path(_git(root, "rev-parse", "--show-toplevel").decode().strip())
    base = _git(root, "merge-base", ref, "HEAD").decode().strip()
    changed = _paths(
        _git(top, "diff", "--name-only", "-z", "--no-renames", base, "--")
    ) + _paths(_git(top, "ls-files", "--others", "--exclude-standard", "-z"))
    files: set[str] = set()
    module_level: set[str] = set()
    for path in dict.fromkeys(changed):
        file = _relative(root, top / path)
        files.add(file)
        if not path.endswith(".py"):
            continue
        if module_level_changed(_old(top, base, path), _new(top / path)):
            module_level.add(file)
    computed = {
        file: frozenset(modules)
        for file, modules in (computes or {}).items()
        if file in files
    }
    return Changes(
        frozenset(files), frozenset(module_level), f"since {ref}", computed
    )


###############################################################################
# Module-level changes
###############################################################################
class _Skeleton(ast.NodeTransformer):
    """Removes what does not run when a module is imported: function
    bodies, and docstrings."""

    def _undocumented(self, body: list[ast.stmt]) -> list[ast.stmt]:
        if (
            body
            and isinstance(body[0], ast.Expr)
            and isinstance(body[0].value, ast.Constant)
            and isinstance(body[0].value.value, str)
        ):
            return body[1:]
        return body

    def visit_Module(self, node: ast.Module) -> ast.AST:
        node.body = self._undocumented(node.body)
        self.generic_visit(node)
        return node

    def visit_ClassDef(self, node: ast.ClassDef) -> ast.AST:
        node.body = self._undocumented(node.body)
        self.generic_visit(node)
        return node

    def visit_FunctionDef(self, node: ast.FunctionDef) -> ast.AST:
        node.body = [ast.Pass()]
        self.generic_visit(node)
        return node

    def visit_AsyncFunctionDef(self, node: ast.AsyncFunctionDef) -> ast.AST:
        node.body = [ast.Pass()]
        self.generic_visit(node)
        return node


def _skeleton(source: str) -> str | None:
    try:
        tree = ast.parse(source)
    except (SyntaxError, ValueError):
        return None
    return ast.dump(_Skeleton().visit(tree))


def module_level_changed(old: str | None, new: str | None) -> bool:
    """Whether two versions of a Python file differ outside function
    bodies, docstrings and comments; None is a missing version. An added
    or removed file, or one that does not parse, counts as changed."""
    old_skeleton = None if old is None else _skeleton(old)
    new_skeleton = None if new is None else _skeleton(new)
    return old_skeleton is None or old_skeleton != new_skeleton


###############################################################################
# Imports
###############################################################################
def _targets(
    tree: ast.Module,
    names: list[str],
    is_package: bool,
    modules: Mapping[str, str],
) -> set[str]:
    found: set[str] = set()
    for node in ast.walk(tree):
        candidates: list[str] = []
        if isinstance(node, ast.Import):
            for alias in node.names:
                parts = alias.name.split(".")
                # Importing a submodule runs its packages too.
                candidates.extend(
                    ".".join(parts[: i + 1]) for i in range(len(parts))
                )
        elif isinstance(node, ast.ImportFrom):
            bases: list[str] = []
            if node.level:
                for name in names:
                    package = name.split(".")
                    if not is_package:
                        package = package[:-1]
                    package = package[: len(package) - (node.level - 1)]
                    base = ".".join(package)
                    if node.module:
                        base = f"{base}.{node.module}" if base else node.module
                    bases.append(base)
            elif node.module:
                bases.append(node.module)
            for base in bases:
                parts = base.split(".")
                candidates.extend(
                    ".".join(parts[: i + 1]) for i in range(len(parts))
                )
                for alias in node.names:
                    candidates.append(f"{base}.{alias.name}")
        found.update(modules[name] for name in candidates if name in modules)
    return found


def import_graph(
    root: Path, modules: Mapping[str, str], files: Iterable[str] = ()
) -> dict[str, set[str]]:
    """The project files each project file imports.

    Imports are read from each file's source, wherever they appear, and
    resolved by the modules already imported: a file importing a module
    that has not been imported, or loaded by path, is not linked to it.

    :param modules: The file of each imported project module by name,
        relative to ``root``.
    :param files: Further files to read the imports of, such as the files
        of footprints; relative imports in a file without a module name
        are not resolved.
    """
    names: dict[str, list[str]] = {}
    for name, file in modules.items():
        names.setdefault(file, []).append(name)
    graph: dict[str, set[str]] = {}
    for file in sorted(set(modules.values()) | set(files)):
        if not file.endswith(".py"):
            continue
        try:
            tree = ast.parse((root / file).read_text(encoding="utf-8"))
        except (OSError, SyntaxError, ValueError, UnicodeDecodeError):
            continue
        graph[file] = _targets(
            tree, names.get(file, []), file.endswith("__init__.py"), modules
        ) - {file}
    return graph


def importers(graph: Mapping[str, set[str]], file: str) -> frozenset[str]:
    """The files of an import graph importing a file, directly or not,
    the file itself included."""
    reverse: dict[str, set[str]] = {}
    for importer, imported in graph.items():
        for target in imported:
            reverse.setdefault(target, set()).add(importer)
    seen = {file}
    todo = [file]
    while todo:
        for importer in reverse.get(todo.pop(), ()):
            if importer not in seen:
                seen.add(importer)
                todo.append(importer)
    return frozenset(seen)
