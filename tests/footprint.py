"""Properties of footprints: recording, files and selection."""

import contextlib
import importlib.util
import json
import secrets
import sys
from pathlib import Path
from types import ModuleType
from typing import Any

import minigun.canonical as cn
import minigun.fixture as f
import minigun.footprint as fp
import minigun.generate as g
import minigun.specify as sp
from minigun import check
from minigun.specify import conj, context, prop
from tests._support import Program, interpret, programs

###############################################################################
# Recording
###############################################################################


def _module(directory: Path, name: str, source: str) -> ModuleType:
    """Import a module from source written in a directory, under a name
    no other module has."""
    path = directory / f"{name}.py"
    path.write_text(source)
    qualified = f"footprint_probe_{secrets.token_hex(8)}_{name}"
    module_spec = importlib.util.spec_from_file_location(qualified, path)
    assert module_spec is not None and module_spec.loader is not None
    module = importlib.util.module_from_spec(module_spec)
    sys.modules[qualified] = module
    module_spec.loader.exec_module(module)
    return module


_SOURCE = (
    "def value():\n    return 1\ndef values():\n    yield 1\n    yield 2\n"
)


@context(g.bounded_lists(1, 5, g.bools()))
@prop("a recording holds exactly the files whose functions ran in it")
def _records_called(called: list[bool]) -> bool:
    directory = f.temporary_path()
    modules = [_module(directory, f"m{i}", _SOURCE) for i in range(len(called))]
    # A generator started before the recording is seen when it resumes.
    started = [module.values() for module in modules]
    for generator in started:
        next(generator)
    files = {str(Path(module.__file__ or "")) for module in modules}
    expected = {
        str(Path(module.__file__ or ""))
        for module, call in zip(modules, called, strict=True)
        if call
    }
    recordings = []
    for _ in range(2):
        # Each recording sees the functions again, also ones an earlier
        # recording already saw.
        with fp.recording() as seen:
            for module, generator, call in zip(
                modules, started, called, strict=True
            ):
                if call:
                    module.value()
                    next(generator, None)
        recordings.append(seen & files)
    return all(recording == expected for recording in recordings)


@prop("nested recordings both see the functions that run in the inner one")
def _nested(seed: int) -> bool:
    module = _module(f.temporary_path(), "nested", _SOURCE)
    file = module.__file__
    with fp.recording() as outer:
        with fp.recording() as inner:
            module.value()
    return file in inner and file in outer


@prop("recordings take free monitoring tools and fail when none is left")
def _tools(seed: int) -> bool:
    module = _module(f.temporary_path(), "tools", _SOURCE)
    taken = 0
    with contextlib.ExitStack() as stack:
        try:
            for _ in range(7):
                stack.enter_context(fp.recording())
                taken += 1
        except RuntimeError:
            pass
        else:
            return False
    # Every tool is free again once the recordings end.
    with fp.recording() as seen:
        module.value()
    return 1 <= taken <= 6 and module.__file__ in seen


@prop("functions that run while a module is imported are attributed to it")
def _computing(seed: int) -> bool:
    directory = f.temporary_path()
    helper = _module(directory, "helper", _SOURCE)
    name = f"footprint_probe_helper_{secrets.token_hex(8)}"
    sys.modules[name] = helper
    with fp.computing() as computed:
        user = _module(
            directory,
            "user",
            f"import json\nimport {name}\nVALUE = {name}.value()\n"
            "TEXT = json.dumps(VALUE)\n",
        )
        # Outside an import nothing is attributed.
        helper.values().__next__()
    helper_file = helper.__file__ or ""
    # The standard library is never a project file.
    return (
        computed.get(helper_file) == {user.__file__}
        and json.__file__ not in computed
        and all(helper_file not in modules for modules in computed.values())
    )


_THREADS_SOURCE = """\
import _thread
import subprocess
import sys
import threading

# A thread's first function has only the monitoring callback below it.
started = threading.Event()
_thread.start_new_thread(started.set, ())
STARTED = started.wait(30)
JOINED = False
OUTPUT = None
if STARTED:  # Otherwise Thread.start and pipe readers would wait forever.
    thread = threading.Thread(target=lambda: None)
    thread.start()
    thread.join(30)
    JOINED = not thread.is_alive()
    # Reads the pipes in threads on Windows.
    OUTPUT = subprocess.run(
        [sys.executable, "-c", "print('x')"],
        capture_output=True,
        text=True,
        timeout=60,
    ).stdout
"""


@prop(
    "threads started while computing run, piped subprocesses finish", attempts=3
)
def _computing_threads(seed: int) -> bool:
    directory = f.temporary_path()
    with fp.computing():
        module = _module(directory, f"threads{seed & 0xFFFF}", _THREADS_SOURCE)
    return module.STARTED and module.JOINED and module.OUTPUT.strip() == "x"


@context(programs(), g.int_range(0, 40), g.ints(), g.bools())
@prop("recording what a property runs changes nothing it finds")
def _neutral(program: Program, bound: int, seed: int, negated: bool) -> bool:
    @context(interpret(program))
    @prop("probe")
    def _law(value: Any) -> bool:
        return len(cn.text(value)) <= bound

    resolved = sp.resolve(_law)

    def _seen(outcome: sp.Outcome) -> tuple[Any, ...]:
        example = outcome.counter_example
        return (
            outcome.holds,
            outcome.attempts,
            outcome.discards,
            None if example is None else cn.text(example.args),
            None if example is None else example.attempt,
        )

    plain = sp.evaluate_property(seed, resolved, negated, sp.Allowance(30))
    recorded = sp.evaluate_property(
        seed, resolved, negated, sp.Allowance(30), record=True
    )
    # The law's own file is recorded, and nothing without recording.
    return (
        _seen(plain) == _seen(recorded)
        and plain.files == frozenset()
        and __file__ in recorded.files
    )


###############################################################################
# Files and digests
###############################################################################

_NAMES = ["a.py", "b.py", "pkg/c.py", ".venv/d.py", ".minigun/e.py"]


@context(g.subset_of(set(_NAMES)), g.subset_of(set(_NAMES)))
@prop("project files are the existing files under the root, not skipped")
def _project_files(existing: set[str], named: set[str]) -> bool:
    root = f.temporary_path()
    for name in existing:
        (root / name).parent.mkdir(parents=True, exist_ok=True)
        (root / name).write_text("")
    outside = f.temporary_path() / "outside.py"
    outside.write_text("")
    names = [str(root / name) for name in sorted(named)]
    names += ["<string>", str(outside), *sorted(named)]
    expected = {
        name
        for name in named & existing
        if not name.startswith((".venv/", ".minigun/"))
    }
    files = fp.project_files(root, names)
    return files == tuple(sorted(expected))


@context(
    g.bounded_dicts(1, 4, g.one_of(["a.py", "b.py", "c/d.py"]), g.strings()),
    g.one_of(["a.py", "b.py", "c/d.py"]),
    g.strings(),
)
@prop("a digest changes exactly when a file's content changes")
def _digest(contents: dict[str, str], file: str, new: str) -> bool:
    root = f.temporary_path()
    for name, content in contents.items():
        (root / name).parent.mkdir(parents=True, exist_ok=True)
        (root / name).write_bytes(content.encode())
    before = fp.digest(root, contents)
    cached: dict[str, str] = {}
    same = fp.digest(root, contents, cached) == before
    target = root / file
    # Bytes, not text: reading text translates newlines, so a file
    # holding "\r" would read as "\n" and seem to change when rewritten.
    old = target.read_bytes() if target.exists() else None
    if new.encode() == old:
        return same and fp.digest(root, contents, {}) == before
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(new.encode())
    after = fp.digest(root, contents, {})
    changed = file in contents
    # A cached content is what the digest uses, read or not.
    return (
        same
        and (after != before) == changed
        and (fp.digest(root, contents, cached) == before)
    )


###############################################################################
# Files of footprints
###############################################################################


def _footprints() -> g.Generator[dict[str, fp.Footprint]]:
    return g.bounded_dicts(
        0,
        4,
        g.strings(),
        g.map(
            lambda module, files, digest: fp.Footprint(
                module, tuple(sorted(files)), digest
            ),
            g.one_of(["m", "n"]),
            g.bounded_sets(0, 3, g.one_of(["a.py", "b.py", "é/c.py"])),
            g.words(),
        ),
    )


_NAMES = ["a.py", "b.py", "é/c.py"]


def _imports() -> g.Generator[fp.Imports | None]:
    files = g.bounded_sets(0, 3, g.one_of(_NAMES))
    return g.optional(
        g.map(
            lambda modules, states, computes, graph: fp.Imports(
                modules,
                states,
                {file: frozenset(found) for file, found in computes.items()},
                {file: frozenset(found) for file, found in graph.items()},
            ),
            g.bounded_dicts(
                0,
                2,
                g.one_of(["m", "n"]),
                g.map(
                    lambda file, descs: fp.ImportedModule(file, tuple(descs)),
                    g.one_of(_NAMES),
                    g.bounded_lists(0, 2, g.strings()),
                ),
            ),
            g.bounded_dicts(
                0,
                3,
                g.one_of(_NAMES),
                g.tuples(g.words(), g.optional(g.words())),
            ),
            g.bounded_dicts(0, 3, g.one_of(_NAMES), files),
            g.bounded_dicts(0, 3, g.one_of(_NAMES), files),
        )
    )


@context(_footprints(), _imports())
@prop("a footprints file reads back what was written")
def _round_trip(
    footprints: dict[str, fp.Footprint], imports: fp.Imports | None
) -> bool:
    path = f.temporary_path() / "two" / "levels" / "footprints.json"
    fp.save(path, footprints, imports)
    missing = f.temporary_path() / "none.json"
    # Version 1 recorded no imports.
    old = f.temporary_path() / "old.json"
    data = json.loads(path.read_text())
    data.pop("imports", None)
    old.write_text(json.dumps({**data, "version": 1}))
    return (
        fp.load(path) == footprints
        and fp.load_imports(path) == imports
        and fp.load(missing) == {}
        and fp.load_imports(missing) is None
        and fp.load(old) == footprints
        and fp.load_imports(old) is None
    )


_ENTRY = {"property": "p", "module": "m", "digest": "d", "files": ["a.py"]}
_IMPORTS: dict[str, Any] = {
    "modules": {"m": {"file": "m.py", "properties": ["p"]}},
    "files": {"a.py": {"content": "c", "skeleton": None}},
    "computes": {"a.py": ["m.py"]},
    "graph": {"m.py": ["a.py"]},
}
_MALFORMED: list[object] = [
    "not json",
    [],
    {"format": "other", "version": 1, "footprints": []},
    {"format": fp.FORMAT, "version": 3, "footprints": []},
    {"format": fp.FORMAT, "version": 1, "footprints": [], "imports": _IMPORTS},
    *(
        {"format": fp.FORMAT, "version": 2, "footprints": [], "imports": bad}
        for bad in [
            [],
            {**_IMPORTS, "extra": {}},
            {key: value for key, value in _IMPORTS.items() if key != "graph"},
            {**_IMPORTS, "modules": {"m": {"file": "a.py"}}},
            {**_IMPORTS, "modules": {"m": {"file": 1, "properties": []}}},
            {**_IMPORTS, "modules": {"m": {"file": "a.py", "properties": [1]}}},
            {**_IMPORTS, "files": {"a.py": {"content": "c"}}},
            {**_IMPORTS, "files": {"a.py": {"content": 1, "skeleton": None}}},
            {**_IMPORTS, "files": {"a.py": {"content": "c", "skeleton": 1}}},
            {**_IMPORTS, "computes": {"a.py": "b.py"}},
            {**_IMPORTS, "graph": []},
        ]
    ),
    {"format": fp.FORMAT, "version": 1},
    {"format": fp.FORMAT, "version": 1, "footprints": [], "extra": 1},
    {"format": fp.FORMAT, "version": 1, "footprints": [{"property": "p"}]},
    {"format": fp.FORMAT, "version": 1, "footprints": [_ENTRY, _ENTRY]},
    {
        "format": fp.FORMAT,
        "version": 1,
        "footprints": [{**_ENTRY, "files": "a.py"}],
    },
    {
        "format": fp.FORMAT,
        "version": 1,
        "footprints": [{**_ENTRY, "digest": 1}],
    },
    {
        "format": fp.FORMAT,
        "version": 1,
        "footprints": [{**_ENTRY, "property": 1}],
    },
    {
        "format": fp.FORMAT,
        "version": 1,
        "footprints": [{**_ENTRY, "module": 1}],
    },
]


# Every malformed file is checked on every attempt: each is one case of a
# small list.
@prop("a malformed footprints file is an error")
def _malformed(seed: int) -> bool:
    for content in _MALFORMED:
        path = f.temporary_path() / "footprints.json"
        path.write_text(
            content if isinstance(content, str) else json.dumps(content)
        )
        try:
            fp.load(path)
        except fp.FootprintsError:
            continue
        return False
    return True


_FILES = ["a.py", "b.py", "c.py"]


@context(
    g.bounded_dicts(
        0,
        4,
        g.one_of(["p", "q", "r", "s"]),
        g.tuples(g.one_of(["m", "n"]), g.subset_of(set(_FILES)), g.bools()),
    ),
    g.bounded_dicts(
        0,
        3,
        g.one_of(["p", "q", "r", "s"]),
        g.tuples(g.one_of(["m", "n"]), g.subset_of(set(_FILES))),
    ),
    g.bounded_dicts(
        0, 2, g.one_of(["m", "n"]), g.subset_of({"p", "q", "r", "s"})
    ),
)
@prop("an update records each evaluated property and keeps or drops others")
def _update(
    earlier: dict[str, tuple[str, set[str], bool]],
    recorded: dict[str, tuple[str, set[str]]],
    properties: dict[str, set[str]],
) -> bool:
    root = f.temporary_path()
    for file in _FILES:
        (root / file).write_text(file)
    # A run defines every property it evaluates, in the module evaluated.
    properties = {module: set(descs) for module, descs in properties.items()}
    for desc, (module, _) in recorded.items():
        properties.setdefault(module, set()).add(desc)
    footprints = {
        desc: fp.Footprint(
            module,
            tuple(sorted(files)),
            fp.digest(root, files) if current else "outdated",
        )
        for desc, (module, files, current) in earlier.items()
    }
    updated = fp.update(
        footprints,
        root,
        {
            desc: (module, [str(root / file) for file in files])
            for desc, (module, files) in recorded.items()
        },
        properties,
    )
    for desc, footprint in footprints.items():
        if desc in recorded:
            continue
        dropped = (
            footprint.module in properties
            and desc not in properties[footprint.module]
        )
        if (desc in updated) == dropped:
            return False
        if not dropped and updated[desc] != footprint:
            return False
    for desc, (module, files) in recorded.items():
        expected = set(files)
        before = footprints.get(desc)
        if (
            before is not None
            and before.module == module
            and before.digest != "outdated"
        ):
            expected |= set(before.files)
        footprint = updated[desc]
        if footprint != fp.Footprint(
            module, tuple(sorted(expected)), fp.digest(root, expected)
        ):
            return False
    return True


###############################################################################
# Selection
###############################################################################


@context(
    g.bounded_dicts(
        0,
        5,
        g.one_of(["p", "q", "r", "s", "t"]),
        g.tuples(g.subset_of(set(_FILES)), g.bools()),
    ),
    g.subset_of(set(_FILES) | {"README.md"}),
    g.subset_of(set(_FILES)),
    g.bounded_dicts(0, 3, g.one_of(_FILES), g.subset_of(set(_FILES))),
    g.bounded_dicts(0, 2, g.one_of(_FILES), g.subset_of(set(_FILES))),
)
@prop("changes select the unrecorded, the outdated and the reached")
def _affected(
    recorded: dict[str, tuple[set[str], bool]],
    changed: set[str],
    module_level: set[str],
    importing: dict[str, set[str]],
    computes: dict[str, set[str]],
) -> bool:
    root = f.temporary_path()
    for file in _FILES:
        (root / file).write_text(file)
    footprints = {
        desc: fp.Footprint(
            "m",
            tuple(sorted(files)),
            fp.digest(root, files) if current else "outdated",
        )
        for desc, (files, current) in recorded.items()
    }
    changes = fp.Changes(
        frozenset(changed),
        frozenset(module_level & changed),
        "test",
        {
            file: frozenset(modules)
            for file, modules in computes.items()
            if file in changed
        },
    )

    def _importers(file: str) -> frozenset[str]:
        return frozenset(importing.get(file, set()) | {file})

    descs = ["p", "q", "r", "s", "t"]
    selection = fp.affected(footprints, root, changes, descs, _importers)
    reach = {
        file: {file}
        | (_importers(file) if file in changes.module_level else set())
        | {
            reached
            for module in changes.computes.get(file, ())
            for reached in _importers(module)
        }
        for file in changed
    }
    expected_unrecorded = {d for d in descs if d not in footprints}
    expected_stale = {d for d, (_, current) in recorded.items() if not current}
    expected = expected_unrecorded | expected_stale
    expected |= {
        d
        for d, (files, _) in recorded.items()
        if any(files & reached for reached in reach.values())
    }
    unattributed = {
        file
        for file, reached in reach.items()
        if not any(reached & files for files, _ in recorded.values())
    }
    return (
        selection.selected == expected
        and selection.unrecorded == expected_unrecorded
        and selection.stale == expected_stale
        and set(selection.unattributed) == unattributed
    )


@context(
    g.subset_of({"a.py", "b.py"}),
    g.subset_of({"a.py", "b.py", "c.py"}),
    g.subset_of({"a.py", "b.py", "c.py"}),
)
@prop("changes reject module-level or computing files that did not change")
def _changes_checked(
    files: set[str], module_level: set[str], computing: set[str]
) -> bool:
    valid = module_level <= files and computing <= files
    try:
        fp.Changes(
            frozenset(files),
            frozenset(module_level),
            "test",
            {file: frozenset({"m.py"}) for file in computing},
        )
    except ValueError:
        return not valid
    return valid


spec = conj(
    _neutral,
    _changes_checked,
    _records_called,
    _nested,
    _tools,
    _computing,
    _computing_threads,
    _project_files,
    _digest,
    _round_trip,
    _malformed,
    _update,
    _affected,
)

if __name__ == "__main__":
    check(spec)
