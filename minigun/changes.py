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

Before any test module is imported, ``plan_imports`` chooses the ones the
changes may reach, from the footprints and a record of what importing
every test module ran (``record_imports``, kept in the footprints file);
it imports every one when a change is outside function bodies or the
record cannot be trusted.
"""

from __future__ import annotations

import ast
import dataclasses
import hashlib
import os
import subprocess
import sys
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from pathlib import Path

from minigun import footprint
from minigun.footprint import Changes, Footprint, ImportedModule, Imports

__all__ = [
    "ChangesError",
    "listed",
    "since",
    "module_level_changed",
    "skeleton_digest",
    "import_graph",
    "importers",
    "project_modules",
    "project_computes",
    "with_computes",
    "record_imports",
    "ImportPlan",
    "plan_imports",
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


def skeleton_digest(source: str | None) -> str | None:
    """A digest of a Python file's code outside function bodies,
    docstrings and comments; None for a missing file or one that does not
    parse."""
    skeleton = None if source is None else _skeleton(source)
    if skeleton is None:
        return None
    return hashlib.sha256(skeleton.encode()).hexdigest()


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
    return frozenset(_closure(_reverse(graph), file))


def project_modules(root: Path) -> dict[str, str]:
    """The file of every imported module under the project root, by
    module name, relative to the root."""
    found: dict[str, str] = {}
    for name, module in list(sys.modules.items()):
        filename = getattr(module, "__file__", None)
        if isinstance(filename, str):
            files = footprint.project_files(root, [filename])
            if files:
                found[name] = files[0]
    return found


def _reverse(graph: Mapping[str, Iterable[str]]) -> dict[str, set[str]]:
    reverse: dict[str, set[str]] = {}
    for importer, imported in graph.items():
        for target in imported:
            reverse.setdefault(target, set()).add(importer)
    return reverse


def _closure(reverse: Mapping[str, set[str]], file: str) -> set[str]:
    seen = {file}
    todo = [file]
    while todo:
        for importer in reverse.get(todo.pop(), ()):
            if importer not in seen:
                seen.add(importer)
                todo.append(importer)
    return seen


###############################################################################
# Imports
###############################################################################
def project_computes(
    root: Path, computed: Mapping[str, Iterable[str]]
) -> dict[str, set[str]]:
    """Import-time calls recorded by ``minigun.footprint.computing``,
    restricted to project files, relative to the project root."""
    found: dict[str, set[str]] = {}
    for filename, modules in computed.items():
        files = footprint.project_files(root, [filename])
        kept = set(footprint.project_files(root, modules))
        if files and kept:
            found.setdefault(files[0], set()).update(kept)
    return found


def with_computes(
    changes: Changes, computes: Mapping[str, Iterable[str]]
) -> Changes:
    """The changes with further import-time calls: for a changed file,
    files of modules its functions ran while they were imported. Those
    of files that did not change are left out."""
    merged = {file: set(modules) for file, modules in changes.computes.items()}
    for file, modules in computes.items():
        if file in changes.files:
            merged.setdefault(file, set()).update(modules)
    return dataclasses.replace(
        changes,
        computes={
            file: frozenset(modules)
            for file, modules in merged.items()
            if modules
        },
    )


def _content(path: Path) -> str:
    try:
        return hashlib.sha256(path.read_bytes()).hexdigest()
    except OSError:
        return "missing"


def _file_state(root: Path, file: str) -> tuple[str, str | None]:
    path = root / file
    skeleton = skeleton_digest(_new(path)) if file.endswith(".py") else None
    return _content(path), skeleton


def record_imports(
    root: Path,
    modules: Mapping[str, tuple[Path, Iterable[str]]],
    ran: Iterable[str],
    computed: Mapping[str, Iterable[str]],
) -> Imports:
    """The record of importing every test module, made right after the
    imports.

    :param modules: The file and property descriptions of every test
        module imported, by name.
    :param ran: The file names of the code that ran during the imports
        (``minigun.footprint.recording``).
    :param computed: What ``minigun.footprint.computing`` recorded during
        the imports.
    """
    files = set(footprint.project_files(root, ran))
    imported = {
        name: ImportedModule(_relative(root, path), tuple(descs))
        for name, (path, descs) in modules.items()
    }
    files.update(module.file for module in imported.values())
    graph = import_graph(root, project_modules(root), files)
    return Imports(
        imported,
        {file: _file_state(root, file) for file in sorted(files)},
        {
            file: frozenset(found)
            for file, found in project_computes(root, computed).items()
        },
        {file: frozenset(found) for file, found in graph.items()},
    )


@dataclass(frozen=True)
class ImportPlan:
    """The test modules a run selecting by changes imports.

    :param imported: The names of the test modules to import; None
        imports every one.
    :param skipped: The property descriptions of each test module not
        imported, as recorded, by name.
    :param computes: For a changed file, the files its functions reach
        through the modules they ran in while those were imported, by
        the record of imports, importers included
        (``Changes.computes``).
    :param why: Why every test module is imported, when it is.
    """

    imported: frozenset[str] | None
    skipped: Mapping[str, tuple[str, ...]]
    computes: Mapping[str, frozenset[str]]
    why: str = ""


def _every(why: str) -> ImportPlan:
    return ImportPlan(None, {}, {}, why)


def _named(files: Iterable[str]) -> str:
    listed = sorted(files)
    shown = ", ".join(listed[:3])
    return shown + (f" and {len(listed) - 3} more" if len(listed) > 3 else "")


def plan_imports(
    footprints: Mapping[str, Footprint],
    imports: Imports | None,
    root: Path,
    changes: Changes,
    candidates: Mapping[str, Path],
) -> ImportPlan:
    """The test modules among ``candidates`` that changes may reach,
    decided before any is imported.

    Every test module is imported when a change is module-level (it
    reaches importers, which footprints do not name), when there is no
    record of imports, or when a file whose code ran during the recorded
    imports changed outside function bodies since. Otherwise a test
    module is imported when the record does not name it, when a change
    reaches its file, or when one of its recorded properties has no
    current footprint or a footprint holding a file a change reaches. A
    change reaches its file, and, for a file whose functions ran while
    modules were imported, those modules and the files importing them.
    The files that changed only in function bodies since the record was
    made count as changes here, so that what they now run at import is
    imported too.

    :param candidates: The files of the test modules, by name.
    """
    if changes.module_level:
        return _every(
            f"{_named(changes.module_level)} changed outside function bodies"
        )
    if imports is None:
        return _every("no imports of every test module are recorded")
    changed = set(changes.files)
    for file, (content, skeleton) in imports.files.items():
        current, current_skeleton = _file_state(root, file)
        if current == content:
            continue
        if skeleton is None or current_skeleton != skeleton:
            return _every(
                f"{file} changed outside function bodies since every test "
                "module was imported"
            )
        changed.add(file)
    reverse = _reverse(imports.graph)
    reaching: dict[str, set[str]] = {}
    for file in changed:
        for module in imports.computes.get(file, ()):
            reaching.setdefault(file, set()).update(_closure(reverse, module))
    reached = changed.union(*reaching.values())
    contents: dict[str, str] = {}

    def _imported(name: str, path: Path) -> bool:
        module = imports.modules.get(name)
        if module is None or module.file != _relative(root, path):
            return True
        if module.file in reached:
            return True
        for desc in module.properties:
            found = footprints.get(desc)
            if (
                found is None
                or found.module != name
                or footprint.digest(root, found.files, contents) != found.digest
                or not reached.isdisjoint(found.files)
            ):
                return True
        return False

    imported = frozenset(
        name for name, path in candidates.items() if _imported(name, path)
    )
    return ImportPlan(
        imported,
        {
            name: imports.modules[name].properties
            for name in candidates
            if name not in imported
        },
        {
            file: frozenset(found)
            for file, found in reaching.items()
            if file in changes.files
        },
    )
