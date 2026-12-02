"""Properties of changed files: lists, git, module-level edits, imports."""

import os
import tempfile
from pathlib import Path
from typing import Any

import minigun.changes as ch
import minigun.fixture as f
import minigun.generate as g
from minigun import check
from minigun.specify import conj, context, prop
from tests._support import git

###############################################################################
# Module-level edits
###############################################################################

#: The fields of a module's source that run when it is imported.
_MODULE_LEVEL = ("module", "limit", "decorator", "default", "attribute")

#: The fields that do not: function bodies, docstrings and comments.
_INNER = ("doc", "body", "function_doc", "comment", "class_doc", "method")

_TEMPLATE = '''"""Module {doc}."""
import {module}
LIMIT = {limit}
@functools.lru_cache(maxsize={decorator})
def f(x={default}):
    """Function {function_doc}."""
    # Comment {comment}
    return x + {body}
class C:
    """Class {class_doc}."""
    attribute = {attribute}
    def m(self):
        return {method}
'''


def _version() -> g.Generator[dict[str, Any]]:
    # Two values per field, so two versions often agree on a field.
    return g.map(
        lambda values: dict(zip(_MODULE_LEVEL + _INNER, values, strict=True)),
        g.tuples(
            g.one_of(["os", "functools"]),
            *(g.int_range(1, 2) for _ in range(len(_MODULE_LEVEL) - 1)),
            *(g.int_range(1, 2) for _ in _INNER),
        ),
    )


@context(_version(), _version())
@prop("a change is module-level exactly when code outside bodies changed")
def _module_level(old: dict[str, Any], new: dict[str, Any]) -> bool:
    expected = any(old[field] != new[field] for field in _MODULE_LEVEL)
    old_source = _TEMPLATE.format(**old)
    new_source = _TEMPLATE.format(**new)
    return (
        ch.module_level_changed(old_source, new_source) == expected
        and ch.module_level_changed(None, new_source)
        and ch.module_level_changed(old_source, None)
        and ch.module_level_changed(old_source, "def (\n")
    )


###############################################################################
# Listed files
###############################################################################


@context(g.bounded_sets(0, 4, g.one_of(["a.py", "b/c.py", "d.txt", "e.py"])))
@prop("listed files are relative to the root and all count as module-level")
def _listed(names: set[str]) -> bool:
    root = Path.cwd()
    paths: list[str | os.PathLike[str]] = [
        *sorted(names),
        *(root / name for name in sorted(names)),
    ]
    changes = ch.listed(root, paths)
    count = len(names)
    return (
        changes.files == frozenset(names)
        and changes.module_level == changes.files
        and changes.source
        == f"in {count} listed file{'s' if count != 1 else ''}"
    )


###############################################################################
# Git
###############################################################################


def _source(constant: int, body: int) -> str:
    return f"LIMIT = {constant}\ndef f():\n    return {body}\n"


def _edit(module_level: bool) -> str:
    return _source(2, 1) if module_level else _source(1, 2)


@context(g.bools(), g.bools(), g.bools())
@prop(
    "changes since a reference are those since the merge base, from git",
    attempts=4,
)
def _since(
    committed_module_level: bool, edited: bool, a_module_level: bool
) -> bool:
    repo = f.temporary_path()
    git(repo, "init", "-q")
    git(repo, "checkout", "-q", "-b", "main")
    for name in ("a.py", "b.py", "d.py", "old.py"):
        (repo / name).write_text(_source(1, 1))
    (repo / "data.txt").write_text("data")
    (repo / "sub").mkdir()
    (repo / "sub" / "inner.py").write_text(_source(1, 1))
    (repo / ".gitignore").write_text("*.log\n")
    git(repo, "add", ".")
    git(repo, "commit", "-q", "-m", "base")
    git(repo, "checkout", "-q", "-b", "feature")
    git(repo, "checkout", "-q", "main")
    # A change on main only, after the branch point, is not a change of
    # the branch.
    (repo / "d.py").write_text(_source(3, 3))
    git(repo, "commit", "-q", "-am", "main only")
    git(repo, "checkout", "-q", "feature")
    (repo / "b.py").write_text(_edit(committed_module_level))
    git(repo, "commit", "-q", "-am", "feature")
    if edited:
        (repo / "a.py").write_text(_edit(a_module_level))
    (repo / "untracked.py").write_text("X = 1\n")
    (repo / "ignored.log").write_text("ignored")
    git(repo, "rm", "-q", "data.txt")
    # A rename is the removal of one file and the addition of another.
    git(repo, "mv", "old.py", "moved.py")
    (repo / "sub" / "inner.py").write_text(_source(1, 2))
    changes = ch.since(
        repo,
        "main",
        {"b.py": {"user.py"}, "d.py": {"user.py"}},
    )
    expected = {
        "b.py",
        "untracked.py",
        "data.txt",
        "old.py",
        "moved.py",
        "sub/inner.py",
    } | ({"a.py"} if edited else set())
    expected_module_level = (
        {"untracked.py", "old.py", "moved.py"}
        | ({"b.py"} if committed_module_level else set())
        | ({"a.py"} if edited and a_module_level else set())
    )
    # From a subdirectory, the same files relative to it.
    inner = ch.since(repo / "sub", "main")
    return (
        changes.files == frozenset(expected)
        and changes.module_level == frozenset(expected_module_level)
        and changes.computes == {"b.py": frozenset({"user.py"})}
        and changes.source == "since main"
        and inner.files
        == frozenset(
            file[4:] if file.startswith("sub/") else f"../{file}"
            for file in expected
        )
        and inner.module_level
        == frozenset(
            file[4:] if file.startswith("sub/") else f"../{file}"
            for file in expected_module_level
        )
    )


@prop("git errors are errors: an unknown reference or no repository")
def _git_errors(seed: int) -> bool:
    repo = f.temporary_path()
    git(repo, "init", "-q")
    (repo / "a.py").write_text("")
    git(repo, "add", ".")
    git(repo, "commit", "-q", "-m", "base")
    outcomes = []
    with tempfile.TemporaryDirectory() as outside:
        for root, ref, command in (
            (repo, "no-such-ref", "merge-base"),
            (Path(outside), "HEAD", "rev-parse"),
        ):
            try:
                ch.since(root, ref)
            except ch.ChangesError as error:
                # The error names the git command that failed.
                outcomes.append(f"git {command} failed" in str(error))
            else:
                outcomes.append(False)
    return all(outcomes)


###############################################################################
# Imports
###############################################################################

_FORMS = [
    "import pkg.m{j}\n",
    "from pkg import m{j}\n",
    "from . import m{j}\n",
    "from .m{j} import name\n",
    "import pkg.m{j} as alias\n",
    "def later():\n    import pkg.m{j}\n",
]


#: Imports from a subpackage, two levels up.
_UP = ["from .. import m{j}\n", "from ..m{j} import name\n"]


@context(
    g.bounded_lists(
        0,
        8,
        g.tuples(g.int_range(0, 4), g.int_range(0, 4), g.one_of(_FORMS)),
    ),
    g.bounded_lists(0, 3, g.tuples(g.int_range(0, 4), g.one_of(_UP))),
)
@prop("a file's importers are the files whose imports reach it")
def _importers(
    edges: list[tuple[int, int, str]], up: list[tuple[int, str]]
) -> bool:
    root = f.temporary_path()
    (root / "pkg" / "sub").mkdir(parents=True)
    (root / "pkg" / "__init__.py").write_text("")
    (root / "pkg" / "sub" / "__init__.py").write_text("")
    sources = dict.fromkeys(range(5), "name = 1\n")
    linked: set[tuple[int, int]] = set()
    for i, j, form in edges:
        if i != j:
            sources[i] += form.format(j=j)
            linked.add((i, j))
    for i, source in sources.items():
        (root / "pkg" / f"m{i}.py").write_text(source)
    # The subpackage's module is numbered 5.
    (root / "pkg" / "sub" / "n.py").write_text(
        "".join(form.format(j=j) for j, form in up)
    )
    linked |= {(5, j) for j, _ in up}
    files = {i: f"pkg/m{i}.py" for i in range(5)} | {5: "pkg/sub/n.py"}
    modules = {
        "pkg": "pkg/__init__.py",
        "pkg.sub": "pkg/sub/__init__.py",
        "pkg.sub.n": "pkg/sub/n.py",
    } | {f"pkg.m{i}": f"pkg/m{i}.py" for i in range(5)}
    graph = ch.import_graph(root, modules)
    for j in range(5):
        reaching = {j}
        while True:
            more = {i for i, k in linked if k in reaching} - reaching
            if not more:
                break
            reaching |= more
        expected = frozenset(files[i] for i in reaching)
        if ch.importers(graph, f"pkg/m{j}.py") != expected:
            return False
    # Importing a module of a package runs the package too.
    importing = {files[i] for i, _ in linked}
    return ch.importers(graph, "pkg/__init__.py") == frozenset(
        importing | {"pkg/__init__.py"}
    )


spec = conj(
    _module_level,
    _listed,
    _since,
    _git_errors,
    _importers,
)

if __name__ == "__main__":
    check(spec)
