"""
Footprints: the project files each property runs

A run with a footprints file records, for every property it evaluates,
the files whose Python functions ran while the property was evaluated:
its law, its generators and shrinkers, and everything they call. A later
run given the files that changed then evaluates only the properties
whose footprints those changes reach (``affected``).

Recording uses ``sys.monitoring`` (``recording``): each function start is
seen once per property, so the cost is a callback per distinct function,
not per call. Only files under the project root are kept, outside the
interpreter's own directories and minigun's fixture directory.

A footprint stays valid as code changes, because a property can only
come to run new code through code it already runs, and that code is then
a changed file. Each footprint carries a digest of its files' contents
when recorded; a property whose recorded files changed since then is
evaluated again whatever the changes given, so a footprint recorded on
another branch never hides anything. A footprint does not see values a
property reads from a module none of whose functions it runs, such as a
constant; a change outside function bodies therefore also reaches the
properties whose footprints import the changed file (see
``minigun.changes``).

A file may also hold a record of what importing every test module ran
(``Imports``), from which a later run chooses the test modules to import
(``minigun.changes.plan_imports``).

A file is JSON, written whole through a temporary file. It belongs to one
machine and checkout: keep it out of version control.
"""

from __future__ import annotations

import hashlib
import inspect
import json
import os
import sys
from collections.abc import Callable, Iterable, Iterator, Mapping
from contextlib import contextmanager
from dataclasses import dataclass, field
from pathlib import Path
from types import CodeType, FrameType
from typing import Any

__all__ = [
    "FORMAT",
    "VERSION",
    "FootprintsError",
    "Footprint",
    "ImportedModule",
    "Imports",
    "Changes",
    "Selection",
    "recording",
    "project_files",
    "digest",
    "load",
    "load_imports",
    "save",
    "update",
    "affected",
]

#: The format tag of a footprints file.
FORMAT = "minigun-footprints"

#: The version of the format this module writes.
VERSION = 2

#: The versions of the format this module reads: version 1 has no
#: record of imports.
_READ_VERSIONS = frozenset({1, 2})

_NOTE = (
    "The project files each property ran, recorded by minigun to select "
    "the properties that changes reach. Local to this checkout; keep it "
    "out of version control."
)

_TOP_KEYS = frozenset({"format", "version", "note", "footprints", "imports"})
_KEYS = frozenset({"property", "module", "digest", "files"})
_IMPORTS_KEYS = frozenset({"modules", "files", "computes", "graph"})
_MODULE_KEYS = frozenset({"file", "properties"})
_FILE_KEYS = frozenset({"content", "skeleton"})

#: The directories under the project root whose files are never kept:
#: virtual environments and minigun's fixtures.
_SKIPPED = frozenset({".venv", "venv", ".minigun"})


class FootprintsError(Exception):
    """A footprints file cannot be read."""


###############################################################################
# Recording
###############################################################################
def _free_tool(name: str) -> int:
    """Take a free ``sys.monitoring`` tool.

    :raises RuntimeError: When every tool is in use.
    """
    monitoring = sys.monitoring
    for tool in range(6):
        if monitoring.get_tool(tool) is None:
            monitoring.use_tool_id(tool, name)
            return tool
    raise RuntimeError(
        "Every sys.monitoring tool is in use; footprints cannot be recorded"
    )


@contextmanager
def recording() -> Iterator[set[str]]:
    """Record the file of all Python code that starts or resumes while
    the context is open, into the set it yields.

    Recordings may be nested; each takes its own monitoring tool.

    :raises RuntimeError: When every ``sys.monitoring`` tool is in use.
    """
    monitoring = sys.monitoring
    tool = _free_tool("minigun footprints")
    files: set[str] = set()
    disable = monitoring.DISABLE

    def _seen(code: CodeType, offset: int) -> object:
        files.add(code.co_filename)
        return disable

    events = monitoring.events.PY_START | monitoring.events.PY_RESUME
    try:
        monitoring.register_callback(tool, monitoring.events.PY_START, _seen)
        monitoring.register_callback(tool, monitoring.events.PY_RESUME, _seen)
        # Locations disabled by an earlier recording would stay silent.
        monitoring.restart_events()
        monitoring.set_events(tool, events)
        yield files
    finally:
        monitoring.set_events(tool, 0)
        monitoring.register_callback(tool, monitoring.events.PY_START, None)
        monitoring.register_callback(tool, monitoring.events.PY_RESUME, None)
        monitoring.free_tool_id(tool)


@contextmanager
def computing() -> Iterator[dict[str, set[str]]]:
    """Record, for the file of each Python function that runs while the
    context is open, the files of the modules being imported when it ran:
    the modules whose module-level values it may have computed. Yields
    the mapping it fills, by file name.

    Every call is seen, not only the first, since a function may run as
    several modules are imported; meant for importing test modules. A
    call outside any import, under the program's ``__main__`` module, is
    not recorded, nor are functions of the interpreter's own directories
    (the standard library and installed packages) or without a file,
    which ``project_files`` leaves out.

    :raises RuntimeError: When every ``sys.monitoring`` tool is in use.
    """
    monitoring = sys.monitoring
    tool = _free_tool("minigun import-time functions")
    found: dict[str, set[str]] = {}
    disable = monitoring.DISABLE
    # File names as imported, which may not be resolved.
    prefixes = {sys.prefix, sys.base_prefix, sys.exec_prefix}
    prefixes.update(map(str, _skipped_prefixes()))
    skipped = tuple(os.path.join(prefix, "") for prefix in prefixes)

    def _seen(code: CodeType, offset: int) -> object:
        filename = code.co_filename
        if filename.startswith("<") or filename.startswith(skipped):
            # Never a project file: seen once, not walked on every call.
            return disable
        if not code.co_flags & inspect.CO_NEWLOCALS:
            return None  # A module or class body, not a function.
        # Frame 0 is this callback and frame 1 the function; the search
        # starts at its caller, which a thread's first function lacks
        # (sys._getframe(2) would raise there, killing the thread).
        frame: FrameType | None = sys._getframe(1).f_back
        while frame is not None and frame.f_code.co_name != "<module>":
            frame = frame.f_back
        # Outside an import the nearest module is the program's own.
        if frame is not None and frame.f_globals.get("__name__") != "__main__":
            found.setdefault(code.co_filename, set()).add(
                frame.f_code.co_filename
            )
        return None

    try:
        monitoring.register_callback(tool, monitoring.events.PY_START, _seen)
        # Locations disabled by an earlier tool would stay silent.
        monitoring.restart_events()
        monitoring.set_events(tool, monitoring.events.PY_START)
        yield found
    finally:
        monitoring.set_events(tool, 0)
        monitoring.register_callback(tool, monitoring.events.PY_START, None)
        monitoring.free_tool_id(tool)


def _skipped_prefixes() -> list[Path]:
    prefixes = {sys.prefix, sys.base_prefix, sys.exec_prefix}
    return [Path(prefix).resolve() for prefix in prefixes]


def project_files(root: Path, filenames: Iterable[str]) -> tuple[str, ...]:
    """The existing files under a project root among recorded file names,
    as sorted POSIX paths relative to the root.

    Files of the interpreter's own directories (the standard library and
    installed packages), of virtual environments and fixture directories
    under the root, and names that are not files, are left out.
    """
    root = root.resolve()
    skipped = _skipped_prefixes()
    kept: set[str] = set()
    for filename in filenames:
        if filename.startswith("<"):
            continue
        # A relative file name is relative to the current directory.
        path = Path(filename).resolve()
        if not path.is_relative_to(root) or not path.is_file():
            continue
        if any(path.is_relative_to(prefix) for prefix in skipped):
            continue
        relative = path.relative_to(root)
        if relative.parts[0] in _SKIPPED:
            continue
        kept.add(relative.as_posix())
    return tuple(sorted(kept))


def _content(root: Path, file: str) -> str:
    try:
        return hashlib.sha256((root / file).read_bytes()).hexdigest()
    except OSError:
        return "missing"


def digest(
    root: Path, files: Iterable[str], contents: dict[str, str] | None = None
) -> str:
    """A digest of the contents of files relative to a root, which
    changes when any of them changes, appears or disappears.

    :param contents: Hashes of file contents already read, by file, which
        it adds to; for digests of many sets of files.
    """
    known = {} if contents is None else contents
    total = hashlib.sha256()
    for file in sorted(set(files)):
        if file not in known:
            known[file] = _content(root, file)
        total.update(f"{file}\x1f{known[file]}\x1e".encode())
    return total.hexdigest()


###############################################################################
# Files
###############################################################################
@dataclass(frozen=True)
class Footprint:
    """The files a property ran when recorded.

    :param module: The test module defining the property.
    :param files: The files, as sorted POSIX paths relative to the
        project root.
    :param digest: The ``digest`` of the files when recorded.
    """

    module: str
    files: tuple[str, ...]
    digest: str


@dataclass(frozen=True)
class ImportedModule:
    """A test module as recorded when every test module was imported.

    :param file: Its file, as a POSIX path relative to the project root.
    :param properties: The descriptions of the properties it defined.
    """

    file: str
    properties: tuple[str, ...]


@dataclass(frozen=True)
class Imports:
    """What importing every test module ran, recorded so that a later
    run selecting by changes can import only the test modules the changes
    may reach (``minigun.changes.plan_imports``).

    Files are POSIX paths relative to the project root.

    :param modules: Every test module imported, by name.
    :param files: For every file whose code ran during the imports, its
        content digest and the digest of its code outside function bodies
        (``minigun.changes.skeleton_digest``; None when it has none).
    :param computes: For a file whose functions ran while modules were
        imported, the files of those modules (``computing``).
    :param graph: The files each project file imports
        (``minigun.changes.import_graph``).
    """

    modules: Mapping[str, ImportedModule]
    files: Mapping[str, tuple[str, str | None]]
    computes: Mapping[str, frozenset[str]]
    graph: Mapping[str, frozenset[str]]


def _footprint(path: Path, index: int, entry: Any) -> tuple[str, Footprint]:
    def _bad(why: str) -> FootprintsError:
        return FootprintsError(
            f"Entry {index} of the footprints file {path} {why}"
        )

    if not isinstance(entry, dict) or set(entry) != _KEYS:
        raise _bad(
            f"must be an object with the keys {', '.join(sorted(_KEYS))}"
        )
    desc, module = entry["property"], entry["module"]
    files, contents = entry["files"], entry["digest"]
    if not isinstance(desc, str) or not isinstance(module, str):
        raise _bad(
            "names its property or module with something other than a string"
        )
    if not isinstance(contents, str):
        raise _bad("has a digest that is not a string")
    if not isinstance(files, list) or not all(
        isinstance(file, str) for file in files
    ):
        raise _bad("has files that are not a list of strings")
    return desc, Footprint(module, tuple(sorted(set(files))), contents)


def _strings(value: Any) -> bool:
    return isinstance(value, list) and all(isinstance(v, str) for v in value)


def _imports(path: Path, data: Any) -> Imports:
    def _bad(why: str) -> FootprintsError:
        return FootprintsError(
            f"The record of imports in the footprints file {path} {why}"
        )

    if not isinstance(data, dict) or set(data) != _IMPORTS_KEYS:
        raise _bad(
            "must be an object with the keys "
            + ", ".join(sorted(_IMPORTS_KEYS))
        )
    modules, files = data["modules"], data["files"]
    computes, graph = data["computes"], data["graph"]
    if not isinstance(modules, dict) or not all(
        isinstance(module, dict)
        and set(module) == _MODULE_KEYS
        and isinstance(module["file"], str)
        and _strings(module["properties"])
        for module in modules.values()
    ):
        raise _bad(
            "has modules that are not objects with a file and a list of "
            "properties"
        )
    if not isinstance(files, dict) or not all(
        isinstance(state, dict)
        and set(state) == _FILE_KEYS
        and isinstance(state["content"], str)
        and (state["skeleton"] is None or isinstance(state["skeleton"], str))
        for state in files.values()
    ):
        raise _bad(
            "has files that are not objects with a content digest and a "
            "skeleton digest or null"
        )
    for name, mapping in (("computes", computes), ("graph", graph)):
        if not isinstance(mapping, dict) or not all(
            _strings(value) for value in mapping.values()
        ):
            raise _bad(f'has a "{name}" that does not map files to files')
    return Imports(
        {
            name: ImportedModule(module["file"], tuple(module["properties"]))
            for name, module in modules.items()
        },
        {
            file: (state["content"], state["skeleton"])
            for file, state in files.items()
        },
        {file: frozenset(found) for file, found in computes.items()},
        {file: frozenset(found) for file, found in graph.items()},
    )


def _read(path: Path) -> tuple[dict[str, Footprint], Imports | None]:
    if not path.exists():
        return {}, None
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as error:
        raise FootprintsError(
            f"Cannot read the footprints file {path}: {error}"
        ) from error
    if not isinstance(data, dict) or data.get("format") != FORMAT:
        raise FootprintsError(
            f'{path} is not a footprints file: its "format" is not "{FORMAT}"'
        )
    unknown = sorted(set(data) - _TOP_KEYS)
    if unknown:
        raise FootprintsError(
            f"The footprints file {path} has unknown keys: {', '.join(unknown)}"
        )
    if data.get("version") not in _READ_VERSIONS:
        raise FootprintsError(
            f"The footprints file {path} has version "
            f"{data.get('version')!r}; this version of minigun reads "
            f"versions {', '.join(map(str, sorted(_READ_VERSIONS)))}; "
            "remove the file to record it again"
        )
    entries = data.get("footprints")
    if not isinstance(entries, list):
        raise FootprintsError(
            f'The footprints file {path} has no list of "footprints"'
        )
    footprints: dict[str, Footprint] = {}
    for index, entry in enumerate(entries):
        desc, footprint = _footprint(path, index, entry)
        if desc in footprints:
            raise FootprintsError(
                f'The footprints file {path} records "{desc}" more than once'
            )
        footprints[desc] = footprint
    imports = data.get("imports")
    if imports is not None and data["version"] == 1:
        raise FootprintsError(
            f"The footprints file {path} has version 1, which records no "
            "imports, but holds a record of imports"
        )
    return footprints, None if imports is None else _imports(path, imports)


def load(path: Path) -> dict[str, Footprint]:
    """The footprints recorded in a file by property description; none
    when the file does not exist.

    :raises FootprintsError: When the file cannot be read or is not a
        footprints file of a version this module reads.
    """
    return _read(path)[0]


def load_imports(path: Path) -> Imports | None:
    """The record of imports in a footprints file; None when the file
    does not exist or holds none.

    :raises FootprintsError: When the file cannot be read or is not a
        footprints file of a version this module reads.
    """
    return _read(path)[1]


def save(
    path: Path,
    footprints: Mapping[str, Footprint],
    imports: Imports | None = None,
) -> None:
    """Write footprints, and a record of imports when given, to a file
    whole, creating its directory."""
    data: dict[str, Any] = {
        "format": FORMAT,
        "version": VERSION,
        "note": _NOTE,
        "footprints": [
            {
                "property": desc,
                "module": footprint.module,
                "digest": footprint.digest,
                "files": list(footprint.files),
            }
            for desc, footprint in sorted(footprints.items())
        ],
    }
    if imports is not None:
        data["imports"] = {
            "modules": {
                name: {
                    "file": module.file,
                    "properties": list(module.properties),
                }
                for name, module in sorted(imports.modules.items())
            },
            "files": {
                file: {"content": content, "skeleton": skeleton}
                for file, (content, skeleton) in sorted(imports.files.items())
            },
            "computes": {
                file: sorted(found)
                for file, found in sorted(imports.computes.items())
            },
            "graph": {
                file: sorted(found)
                for file, found in sorted(imports.graph.items())
            },
        }
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(path.name + ".tmp")
    temporary.write_text(json.dumps(data, indent=1) + "\n", encoding="utf-8")
    os.replace(temporary, path)


def update(
    footprints: Mapping[str, Footprint],
    root: Path,
    recorded: Mapping[str, tuple[str, Iterable[str]]],
    properties: Mapping[str, Iterable[str]],
) -> dict[str, Footprint]:
    """The footprints after a run.

    A property the run evaluated gets the files it ran; when its earlier
    footprint is still current (no file of it changed), the two are
    merged, since one run of a property may not reach every file another
    does. Footprints of properties a module of the run no longer defines
    are dropped; those of modules the run did not load are kept.

    :param footprints: The footprints before the run.
    :param root: The project root.
    :param recorded: The module and recorded file names of each property
        the run evaluated, by description.
    :param properties: The descriptions of every property of each module
        the run loaded, selected or not, by module.
    """
    defined = {module: set(descs) for module, descs in properties.items()}
    kept = {
        desc: footprint
        for desc, footprint in footprints.items()
        if footprint.module not in defined or desc in defined[footprint.module]
    }
    contents: dict[str, str] = {}
    for desc, (module, filenames) in recorded.items():
        files = set(project_files(root, filenames))
        earlier = kept.get(desc)
        if (
            earlier is not None
            and earlier.module == module
            and digest(root, earlier.files, contents) == earlier.digest
        ):
            files.update(
                file for file in earlier.files if (root / file).is_file()
            )
        kept[desc] = Footprint(
            module, tuple(sorted(files)), digest(root, files, contents)
        )
    return kept


###############################################################################
# Selection
###############################################################################
@dataclass(frozen=True)
class Changes:
    """Files that changed, as POSIX paths relative to the project root.

    :param files: Every changed file, added and removed ones included.
    :param module_level: The changed files whose code outside function
        bodies changed, or may have: these also reach the properties
        whose footprints import them.
    :param source: Where the changes come from, for reports, such as
        ``"since main"``.
    :param computes: For a changed file whose functions ran while modules
        were imported, the files of those modules: their module-level
        values may have changed with it, so the change also reaches the
        properties whose footprints hold or import them.
    """

    files: frozenset[str]
    module_level: frozenset[str]
    source: str
    computes: Mapping[str, frozenset[str]] = field(default_factory=dict)

    def __post_init__(self) -> None:
        if not self.module_level <= self.files:
            raise ValueError("Module-level changes must be changed files")
        if not set(self.computes) <= self.files:
            raise ValueError("Only changed files compute module values")

    def reach(
        self, importers: Callable[[str], frozenset[str]]
    ) -> dict[str, frozenset[str]]:
        """The files each changed file reaches: itself, the files
        importing it when it changed outside function bodies, and the
        modules it computes values of with the files importing them.

        :param importers: The files importing a file, directly or not,
            itself included.
        """
        reached: dict[str, frozenset[str]] = {}
        for file in self.files:
            files = {file}
            if file in self.module_level:
                files |= importers(file)
            for module in self.computes.get(file, ()):
                files |= importers(module) | {module}
            reached[file] = frozenset(files)
        return reached


@dataclass(frozen=True)
class Selection:
    """The properties a set of changes reaches.

    :param selected: Their descriptions.
    :param unrecorded: The selected properties without a footprint.
    :param stale: The selected properties whose recorded files changed
        since they were recorded.
    :param unattributed: The changed files that reach no property.
    """

    selected: frozenset[str]
    unrecorded: frozenset[str]
    stale: frozenset[str]
    unattributed: tuple[str, ...]


def affected(
    footprints: Mapping[str, Footprint],
    root: Path,
    changes: Changes,
    descs: Iterable[str],
    importers: Callable[[str], frozenset[str]],
) -> Selection:
    """The properties among ``descs`` that changes reach.

    A property is reached when it has no footprint, when a file of its
    footprint changed since it was recorded, or when its footprint holds
    a file a change reaches (``Changes.reach``).

    :param importers: The files importing a file, directly or not, itself
        included.
    """
    reaching = changes.reach(importers)
    selected: set[str] = set()
    unrecorded: set[str] = set()
    stale: set[str] = set()
    contents: dict[str, str] = {}
    for desc in descs:
        footprint = footprints.get(desc)
        if footprint is None:
            unrecorded.add(desc)
        elif digest(root, footprint.files, contents) != footprint.digest:
            stale.add(desc)
        elif any(
            not reach.isdisjoint(footprint.files) for reach in reaching.values()
        ):
            selected.add(desc)
    attributed = {
        file
        for file, reach in reaching.items()
        if any(
            not reach.isdisjoint(footprint.files)
            for footprint in footprints.values()
        )
    }
    return Selection(
        frozenset(selected | unrecorded | stale),
        frozenset(unrecorded),
        frozenset(stale),
        tuple(sorted(changes.files - attributed)),
    )
