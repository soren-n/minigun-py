"""Properties of the runner entry points."""

import contextlib
import io
import json
import re
import time
from pathlib import Path
from typing import Any

import minigun.fixture as f
import minigun.footprint as fp
import minigun.generate as g
import minigun.orchestrator as o
from minigun import check
from minigun.specify import Spec, SpecificationError, conj, context, prop


def _threshold(desc: str, threshold: int) -> Spec:
    @prop(desc)
    def _below(x: int) -> bool:
        return x < threshold

    return _below


def _quiet_run(
    config: o.RunConfig,
    modules: list[o.TestModule],
    errors: io.StringIO | None = None,
) -> tuple[bool, str]:
    buffer = io.StringIO()
    with (
        contextlib.redirect_stdout(buffer),
        contextlib.redirect_stderr(errors or io.StringIO()),
    ):
        success = o.run(config, modules)
    return success, buffer.getvalue()


@context(g.int_range(200, 800))
@prop("a run holds its time budget and reports every property")
def _holds_budget(budget_ms: int, seed: int) -> bool:
    budget = budget_ms / 1000
    modules = [
        o.TestModule(
            "passing", conj(_threshold("a", 10**9), _threshold("b", 10**9))
        ),
        o.TestModule("failing", conj(_threshold("c", 0))),
    ]
    started = time.perf_counter()
    success, text = _quiet_run(
        o.RunConfig(budget, seed=seed, output=o.OutputMode.QUIET), modules
    )
    elapsed = time.perf_counter() - started
    return (
        not success
        and elapsed < budget + 0.5
        and "FAIL [failing] c" in text
        and "FAIL [passing]" not in text
    )


# Every failing evaluation sleeps, so shrinking from a draw near a million
# down to the boundary takes far longer than the budget. Both a declared
# and an undeclared property are checked on every attempt.
@context(g.int_range(200, 400))
@prop(
    "shrinking stops at the end of the budget, the failure announced",
    attempts=2,
)
def _shrink_budget(budget_ms: int, seed: int) -> bool:
    budget = budget_ms / 1000

    def _run(declared: bool) -> bool:
        @context(g.int_range(0, 10**6))
        @prop("slow to fail", attempts=1 if declared else None)
        def _slow(x: int) -> bool:
            if x >= 1000:
                time.sleep(0.05)
                return False
            return True

        errors = io.StringIO()
        started = time.perf_counter()
        success, text = _quiet_run(
            o.RunConfig(budget, seed=seed, output=o.OutputMode.QUIET),
            [o.TestModule("slow", _slow)],
            errors,
        )
        elapsed = time.perf_counter() - started
        # The run may overrun by one evaluation, and a 50 ms sleep can
        # overshoot on Windows runners under load; that shrinking was cut
        # short is shown by the report, not by the time.
        return (
            not success
            and elapsed < budget + 0.25
            and "may not be minimal" in text
            and "FOUND [slow] slow to fail" in errors.getvalue()
        )

    return _run(False) and _run(True)


@prop("a run of holding properties succeeds under every output mode")
def _succeeds(seed: int, mode: bool) -> bool:
    output = o.OutputMode.JSON if mode else o.OutputMode.RICH
    success, text = _quiet_run(
        o.RunConfig(0.3, seed=seed, output=output),
        [o.TestModule("m", _threshold("a", 10**9))],
    )
    return success and str(seed) in text


@prop("unresolvable specifications are rejected before anything runs")
def _rejects(seed: int) -> bool:
    modules = [
        o.TestModule("m", conj(_threshold("same", 1), _threshold("same", 2)))
    ]
    buffer = io.StringIO()
    try:
        with contextlib.redirect_stdout(buffer):
            o.run(
                o.RunConfig(0.3, seed=seed, output=o.OutputMode.QUIET), modules
            )
    except SpecificationError:
        return buffer.getvalue() == ""
    return False


@prop("descriptions shared across modules are rejected before anything runs")
def _cross_module(seed: int) -> bool:
    modules = [
        o.TestModule("first", _threshold("shared", 1)),
        o.TestModule("second", _threshold("shared", 2)),
    ]
    buffer = io.StringIO()
    try:
        with contextlib.redirect_stdout(buffer):
            o.run(
                o.RunConfig(0.3, seed=seed, output=o.OutputMode.QUIET), modules
            )
    except SpecificationError as error:
        message = str(error)
        return (
            buffer.getvalue() == ""
            and '"shared"' in message
            and '"first"' in message
            and '"second"' in message
        )
    return False


@context(g.int_range(2, 5))
@prop("a run makes every declared attempt, past the end of its budget")
def _declared_floor(attempts: int, seed: int) -> bool:
    calls = 0

    @prop("slow", attempts=attempts)
    def _slow(x: int) -> bool:
        nonlocal calls
        calls += 1
        time.sleep(0.01)
        return True

    success, _ = _quiet_run(
        o.RunConfig(0.005, seed=seed, output=o.OutputMode.QUIET),
        [o.TestModule("m", conj(_threshold("fast", 10**9), _slow))],
    )
    return success and calls == attempts


@prop("check prints failures with the seed and is silent on success")
def _check(seed: int) -> bool:
    buffer = io.StringIO()
    with contextlib.redirect_stdout(buffer):
        failed = check(_threshold("t", -1), seed=seed)
        passed = check(_threshold("t", 10**9), seed=seed)
    text = buffer.getvalue()
    return (
        not failed
        and passed
        and "FAIL: t" in text
        and f"seed={seed}" in text
        and text.count("FAIL") == 1
    )


@prop("check prints shrink paths only when asked to")
def _check_verbose(seed: int) -> bool:
    # Every draw fails; the plain output shows the value found and the
    # one shrunk to, which differ exactly when the path has steps.
    @context(g.int_range(1000, 10000))
    @prop("t")
    def _never(x: int) -> bool:
        return False

    def _text(**options: bool) -> str:
        buffer = io.StringIO()
        with contextlib.redirect_stdout(buffer):
            check(_never, seed=seed, **options)
        return buffer.getvalue()

    plain, verbose = _text(), _text(verbose=True)
    found, shrunk = re.findall(r"x = (\d+)", plain)
    return "Shrink path" not in plain and (
        ("Shrink path" in verbose) == (found != shrunk)
    )


@context(g.float_range(-1.0, 1.0))
@prop("the configuration rejects exactly the non-positive budgets")
def _config(budget: float) -> bool:
    try:
        o.RunConfig(budget)
    except ValueError:
        return budget <= 0
    return budget > 0


@context(g.int_range(-(10**6), 10**6))
@prop("the configuration rejects exactly the non-positive jobs")
def _config_jobs(drawn: int) -> bool:
    for jobs in (-1, 0, 1, 2, drawn):
        try:
            config = o.RunConfig(1.0, jobs=jobs)
        except ValueError:
            if jobs >= 1:
                return False
            continue
        if jobs < 1 or config.jobs != jobs:
            return False
    return True


def _load_held() -> Spec:
    return _threshold("loaded", 10**9)


@context(g.int_range(2, 8), g.bools())
@prop("several jobs need a loader for every module, before anything runs")
def _loaders(jobs: int, first_loads: bool, seed: int) -> bool:
    calls = 0

    @prop("counted")
    def _counted(x: int) -> bool:
        nonlocal calls
        calls += 1
        return True

    modules = [
        o.TestModule("first", _counted, _load_held if first_loads else None),
        o.TestModule("second", _threshold("second", 10**9)),
    ]
    buffer = io.StringIO()
    try:
        with contextlib.redirect_stdout(buffer):
            o.run(
                o.RunConfig(
                    0.3, seed=seed, output=o.OutputMode.QUIET, jobs=jobs
                ),
                modules,
            )
    except ValueError as error:
        message = str(error)
        return (
            buffer.getvalue() == ""
            and calls == 0
            and "second" in message
            and ("first" in message) != first_loads
        )
    return False


def _selected(
    patterns: tuple[str, ...], seed: int
) -> dict[str, list[str]] | None:
    modules = [
        o.TestModule(
            "first", conj(_threshold("alpha", 10**9), _threshold("beta", 10**9))
        ),
        o.TestModule("second", _threshold("gamma", 10**9)),
    ]
    buffer = io.StringIO()
    try:
        with contextlib.redirect_stdout(buffer):
            o.run(
                o.RunConfig(
                    0.2, seed=seed, output=o.OutputMode.JSON, select=patterns
                ),
                modules,
            )
    except SpecificationError:
        return None if buffer.getvalue() == "" else {}
    data = json.loads(buffer.getvalue())
    return {
        module["name"]: [test["name"] for test in module["tests"]]
        for module in data["modules"]
    }


@prop("a run selects by pattern and rejects a pattern matching nothing")
def _select(seed: int) -> bool:
    try:
        o.RunConfig(1.0, select=())
        empty_rejected = False
    except ValueError:
        empty_rejected = True
    return (
        empty_rejected
        and _selected(("alph",), seed) == {"first": ["alpha"]}
        and _selected(("et", "gam"), seed)
        == {"first": ["beta"], "second": ["gamma"]}
        and _selected(("a",), seed)
        == {"first": ["alpha", "beta"], "second": ["gamma"]}
        and _selected(("alpha", "delta"), seed) is None
    )


def _changes_ran(
    modules: list[o.TestModule], footprints: Path, **config: Any
) -> tuple[bool, list[str]]:
    buffer = io.StringIO()
    with contextlib.redirect_stdout(buffer):
        success = o.run(
            o.RunConfig(
                0.2, output=o.OutputMode.JSON, footprints=footprints, **config
            ),
            modules,
        )
    data = json.loads(buffer.getvalue())
    return success, [
        test["name"] for module in data["modules"] for test in module["tests"]
    ]


@prop("a run selects by changes and patterns together, and keeps footprints")
def _changes(seed: int) -> bool:
    nothing = fp.Changes(frozenset({"README.md"}), frozenset(), "test")
    here = fp.Changes(frozenset({"tests/orchestrator.py"}), frozenset(), "test")
    try:
        o.RunConfig(1.0, changes=nothing)
    except ValueError:
        pass
    else:
        return False
    footprints = f.temporary_path() / "footprints.json"
    modules = [
        o.TestModule(
            "a", conj(_threshold("alpha", 10**9), _threshold("gone", 10**9))
        ),
        o.TestModule("b", _threshold("beta", 10**9)),
    ]
    recorded, _ = _changes_ran(modules, footprints, seed=seed)
    held = fp.load(footprints)
    untouched, none = _changes_ran(
        modules, footprints, seed=seed, changes=nothing
    )
    both, alpha = _changes_ran(
        modules, footprints, seed=seed, changes=here, select=("alpha",)
    )
    # A property its module no longer defines loses its footprint.
    modules[0] = o.TestModule("a", _threshold("alpha", 10**9))
    _changes_ran(modules, footprints, seed=seed, select=("alpha",))
    return (
        recorded
        and set(held) == {"alpha", "gone", "beta"}
        and "tests/orchestrator.py" in held["alpha"].files
        and untouched
        and none == []
        and both
        and alpha == ["alpha"]
        and set(fp.load(footprints)) == {"alpha", "beta"}
    )


spec = conj(
    _changes,
    _holds_budget,
    _shrink_budget,
    _succeeds,
    _rejects,
    _cross_module,
    _declared_floor,
    _check,
    _check_verbose,
    _config,
    _config_jobs,
    _loaders,
    _select,
)


if __name__ == "__main__":
    import sys

    sys.exit(0 if check(spec) else 1)
