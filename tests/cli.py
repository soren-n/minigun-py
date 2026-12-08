"""Properties of test discovery and the command line."""

import contextlib
import io
import json
import os
import shlex
import subprocess
import sys
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import minigun
import minigun.cli as cli
import minigun.fixture as f
import minigun.generate as g
import minigun.regressions as rg
import minigun.specify as sp
from minigun import assume, canonical, check
from minigun.orchestrator import OutputMode
from minigun.specify import conj, context, prop, resolve_all
from tests._support import git

_SOURCES: dict[str, str] = {
    "valid": (
        "from minigun.specify import prop, conj\n"
        "@prop('holds')\n"
        "def _p(x: int) -> bool:\n"
        "    return True\n"
        "spec = conj(_p)\n"
    ),
    "syntax_error": "def (\n",
    "import_error": "import no_such_module_anywhere\n",
    "retired": "def test():\n    return True\n",
    "no_spec": "value = 1\n",
    "wrong_spec": "spec = 42\n",
    "forward_ref": (
        "from dataclasses import dataclass\n"
        "from minigun.specify import prop, conj\n"
        "@dataclass(frozen=True)\n"
        "class Node:\n"
        "    child: 'Node | None'\n"
        "@prop('holds')\n"
        "def _p(x: int) -> bool:\n"
        "    return True\n"
        "spec = conj(_p)\n"
    ),
}

_VALID = {"valid", "forward_ref"}
_BROKEN = {"syntax_error", "import_error", "retired", "wrong_spec"}


@contextlib.contextmanager
def _captured(buffer: io.StringIO) -> Iterator[None]:
    """Capture stdout in a buffer and discard stderr, where nested runs
    announce their counterexamples."""
    with (
        contextlib.redirect_stdout(buffer),
        contextlib.redirect_stderr(io.StringIO()),
    ):
        yield


def _write(kinds: list[str]) -> Path:
    directory = f.temporary_path()
    for index, kind in enumerate(kinds):
        (directory / f"m{index}_{kind}.py").write_text(_SOURCES[kind])
    (directory / "_private.py").write_text("def (\n")
    return directory


@context(g.bounded_lists(0, 6, g.one_of(list(_SOURCES))))
@prop("discovery classifies every module correctly")
def _discovery(kinds: list[str]) -> bool:
    specs, broken = cli.discover_test_modules(_write(kinds))
    expected_specs = {f"m{i}_{k}" for i, k in enumerate(kinds) if k in _VALID}
    expected_broken = {f"m{i}_{k}" for i, k in enumerate(kinds) if k in _BROKEN}
    return set(specs) == expected_specs and set(broken) == expected_broken


@prop("a missing test directory is an error")
def _missing_dir(seed: int) -> bool:
    missing = f.ROOT / "no-such-tests"
    try:
        cli.discover_test_modules(missing)
    except NotADirectoryError:
        pass
    else:
        return False
    buffer = io.StringIO()
    with _captured(buffer):
        success = cli.run_tests(0.2, test_dir=missing, output=OutputMode.QUIET)
    return not success and "does not exist" in buffer.getvalue()


@context(g.bounded_lists(1, 3, g.constant("valid")))
@prop("run_tests runs selected modules and rejects unknown names")
def _run_tests(kinds: list[str], seed: int) -> bool:
    directory = _write(kinds)
    buffer = io.StringIO()
    with _captured(buffer):
        success = cli.run_tests(
            0.2,
            test_dir=directory,
            modules=["m0_valid"],
            output=OutputMode.QUIET,
            seed=seed,
        )
        unknown = cli.run_tests(
            0.2,
            test_dir=directory,
            modules=["nope"],
            output=OutputMode.QUIET,
            seed=seed,
        )
    text = buffer.getvalue()
    return (
        success
        and not unknown
        and "Tests: PASS" in text
        and "'nope' not found" in text
    )


def _run_quietly(directory: Path) -> tuple[bool, str]:
    buffer = io.StringIO()
    with _captured(buffer):
        success = cli.run_tests(
            0.2, test_dir=directory, output=OutputMode.QUIET
        )
    return success, buffer.getvalue()


# Each case is forced on every attempt rather than left to the draw: the
# domains are small, and so is their share of a budgeted run.
@context(g.bounded_lists(0, 3, g.one_of(list(_SOURCES))))
@prop("broken modules fail the run before any test executes")
def _broken(kinds: list[str]) -> bool:
    success, text = _run_quietly(_write([*kinds, "syntax_error"]))
    return not success and "failed to load" in text and "Tests:" not in text


@context(g.bounded_lists(0, 3, g.constant("no_spec")))
@prop("a directory without specifications is reported as empty")
def _no_specs(kinds: list[str]) -> bool:
    success, text = _run_quietly(_write(kinds))
    return not success and "No test modules found" in text


@prop("a directory runs again in the same process")
def _rediscovered(seed: int) -> bool:
    directory = _write(["valid"])
    return _run_quietly(directory)[0] and _run_quietly(directory)[0]


@context(g.bounded_lists(0, 3, g.constant("valid")), g.words())
@prop("loading a module the directory does not hold is an error")
def _unknown_name(kinds: list[str], name: str) -> bool:
    directory = _write(kinds)
    assume(not (directory / f"{name}.py").exists())
    try:
        cli.discover_test_modules(directory, [name])
    except ValueError:
        return True
    return False


@context(g.int_range(2, 4))
@prop("a description shared by two modules is an error before anything runs")
def _duplicates(count: int, seed: int) -> bool:
    # Every "valid" module defines a property described "holds".
    directory = _write(["valid"] * count)
    buffer = io.StringIO()
    with _captured(buffer):
        success = cli.run_tests(
            0.2, test_dir=directory, output=OutputMode.QUIET, seed=seed
        )
    text = buffer.getvalue()
    return (
        not success
        and 'Duplicate property description "holds"' in text
        and "Tests:" not in text
    )


def _main(argv: list[str]) -> tuple[int, str]:
    buffer = io.StringIO()
    saved = sys.argv
    sys.argv = ["minigun", *argv]
    try:
        with _captured(buffer):
            cli.main()
    except SystemExit as exit_:
        code = exit_.code if isinstance(exit_.code, int) else 1
    else:
        code = 0
    finally:
        sys.argv = saved
    return code, buffer.getvalue()


@prop("main reports its version and requires a positive budget")
def _main_flags(budget: int) -> bool:
    code, text = _main(["--version"])
    if code != 0 or "Minigun" not in text:
        return False
    code, text = _main([])
    if code != 1 or "--time-budget is required" not in text:
        return False
    if budget <= 0:
        code, text = _main(["-t", str(budget)])
        return code == 1 and "must be positive" in text
    return True


@context(g.bounded_lists(0, 3, g.one_of(list(_SOURCES))))
@prop("listing modules exits non-zero exactly when a module is broken")
def _list(kinds: list[str]) -> bool:
    directory = _write(kinds)
    code, text = _main(["--list-modules", "--test-dir", str(directory)])
    has_broken = any(kind in _BROKEN for kind in kinds)
    has_valid = any(kind in _VALID for kind in kinds)
    return (
        code == (1 if has_broken else 0)
        and ("Broken test modules" in text) == has_broken
        and ("Discovered test modules" in text) == has_valid
    )


@context(g.bounded_lists(1, 5, g.one_of(list(_SOURCES))))
@prop("selected modules load alone, whatever else the directory holds")
def _selected_alone(kinds: list[str], seed: int) -> bool:
    assume(any(kind in _VALID for kind in kinds))
    directory = _write(kinds)
    # One module: every valid source describes its property "holds", and
    # descriptions must be unique across a run.
    selected = [f"m{i}_{k}" for i, k in enumerate(kinds) if k in _VALID][:1]
    buffer = io.StringIO()
    with _captured(buffer):
        success = cli.run_tests(
            0.2,
            test_dir=directory,
            modules=selected,
            output=OutputMode.QUIET,
            seed=seed,
        )
    return success and "failed to load" not in buffer.getvalue()


@prop("selecting a module without a specification is an error")
def _selected_no_spec(seed: int) -> bool:
    directory = _write(["valid", "no_spec"])
    buffer = io.StringIO()
    with _captured(buffer):
        success = cli.run_tests(
            0.2,
            test_dir=directory,
            modules=["m0_valid", "m1_no_spec"],
            output=OutputMode.QUIET,
            seed=seed,
        )
    text = buffer.getvalue()
    return not success and "'m1_no_spec' exports no" in text


def _named_module(desc: str, threshold: int) -> str:
    return (
        "import minigun.generate as g\n"
        "from minigun.specify import context, prop\n"
        "@context(g.int_range(0, 100))\n"
        f"@prop({desc!r})\n"
        "def _p(x: int) -> bool:\n"
        f"    return x < {threshold}\n"
        "spec = _p\n"
    )


def _json_main(argv: list[str]) -> tuple[int, dict[str, Any] | None]:
    code, text = _main(["-o", "json", *argv])
    try:
        return code, json.loads(text)
    except json.JSONDecodeError:
        return code, None


def _tests(data: dict[str, Any] | None) -> dict[str, dict[str, Any]]:
    if data is None:
        return {}
    return {t["name"]: t for m in data["modules"] for t in m["tests"]}


@prop("a repeated --modules flag runs every module it names, once")
def _repeated_modules(seed: int) -> bool:
    directory = f.temporary_path()
    (directory / "first.py").write_text(_named_module("first holds", 101))
    (directory / "second.py").write_text(_named_module("second holds", 101))
    (directory / "third.py").write_text(_named_module("third holds", 101))
    code, data = _json_main(
        ["-t", "0.2", "-d", str(directory), "-s", str(seed)]
        + ["-m", "first", "-m", "second", "first"]
    )
    return (
        code == 0
        and data is not None
        and data["config"]["modules"] == ["first", "second"]
    )


@prop("--select runs matching properties with their full-run counterexample")
def _select(seed: int) -> bool:
    directory = f.temporary_path()
    # Declared attempts all run whatever the load, and the budget leaves
    # shrinking its time: under load, a share of 0.2 seconds sometimes
    # ended beta after one passing attempt in the full run.
    for name, desc, threshold in (
        ("a", "alpha holds", 101),
        ("b", "beta fails", 50),
    ):
        (directory / f"{name}.py").write_text(
            _named_module(desc, threshold).replace(
                f"@prop({desc!r})", f"@prop({desc!r}, attempts=200)"
            )
        )
    common = ["-t", "5", "-d", str(directory), "-s", str(seed)]
    full_code, full = _json_main(common)
    alpha_code, alpha = _json_main([*common, "-k", "alpha"])
    beta_code, beta = _json_main([*common, "-k", "fails", "-k", "beta"])
    none_code, none = _main([*common, "-k", "alpha", "gamma"])
    return (
        full_code == 1
        and alpha_code == 0
        and list(_tests(alpha)) == ["alpha holds"]
        and beta_code == 1
        and list(_tests(beta)) == ["beta fails"]
        and _tests(beta)["beta fails"]["counter_example"]
        == _tests(full)["beta fails"]["counter_example"]
        and none_code == 1
        and "contains 'gamma'" in none
        and "'alpha'" not in none
    )


def _relative_module(expected: int) -> str:
    return (
        "from minigun.specify import prop\n"
        "from ._helpers import VALUE\n"
        "from .support.values import OTHER\n"
        "@prop('relative imports resolve beside the module')\n"
        "def _p(x: int) -> bool:\n"
        f"    return VALUE == {expected} and OTHER == {expected + 1}\n"
        "spec = _p\n"
    )


@context(g.ints(), g.ints())
@prop(
    "test modules import helpers beside them relatively, per directory",
    attempts=30,
)
def _relative(first: int, second: int, seed: int) -> bool:
    # Two directories with helpers of the same names but different values,
    # discovered in one process: each module must see its own.
    directories = []
    for value in (first, second):
        directory = f.temporary_path()
        (directory / "_helpers.py").write_text(f"VALUE = {value}\n")
        (directory / "support").mkdir()
        (directory / "support" / "values.py").write_text(
            f"OTHER = {value + 1}\n"
        )
        (directory / "relative.py").write_text(_relative_module(value))
        directories.append(directory)
    buffer = io.StringIO()
    with _captured(buffer):
        results = [
            cli.run_tests(
                0.2, test_dir=directory, output=OutputMode.QUIET, seed=seed
            )
            for directory in directories
        ]
    return all(results)


@prop("listing modules reports a missing or empty test directory")
def _list_edges(seed: int) -> bool:
    missing = f.ROOT / "no-such-tests"
    missing_code, missing_text = _main(
        ["--list-modules", "--test-dir", str(missing)]
    )
    empty = f.temporary_path()
    empty_code, empty_text = _main(["--list-modules", "--test-dir", str(empty)])
    return (
        missing_code == 1
        and "does not exist" in missing_text
        and empty_code == 0
        and "No test modules found" in empty_text
    )


@prop("python -m minigun runs the command line")
def _module_entry(seed: int) -> bool:
    import runpy

    buffer = io.StringIO()
    saved = sys.argv
    sys.argv = ["minigun", "--version"]
    try:
        with _captured(buffer):
            runpy.run_module("minigun", run_name="__main__")
    except SystemExit as exit_:
        code = exit_.code
    else:
        code = 0
    finally:
        sys.argv = saved
    return code in (0, None) and "Minigun" in buffer.getvalue()


@context(g.int_range(1, 10**9), g.int_range(-(10**9), 0), g.words())
@prop("--jobs takes a positive count or auto, and nothing else")
def _jobs(positive: int, non_positive: int, word: str) -> bool:
    import argparse
    import os

    accepted = {"1": 1, "2": 2, str(positive): positive}
    accepted["auto"] = os.cpu_count() or 1
    for text, jobs in accepted.items():
        if cli._jobs(text) != jobs:
            return False
    rejected = ["0", "-0", "-1", str(non_positive), "", "x", "1.5", "two"]
    if word != "auto":
        rejected.append(word)
    for text in rejected:
        try:
            cli._jobs(text)
        except argparse.ArgumentTypeError:
            continue
        return False
    return True


@prop("load_test_module loads a spec and rejects broken or empty modules")
def _load(seed: int) -> bool:
    from minigun.specify import SpecificationError, collect

    kinds = list(_SOURCES)
    directory = _write(kinds)
    for index, kind in enumerate(kinds):
        name = f"m{index}_{kind}"
        try:
            loaded = cli.load_test_module(directory, name)
        except SpecificationError:
            if kind in _VALID:
                return False
            continue
        if kind not in _VALID:
            return False
        if [p.desc for p in collect(loaded)] != ["holds"]:
            return False
    return True


def _parallel_module(expected: int) -> str:
    return (
        "import minigun.generate as g\n"
        "from minigun.specify import conj, context, prop\n"
        "from ._helper import VALUE\n"
        "@prop('the helper value is seen in a worker')\n"
        "def _helper(x: int) -> bool:\n"
        f"    return VALUE == {expected}\n"
        "@context(g.int_range(0, 100))\n"
        "@prop('a second property runs beside it')\n"
        "def _other(x: int) -> bool:\n"
        "    return 0 <= x <= 100\n"
        "spec = conj(_helper, _other)\n"
    )


# Each run spawns worker processes, about a second, so both outcomes are
# checked on each of a few attempts.
@context(g.ints())
@prop(
    "worker processes import test modules and their helpers themselves",
    attempts=2,
)
def _parallel(value: int, seed: int) -> bool:
    def _run(expected: int) -> tuple[bool, str]:
        directory = f.temporary_path()
        (directory / "_helper.py").write_text(f"VALUE = {value}\n")
        (directory / "parallel.py").write_text(_parallel_module(expected))
        buffer = io.StringIO()
        with _captured(buffer):
            success = cli.run_tests(
                0.5,
                test_dir=directory,
                output=OutputMode.QUIET,
                seed=seed,
                jobs=2,
            )
        return success, buffer.getvalue()

    passed, passed_text = _run(value)
    failed, failed_text = _run(value + 1)
    return (
        passed
        and "Tests: PASS" in passed_text
        and not failed
        and "the helper value is seen in a worker" in failed_text
        and "a second property" not in failed_text
    )


@prop("--regressions records, replays, and fails stale and unknown entries")
def _regressions(seed: int) -> bool:
    directory = f.temporary_path()
    kept = directory / "regressions"
    (directory / "a.py").write_text(_named_module("alpha holds", 101))
    (directory / "b.py").write_text(_named_module("beta fails", 50))
    common = ["-t", "0.2", "-d", str(directory), "-r", str(kept)]
    first_code, first = _main([*common, "-o", "quiet", "-s", str(seed)])
    entries = rg.load(kept / "b.json")
    alpha_recorded = (kept / "a.json").exists()
    second_code, second = _json_main(
        [*common, "-s", str(seed + 1), "--verbose"]
    )
    replayed = _tests(second).get("beta fails", {}).get("counter_example") or {}
    # A source of another length: one of the same length written within
    # the same second would be imported from its stale bytecode.
    (directory / "b.py").write_text(
        _named_module("beta fails", 50).replace("(0, 100)", "(10, 1000)")
    )
    changed_code, changed = _main([*common, "-o", "quiet", "-k", "beta"])
    rg.record(kept / "a.json", rg.Regression("gone", 0, 0, {}, {}))
    unknown_code, unknown = _main([*common, "-o", "quiet", "-k", "beta"])
    return (
        first_code == 1
        and f"Recorded in {kept / 'b.json'}" in first
        and [entry.desc for entry in entries] == ["beta fails"]
        and entries[0].seed == seed
        and not alpha_recorded
        and second_code == 1
        and replayed.get("seed") == seed
        and replayed.get("attempt") == entries[0].attempt
        and "path" in replayed
        and changed_code == 1
        and "no longer draw the arguments they drew" in changed
        and f"attempt {entries[0].attempt + 1} of seed {seed}" in changed
        and unknown_code == 1
        and "Error: The regressions file" in unknown
        and '"gone"' in unknown
        and "Tests:" not in unknown
    )


@prop("--regressions fails on the file of a module the directory lacks")
def _regressions_modules(seed: int) -> bool:
    directory = f.temporary_path()
    kept = directory / "regressions"
    (directory / "a.py").write_text(_named_module("alpha holds", 101))
    (directory / "b.py").write_text(_named_module("beta holds", 101))
    rg.record(kept / "b.json", rg.Regression("beta holds", 0, 0, {}, {}))
    common = ["-t", "0.2", "-d", str(directory), "-r", str(kept)]
    # A module not run still owns its file.
    alone_code, alone = _main([*common, "-o", "quiet", "-m", "a"])
    (kept / "c.json").write_text("")
    gone_code, gone = _main([*common, "-o", "quiet", "-m", "a"])
    return (
        alone_code == 0
        and gone_code == 1
        and gone.strip()
        == f"Error: The regressions directory {kept} holds the files of test "
        'modules the run does not define: "c.json"; rename or remove them'
    )


_TRICKY_DESCS = [
    "beta fails",
    "it's 'quoted'",
    'a "double" $HOME `x` fails',
    "-dash",
    "--select",
]


@context(g.one_of(_TRICKY_DESCS))
@prop("a failure's reproduce flags run it alone to the same counterexample")
def _reproduce(desc: str, seed: int) -> bool:
    directory = f.temporary_path()
    (directory / "a.py").write_text(_named_module("alpha holds", 101))
    (directory / "b.py").write_text(_named_module(desc, 50))
    common = ["-t", "0.2", "-d", str(directory)]
    code, data = _json_main([*common, "-s", str(seed)])
    flags = _tests(data).get(desc, {}).get("reproduce")
    if not isinstance(flags, str):
        return False
    again_code, again = _json_main([*common, *shlex.split(flags)])
    quiet_code, quiet = _main([*common, "-o", "quiet", "-s", str(seed)])
    return (
        code == 1
        and _tests(data)["alpha holds"]["reproduce"] is None
        and again_code == 1
        and list(_tests(again)) == [desc]
        and _tests(again)[desc]["counter_example"]
        == _tests(data)[desc]["counter_example"]
        and quiet_code == 1
        and f"  Reproduce with: {flags}" in quiet
    )


def _examples_module() -> str:
    # The laws fail, raise, and write a file, so running any is visible.
    return (
        "from pathlib import Path\n"
        "import minigun.generate as g\n"
        "from minigun.specify import conj, context, prop\n"
        "@context(g.filter(lambda x: x % 3 != 0, g.int_range(0, 10**6)))\n"
        "@prop('first examples')\n"
        "def _p(x: int) -> bool:\n"
        "    Path(__file__).with_name('ran').write_text('')\n"
        "    raise RuntimeError\n"
        "@context(g.sets(g.strings()))\n"
        "@prop('second examples')\n"
        "def _q(xs: set[str]) -> bool:\n"
        "    return False\n"
        "spec = conj(_p, _q)\n"
    )


@context(g.int_range(1, 4))
@prop("--examples prints the arguments a run would test, running no law")
def _examples(n: int, seed: int) -> bool:
    directory = f.temporary_path()
    (directory / "m.py").write_text(_examples_module())
    common = ["-d", str(directory), "-e", str(n), "-s", str(seed)]
    code, text = _main(common)
    again_code, again = _main(common)
    json_code, data = _json_main([*common, "-k", "second"])
    specs, _ = cli.discover_test_modules(directory)
    resolved = {r.prop.desc: r for r in resolve_all(specs["m"])}
    expected = {
        desc: sp.first_arguments(r, seed, n) for desc, r in resolved.items()
    }
    shown_first = [
        f"    x = {args['x']}" for args in expected["first examples"]
    ]
    lines = text.splitlines()
    return (
        code == 0
        and (again_code, again) == (code, text)
        and lines[0] == f"Seed: {seed}"
        and "[m] first examples" in lines
        and "[m] second examples" in lines
        and text.count("  Example ") == 2 * n
        and lines.count(f"  Example {n}:") == 2
        and lines.count("  Example 1:") == 2
        and [line for line in lines if line.startswith("    x = ")]
        == shown_first
        and not (directory / "ran").exists()
        and json_code == 0
        and data is not None
        and data["seed"] == seed
        and [p["name"] for p in data["properties"]] == ["second examples"]
        and data["properties"][0]["examples"]
        == [
            {"xs": canonical.text(args["xs"])}
            for args in expected["second examples"]
        ]
    )


@context(g.one_of(["unknown module", "discards", "duplicate"]))
@prop("--examples fails on what a run would reject or cannot draw")
def _examples_errors(case: str) -> bool:
    directory = f.temporary_path()
    (directory / "m.py").write_text(_examples_module())
    flags = ["-d", str(directory), "-e", "2"]
    if case == "unknown module":
        flags += ["-m", "absent"]
    elif case == "discards":
        (directory / "n.py").write_text(
            _named_module("never drawn", 101).replace(
                "g.int_range(0, 100)", "g.filter(lambda x: False, g.ints())"
            )
        )
    else:
        (directory / "n.py").write_text(
            "from minigun.specify import conj, prop\n"
            "@prop('twice')\n"
            "def _a(x: int) -> bool:\n"
            "    return True\n"
            "@prop('twice')\n"
            "def _b(x: int) -> bool:\n"
            "    return True\n"
            "spec = conj(_a, _b)\n"
        )
    code, text = _main(flags)
    return code == 1 and "Error:" in text and "Example" not in text


@context(
    g.one_of(
        [
            ["-t", "1"],
            ["-j", "2"],
            ["-r", "regressions"],
            ["--verbose"],
            ["-e", "0"],
            ["-e", "x"],
        ]
    )
)
@prop("--examples takes a positive count and no flags of a run")
def _examples_flags(flags: list[str]) -> bool:
    directory = f.temporary_path()
    (directory / "m.py").write_text(_examples_module())
    count = [] if flags[0] == "-e" else ["-e", "1"]
    code, text = _main(["-d", str(directory), *count, *flags])
    return (
        code != 0
        and not (directory / "ran").exists()
        and (flags[0] == "-e" or "--examples runs no tests" in text)
    )


###############################################################################
# Selection by changes
###############################################################################

_CHANGED_MODULES = {
    "_ha.py": "def value():\n    return 1\n",
    "_hb.py": "def value():\n    return 2\n",
    "ma.py": (
        "from minigun.specify import prop, conj\n"
        "from ._ha import value\n"
        "@prop('a holds')\n"
        "def _p(x: int) -> bool:\n"
        "    return value() == 1\n"
        "spec = conj(_p)\n"
    ),
    "mb.py": (
        "from minigun.specify import prop, conj\n"
        "from ._hb import value\n"
        "@prop('b holds')\n"
        "def _p(x: int) -> bool:\n"
        "    return value() == 2\n"
        "spec = conj(_p)\n"
    ),
}


def _changes_run(
    tests: Path, footprints: Path, jobs: int = 1, **flags: Any
) -> tuple[bool, dict[str, Any]]:
    buffer = io.StringIO()
    with _captured(buffer):
        success = cli.run_tests(
            0.3,
            test_dir=tests,
            output=OutputMode.JSON,
            jobs=jobs,
            footprints=footprints,
            **flags,
        )
    text = buffer.getvalue()
    return success, json.loads(text[text.index("{") :]) if "{" in text else {}


def _ran(report: dict[str, Any]) -> set[str]:
    return {
        test["name"] for module in report["modules"] for test in module["tests"]
    }


@context(g.one_of([1, 2]))
@prop(
    "a run records footprints and runs only what changed files reach",
    attempts=2,
)
def _changed(jobs: int) -> bool:
    project = f.temporary_path().resolve()
    tests = project / "tests"
    tests.mkdir()
    for name, source in _CHANGED_MODULES.items():
        (tests / name).write_text(source)
    footprints = project / "footprints.json"
    with contextlib.chdir(project):
        recorded, _ = _changes_run(tests, footprints, jobs)
        held = {
            entry["property"]: entry["files"]
            for entry in json.loads(footprints.read_text())["footprints"]
        }
        reached, report = _changes_run(
            tests, footprints, changed=["tests/_ha.py", "README.md"]
        )
        none, nothing = _changes_run(tests, footprints, changed=["notes.txt"])
    return (
        recorded
        and "tests/_ha.py" in held["a holds"]
        and "tests/_ha.py" not in held["b holds"]
        and reached
        and _ran(report) == {"a holds"}
        and report["config"]["changes"]["selected"] == 1
        and report["config"]["changes"]["unattributed"] == ["README.md"]
        and none
        and _ran(nothing) == set()
        and nothing["config"]["changes"]["selected"] == 0
    )


def _user(index: int, helpers: set[int], reads: bool) -> str:
    imports = "".join(f"from . import _h{i}\n" for i in sorted(helpers))
    calls = " + ".join(f"_h{i}.value()" for i in sorted(helpers)) or "0"
    if reads:
        imports += "from . import _c\n"
        calls += " + _c.LIMIT"
    return (
        "from minigun.specify import prop\n"
        f"{imports}"
        f"@prop('m{index} holds')\n"
        "def _p(x: int) -> bool:\n"
        f"    return {calls} >= 0\n"
        "spec = _p\n"
    )


@context(
    g.bounded_lists(3, 3, g.subset_of({0, 1, 2})),
    g.bounded_lists(3, 3, g.bools()),
    g.int_range(0, 3),
    g.one_of([1, 2]),
    g.bools(),
)
@prop(
    "an edit runs exactly the properties that ran or read what it changed",
    attempts=4,
)
def _reached(
    calls: list[set[int]],
    reads: list[bool],
    edited: int,
    jobs: int,
    listed: bool,
) -> bool:
    project = f.temporary_path().resolve()
    tests = project / "tests"
    tests.mkdir()
    for i in range(3):
        (tests / f"_h{i}.py").write_text(f"def value():\n    return {i}\n")
    # A module of constants: no function of it ever runs.
    (tests / "_c.py").write_text("LIMIT = 1\n")
    for j in range(3):
        (tests / f"m{j}.py").write_text(_user(j, calls[j], reads[j]))
    (project / ".gitignore").write_text("__pycache__/\n")
    git(project, "init", "-q")
    git(project, "add", ".")
    git(project, "commit", "-q", "-m", "base")
    footprints = f.temporary_path().resolve() / "footprints.json"
    with contextlib.chdir(project):
        recorded, _ = _changes_run(tests, footprints, jobs)
        before = json.loads(footprints.read_text())["footprints"]
        if edited < 3:
            changed = f"tests/_h{edited}.py"
            (project / changed).write_text(
                f"def value():\n    return {edited} + 1\n"
            )
            expected = {f"m{j} holds" for j in range(3) if edited in calls[j]}
        else:
            changed = "tests/_c.py"
            (project / changed).write_text("LIMIT = 2\n")
            expected = {f"m{j} holds" for j in range(3) if reads[j]}
        flags: dict[str, Any] = (
            {"changed": [changed]} if listed else {"since": "HEAD"}
        )
        # The first run after the edit finds the footprints of what ran
        # the edited file outdated; the second, recorded again, reaches
        # them through the change itself.
        first_ok, first = _changes_run(tests, footprints, **flags)
        second_ok, second = _changes_run(tests, footprints, **flags)
        after = json.loads(footprints.read_text())["footprints"]
    held = {entry["property"]: set(entry["files"]) for entry in before}
    untouched = [
        entry for entry in before if entry["property"] not in expected
    ] == [entry for entry in after if entry["property"] not in expected]
    return (
        recorded
        and all(
            held[f"m{j} holds"]
            == {f"tests/m{j}.py"} | {f"tests/_h{i}.py" for i in calls[j]}
            for j in range(3)
        )
        and first_ok
        and second_ok
        and _ran(first) == expected
        and _ran(second) == expected
        and untouched
    )


def _marked(name: str, markers: Path, body: str) -> str:
    """A test module recording that it was imported."""
    return (
        "import pathlib\n"
        "from minigun.specify import prop\n"
        f"{body}"
        f"pathlib.Path({str(markers)!r}).joinpath({name!r}).touch()\n"
    )


_PLANNED = {
    "_ha.py": "def value():\n    return 1\n",
    "_hb.py": "def value():\n    return 2\n",
    # Only ever run while _c is imported, computing its constant.
    "_build.py": "def build():\n    return 3\n",
    "_c.py": "from ._build import build\nLIMIT = build()\n",
}


def _planned_module(name: str, uses: str, value: int) -> str:
    return (
        f"from . import {uses}\n"
        f"@prop('{name} holds')\n"
        "def _p(x: int) -> bool:\n"
        f"    return {uses}.{'LIMIT' if uses == '_c' else 'value()'} == {value}\n"
        "spec = _p\n"
    )


def _cli_run(
    project: Path,
    footprints: Path,
    markers: Path,
    since: bool = True,
    flags: tuple[str, ...] = (),
) -> tuple[bool, set[str], dict[str, Any]]:
    """Run the command line in a process of its own, as a fresh one
    imports every module again; the test modules it imported, and its
    JSON report."""
    for marker in markers.iterdir():
        marker.unlink()
    # The minigun under test, which may not be the one installed.
    path = os.pathsep.join(
        [
            str(Path(minigun.__file__).parent.parent),
            os.environ.get("PYTHONPATH", ""),
        ]
    )
    completed = subprocess.run(
        [
            sys.executable,
            "-m",
            "minigun",
            "--time-budget",
            "0.3",
            "--output",
            "json",
            "--footprints",
            str(footprints),
            *(["--since", "HEAD"] if since else []),
            *flags,
        ],
        cwd=project,
        capture_output=True,
        text=True,
        env={**os.environ, "PYTHONPATH": path},
        check=False,
    )
    text = completed.stdout
    report = json.loads(text[text.index("{") :]) if "{" in text else {}
    imported = {marker.name for marker in markers.iterdir()}
    return completed.returncode == 0, imported, report


@prop(
    "--since imports only the test modules the changes may reach",
    attempts=1,
)
def _planned_imports(seed: int) -> bool:
    project = f.temporary_path().resolve()
    markers = f.temporary_path().resolve()
    tests = project / "tests"
    tests.mkdir()
    for name, source in _PLANNED.items():
        (tests / name).write_text(source)
    for name, uses, value in (
        ("ma", "_ha", 1),
        ("mb", "_hb", 2),
        ("mc", "_c", 3),
    ):
        (tests / f"{name}.py").write_text(
            _marked(name, markers, _planned_module(name, uses, value))
        )
    (project / ".gitignore").write_text("__pycache__/\n")
    git(project, "init", "-q")
    git(project, "add", ".")
    git(project, "commit", "-q", "-m", "base")
    footprints = f.temporary_path().resolve() / "footprints.json"
    every = {"ma", "mb", "mc"}
    checks: list[bool] = []

    def _expect(
        imported: set[str], ran: set[str], why: bool, since: bool = True
    ) -> None:
        ok, found, report = _cli_run(project, footprints, markers, since)
        changes = report.get("config", {}).get("changes") or {}
        checks.append(
            ok
            and found == imported
            and _ran(report) == ran
            and (not since or changes.get("considered") == len(every))
            and (
                not since or (changes.get("imported_every") is not None) == why
            )
            and (
                not since
                or why
                or changes.get("unimported") == sorted(every - imported)
            )
        )

    def _commit() -> None:
        git(project, "add", ".")
        git(project, "commit", "-q", "-m", "edit")

    # Recorded footprints, but no imports of every module yet: every
    # module is imported. A body edit to a function only run to compute
    # a module's constant reaches the modules importing that module.
    _expect(every, {"ma holds", "mb holds", "mc holds"}, False, since=False)
    (tests / "_build.py").write_text("def build():\n    return 1 + 2\n")
    _expect(every, {"mc holds"}, True)
    _commit()
    # A body edit that only module A's properties ran.
    (tests / "_ha.py").write_text("def value():\n    return 0 + 1\n")
    _expect({"ma"}, {"ma holds"}, False)
    _expect({"ma"}, {"ma holds"}, False)
    # A pattern may match only properties of modules not imported.
    ok, found, report = _cli_run(
        project, footprints, markers, flags=("--select", "mb holds")
    )
    checks.append(
        ok
        and found == {"ma"}
        and _ran(report) == set()
        and report["config"]["changes"]["considered"] == 1
    )
    # The same reach by the record of imports, without importing all.
    (tests / "_build.py").write_text("def build():\n    return 2 + 1\n")
    _expect({"ma", "mc"}, {"ma holds", "mc holds"}, False)
    # A module-level edit imports every module.
    (tests / "_hb.py").write_text("X = 0\ndef value():\n    return 2\n")
    _expect(every, {"ma holds", "mb holds", "mc holds"}, True)
    _commit()
    # Nothing changed since HEAD: nothing is imported.
    _expect(set(), set(), False)
    # A body edit made after the imports were recorded, before the
    # reference, still imports what it may reach.
    (tests / "_build.py").write_text("def build():\n    return 3 * 1\n")
    _commit()
    _expect({"mc"}, set(), False)
    # A footprint outdated by a change before the reference imports its
    # module.
    data = json.loads(footprints.read_text())
    for entry in data["footprints"]:
        if entry["property"] == "mb holds":
            entry["digest"] = "outdated"
    footprints.write_text(json.dumps(data))
    _expect({"mb", "mc"}, {"mb holds"}, False)
    # A test module the record of imports does not name is imported.
    data = json.loads(footprints.read_text())
    del data["imports"]["modules"]["ma"]
    footprints.write_text(json.dumps(data))
    _expect({"ma", "mc"}, set(), False)
    # A new test module is a module-level change: every module is
    # imported, the new one included.
    (tests / "md.py").write_text(
        _marked("md", markers, _planned_module("md", "_ha", 1))
    )
    every.add("md")
    _expect(every, {"md holds"}, True)
    return all(checks)


@prop("a property selected by changes finds its full-run counterexample")
def _changed_counterexample(seed: int) -> bool:
    project = f.temporary_path().resolve()
    tests = project / "tests"
    tests.mkdir()
    (tests / "_h.py").write_text("def value():\n    return 50\n")
    (tests / "m.py").write_text(
        "from minigun.specify import prop\n"
        "from ._h import value\n"
        "@prop('stays under the helper')\n"
        "def _p(x: int) -> bool:\n"
        "    return x < value()\n"
        "spec = _p\n"
    )
    footprints = project / "footprints.json"
    with contextlib.chdir(project):
        full_ok, full = _changes_run(tests, footprints, seed=seed)
        reached_ok, reached = _changes_run(
            tests, footprints, seed=seed, changed=["tests/_h.py"]
        )

    def _example(report: dict[str, Any]) -> Any:
        return _tests(report)["stays under the helper"]["counter_example"]

    return (
        not full_ok
        and not reached_ok
        and _example(full) is not None
        and _example(reached) == _example(full)
    )


@context(
    g.bounded_lists(0, 3, g.one_of(["a.py", "b c.py", "d/e.py"])),
    g.bounded_lists(0, 4, g.one_of(["x.py", "y z.py", "w/v.py", "", "  "])),
    g.one_of(["\n", "\0", "\r\n"]),
    g.int_range(0, 3),
)
@prop("--changed - reads paths from stdin, one per line or NUL separated")
def _changed_stdin(
    given: list[str], piped: list[str], separator: str, at: int
) -> bool:
    at = min(at, len(given))
    saved = sys.stdin
    sys.stdin = io.StringIO(separator.join(piped) + separator)
    try:
        paths = cli._changed([*given[:at], "-", *given[at:]])
    finally:
        sys.stdin = saved
    expected = [p.strip() for p in piped if p.strip()]
    return paths == [*given[:at], *expected, *given[at:]]


@prop("selecting by changes needs footprints and takes one source")
def _changed_errors(seed: int) -> bool:
    tests = _write(["valid"])
    outcomes = []
    for flags in (
        {"changed": ["a.py"]},
        {"since": "HEAD"},
        {"changed": ["a.py"], "since": "HEAD", "footprints": tests / "f"},
    ):
        buffer = io.StringIO()
        with _captured(buffer):
            success = cli.run_tests(
                0.2, test_dir=tests, output=OutputMode.QUIET, **flags
            )
        outcomes.append(not success and "Error:" in buffer.getvalue())
    code, text = _main(["--examples", "1", "--changed", "a.py"])
    return all(outcomes) and code == 1 and "--changed" in text


spec = conj(
    _reproduce,
    _examples,
    _examples_flags,
    _examples_errors,
    _discovery,
    _missing_dir,
    _run_tests,
    _duplicates,
    _selected_alone,
    _selected_no_spec,
    _repeated_modules,
    _select,
    _relative,
    _broken,
    _no_specs,
    _rediscovered,
    _unknown_name,
    _main_flags,
    _list,
    _list_edges,
    _module_entry,
    _jobs,
    _load,
    _parallel,
    _regressions,
    _regressions_modules,
    _changed,
    _changed_errors,
    _reached,
    _changed_counterexample,
    _changed_stdin,
    _planned_imports,
)


if __name__ == "__main__":
    import sys

    sys.exit(0 if check(spec) else 1)
