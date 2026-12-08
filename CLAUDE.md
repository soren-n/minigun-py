# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Development Commands

### Testing
```bash
# Run all tests with time budget (required parameter)
uv run minigun --time-budget 30

# Run specific test modules with time budget
uv run minigun --time-budget 45 --modules generate shrink

# Run tests in quiet mode (CI/CD)
uv run minigun --time-budget 60 --output quiet

# Run tests with JSON output (tool integration)
uv run minigun --time-budget 30 --output json

# Reproduce a failing run (the seed is printed on failure)
uv run minigun --time-budget 30 --seed 42

# Replay only the properties whose descriptions contain a substring
uv run minigun --time-budget 30 --seed 42 --select "shrinks to"

# Evaluate properties in worker processes (N, or auto for one per CPU)
uv run minigun --time-budget 30 --jobs auto

# Replay counterexamples recorded in DIR/<module>.json first, record new ones
uv run minigun --time-budget 30 --regressions /tmp/regressions

# Show each counterexample's shrink path
uv run minigun --time-budget 30 --verbose

# Print the first arguments of matching properties, running no law
uv run minigun --examples 5 --seed 42 --select "shrinks to"

# Record what each property runs, then run only what changes reach
uv run minigun --time-budget 30 --footprints /tmp/footprints.json
uv run minigun --time-budget 30 --footprints /tmp/footprints.json --since main
uv run minigun --time-budget 30 --footprints /tmp/footprints.json \
    --changed minigun/stateful.py

# List available test modules
uv run minigun --list-modules

# Alternative: use 'test' alias
uv run test --time-budget 30
```

### Quality Tools
```bash
# Run linting
uv run ruff check

# Auto-fix linting issues
uv run ruff check --fix

# Format code
uv run ruff format

# Type checking (strict settings; must pass cleanly)
uv run mypy minigun/

# Run coverage analysis (uses minigun's own CLI, not pytest)
uv run coverage run -m minigun.cli --time-budget 60
uv run coverage report --show-missing --fail-under=60
```

### Benchmarks
```bash
# Microbenchmarks (draw, shrink, attempts, fork, memory, probe); results
# are JSON files under --out, kept outside the repository
uv run python scripts/bench/micro.py --out /tmp/bench/head all

# The same against a baseline checkout, run from that checkout so its
# own minigun is imported (the scripts run by path, never as a package)
git worktree add ../minigun-py-v3.0.1 v3.0.1
(cd ../minigun-py-v3.0.1 && uv sync && uv run python \
    ../minigun-py/scripts/bench/micro.py --out /tmp/bench/v3.0.1 all)

# End to end CLI runs on both checkouts, HEAD profiles, and the tables
uv run python scripts/bench/e2e.py --out /tmp/bench --baseline ../minigun-py-v3.0.1
uv run python scripts/bench/hotspots.py --out /tmp/bench/profiles all
uv run python scripts/bench/report.py --results /tmp/bench

# Type-check the benchmark scripts (they import each other by bare name)
uv run mypy --no-namespace-packages scripts/bench scripts/mutate.py
```

### Mutation Testing
```bash
# Mutate core functions one operator or constant at a time and run each
# mutant's test modules in copies under --out (outside the repository);
# about 8 minutes with 6 workers. Survivors are printed with their lines.
uv run python scripts/mutate.py --out /tmp/mutants
uv run python scripts/mutate.py --out /tmp/mutants --files search shrink
```
Survivors are either equivalent mutants or behavior no test pins down.
Because minigun tests itself, a mutated generator also draws the tests'
arguments: a test of a generator should draw its inputs from another one.
The run's exit code is computed by the code under test, so a mutant
survives only when its JSON report also says every property passed,
as many as in the unmutated run (a mutant may evaluate nothing).
A drawn boundary value is rare in a large domain, and a property's time
share is an equal part of the run whatever its attempt limit, so a test
that must see a boundary value or every one of a list of cases should
check them on every attempt rather than draw one.

### Build and Development
```bash
# Install dependencies
uv sync

# Install with dev dependencies
uv sync --group dev --group quality

# Build package
uv build

# Install local development version
uv pip install -e .
```

## Architecture Overview

Minigun is a property-based testing library organized in layers:

### Foundation
- `arbitrary.py` - The random source: a dedicated `random.Random` created
  by `seed()`. Draws take the source and return the value; `fork()` derives
  an independent child source. Reproducibility comes from seeding, parallel
  safety from forking; there is no state threading.
- `stream.py` - `Stream[T]` is a zero-argument callable returning a fresh
  iterator: lazy and re-traversable. Producers are generator functions;
  composition uses itertools (`concat`, `braid`, `map`, `filter`).

### Core Data Structures
- `shrink.py` - `Dissection[T]` (a value plus a lazy stream of shrunk
  alternatives, a rose tree), `unfold` from trimmers, and shrinkers for
  primitives. Alternatives are ordered most aggressive first, and the
  numeric shrinkers offer each alternative knowing the one before it held,
  so a first-failing-child walk is a bisection to the exact boundary.
- `cardinality.py` - Domain sizes as a saturating non-negative float
  (math.inf for unbounded), with `+`, `*`, `**`.
- `canonical.py` - `text(value)`: `repr` made the same in every process
  (set elements sorted by their own text, `random.Random` by a state
  digest, addresses elided, containers and dataclasses element by
  element). Regressions files and worker `Shown` arguments use it.

### Generation System
- `generate.py` - `Generator[T]` (a sampler `Rng -> Dissection | None` plus
  the cardinality of its domain), generators for built-in types, and
  combinators (map, bind, lazy, filter, choice). None from a sampler is a
  discard. Names avoid shadowing builtins: `ints()`, `lists()`,
  `strings()`. `rngs()` gives laws a reproducible random source (inferred
  from a `random.Random` annotation). `bind` and `lazy` report unbounded
  cardinality; `with_cardinality` overrides it. `float_range` draws its
  bounds and, when it holds zero, zero and tiny magnitudes down to 5e-324
  (`edges=False` for uniform only); `nonzero_int_range` excludes zero
  without discarding; `dates`/`datetimes` map `int_range`;
  string domains take an `alphabet`; `interleave` merges one list per
  generator in a random order keeping each list's order, shrinking the
  lists by their own generators (realigned at the first changed step)
  and toward fewer switches. `examples(gen, n, seed)` draws values for
  inspection, skipping discards. Draws never follow set iteration order
  (it differs between processes): `map_set` takes a sequence, `one_of`
  rejects sets, `subset_of` orders values by canonical text.
  `Generator` and `Dissection` are
  frozen, so both are covariant in `T`.

### Testing Framework
- `specify.py` - The DSL (`@prop`, `@context`, `conj()`, `neg()`) over a
  closed `Spec` union of `Prop | Neg | Conj` (matches end in
  `assert_never`). `resolve_all` raises `SpecificationError` for missing
  generators or duplicate descriptions before anything runs. `evaluate`
  runs every property (no short-circuit), each from a source derived from
  the run seed and its description, and emits structured `Outcome` values.
  `@prop(desc, attempts=n)` declares a property's attempts, overriding the
  domain-derived count in both `check` and budgeted runs. `select` prunes
  a spec to the properties a predicate keeps. `evaluate` is a loop over
  `leaves` (properties with their negation, in order) calling
  `evaluate_property`, then `combine` for the truth of the tree.
  A property with no counterexample fails when a `cover` requirement
  lies above the Wilson upper bound at `COVERAGE_Z` (6) of its labels;
  `Outcome` carries `labels` and `coverage`. `redraw(resolved, (seed,
  attempt))` draws a recorded attempt again by sampling and dropping the
  attempts before it (the law never draws from the property's source);
  `evaluate_property(recorded=...)` and `evaluate(recorded_for=...)`
  replay recorded draws first (`Recorded(seed, attempt, drawn)`), and a
  replayed counterexample is never judged untested by the discard
  check. A recorded draw whose `drawn_text` no longer matches `drawn`
  is stale: not replayed, listed in `Outcome.stale`, and the property
  fails. `first_arguments(resolved, seed, n)` gives the arguments of a
  run's first n kept draws (`--examples`). With `record=True`
  (`evaluate_property` and `evaluate`), `Outcome.files` holds the files
  the evaluation ran (`footprint.recording()`) and the law's own file;
  recording changes nothing drawn or found.
  Knows nothing about reporters or printing.
- `search.py` - Counterexample search: one law evaluation per candidate,
  attempts drawn in sequence from the property's source, discards
  counted, optional deadline. Shrinking keeps the kind of failure found:
  a False result only shrinks to False results, an exception only to the
  same exception type. An optional shrink deadline stops shrinking between
  candidates; the counterexample then records `minimal=False`. `on_found`
  sees the counterexample before shrinking. A law raising `Discard` (via
  `assume`/`discard`) rejects its arguments: the attempt counts as a
  discard and the shrunk alternative is skipped. `label(name)` and
  `cover(fraction, condition, name)` record into a recorder held in a
  context variable, set per attempt (nested searches keep their own);
  `Search.labels` counts tested attempts per label, without discards or
  shrink candidates. Outside a search both do nothing. `replays`
  (`Replay`: a recorded seed, attempt and the dissection drawn again)
  are evaluated before the attempts, labels unrecorded; a failing one is
  shrunk with no attempt made and its counterexample carries `seed`.
  Every counterexample keeps `path`, the arguments found and those of
  every accepted shrink step (empty when announced, before shrinking).
- `budget.py` - Attempt policy (`attempt_limit`, `baseline_attempts`): a
  finite domain is worth its coverage count, the draws that see every
  value with 99.9% confidence (bool 11, ten values 88), capped at 10000
  (1000 without a budget), which unbounded domains get. Also the
  time-sliced `TimeBudget`: no calibration; each property gets an equal
  share of the remaining time (per property, not per attempt, so
  expensive attempts over small domains are not starved), unspent time
  flows on, and every other property stops at its share once it has
  reached `MINIMUM_BASELINE` (10) evaluations, except that a property
  declaring `attempts=n` always makes all n (no deadline; the run may
  overrun). Every allowance's `shrink_deadline` is the end of the run.
  With `workers` > 1 the budget is worker time: shares come out of
  workers times the remaining time less what running properties hold
  (returned by `finished`), capped at the end of the run.
- `reporter.py` - Passive sinks over `Outcome`: `PlainReporter` (for
  `check`), `QuietReporter`, `RichReporter`, `JSONReporter`; label
  distributions (`format_distribution`) are shown by plain and rich and
  included in JSON; the
  `found_counter_example` hook announces a failure before shrinking
  (stderr in quiet and JSON modes). With `verbose`, every reporter shows
  each counterexample's shrink path (`describe_path`: only the arguments
  each step changed; JSON lists every step); the `recorded` hook says
  where a run recorded a new counterexample; the `changes` hook gets a
  selection by changes (`describe_changes`: quiet and rich print it,
  JSON adds `config.changes`). Quiet, rich and JSON show
  each failure's `reproduce_flags` (`--seed`, `--modules=`,
  `--select=`). Also the stdout encoding guard and counterexample
  formatting.
- `regressions.py` - Regressions files: JSON with a format tag and
  version (2), entries of property, seed, attempt, `drawn` (canonical
  text of the attempt's arguments, computed by drawing the attempt
  again at record time, checked on replay for staleness) and the shrunk
  arguments and exception as text (for reading; nothing is replayed
  from them).
  `load` validates strictly (`RegressionsError`), `record` dedupes by
  (property, seed, attempt) and writes through a temporary file,
  `check_properties` rejects entries naming properties a spec lacks,
  `check_modules` (called by the CLI with every candidate module of
  the test directory) rejects files of modules the runner lacks,
  `from_outcome` records only failures the run drew itself.
- `stateful.py` - State machines: `machine(initial, *commands)`,
  `command(name, run, arguments, precondition, next_state,
  postcondition)` (every function gets the arguments; `arguments` is a
  generator or a function of the model, None when the command cannot
  run). `programs(machine, max_steps)` draws programs meeting every
  precondition (a step that finds no runnable command ends the program)
  and shrinks them by chunk removal then argument shrinks, filtered to
  valid programs. `Program.run(system)` raises `ModelMismatch` at the
  first rejected postcondition; system exceptions propagate. Programs
  are equal by command names and arguments. The model must never be
  changed in place.
- `footprint.py` - Footprints: `recording()` (a `sys.monitoring` tool per
  recording, PY_START and PY_RESUME returning DISABLE, `restart_events`
  first) gives the files code ran in; `computing()` maps each function
  run while modules are imported to the modules being imported (every
  call, nearest `<module>` frame, not `__main__`; never raises, since
  it runs in every thread; functions of the interpreter's prefixes or
  without a file are disabled). Records file (format
  tag, version 2, reading 1, strict `load` raising `FootprintsError`,
  whole-file `save`), keyed by description: module, files relative to the project
  root (`project_files`: under the root, not the interpreter's prefixes,
  `.venv` or `.minigun`) and a `digest` of their contents. `update`
  merges a still-current footprint with a new recording and drops
  properties a loaded module no longer defines. `Changes` (files,
  `module_level`, `computes`) and `affected`: a property runs when it
  has no footprint, its digest changed, or its files meet a change's
  `reach` (the file; its importers when module-level; computed modules
  and their importers). The file may also hold `Imports` (`load_imports`,
  `save(..., imports)`): what importing every test module ran (modules
  with their properties, files with content and skeleton digests,
  import-time calls, import graph).
- `changes.py` - Where changes come from: `listed` (every file counts as
  module-level) and `since` (git: merge base of REF and HEAD against the
  working tree, untracked included, `--no-renames`, paths resolved from
  the top level; `ChangesError` for git missing, no repository, unknown
  ref). `module_level_changed` compares ast dumps with function bodies
  and docstrings removed. `import_graph` reads every import statement
  of project files, resolved by the imported modules' names (parent
  packages included), and `importers` is its reverse closure.
  `record_imports` makes the `Imports` record; `plan_imports` chooses
  the test modules to import before any is (`ImportPlan`: None for
  every one with `why`: module-level changes, no record, or a recorded
  file changed outside bodies since; files changed only in bodies since
  the record count as changes for imports only), and its `computes`
  (record reach, importers included) are merged into the changes
  (`with_computes`).
- `fixture.py` - Filesystem fixtures under `.minigun`; temporary paths are
  removed (read-only entries included) by the enclosing `scope()`, so
  nested runs clean only their own.

### Orchestration
- `orchestrator.py` - `run(RunConfig, modules)` for budgeted runs and
  `check(spec, seed, regressions, verbose)` for standalone checks;
  `OutputMode` selects the reporter. `RunConfig.jobs` > 1 evaluates in
  parallel, which needs a picklable `TestModule.load` per module.
  Modules hold whole specs: `RunConfig.select` prunes them in `run`
  (unmatched patterns raise), after `RunConfig.regressions` files
  (`<dir>/<module>.json`) are checked against every property. A new
  counterexample is recorded right after its outcome is reported.
  `RunConfig.footprints` records every evaluated property's
  `Outcome.files` (`evaluate_property(record=True)`, also in workers)
  into the footprints file after the run, relative to the cwd;
  `RunConfig.changes` (needs `footprints`) prunes the modules further by
  `footprint.affected`, the import graph built from `sys.modules` (when
  a change is module-level or computes). `RunConfig.unimported` (modules
  the CLI did not import, with their recorded properties) counts toward
  `considered` and `select` patterns; `RunConfig.imports` replaces the
  saved record of imports, otherwise kept. An
  empty selection runs nothing and passes; reporters get `changes`.
- `parallel.py` - Parallel evaluation in a `spawn` process pool. Workers
  rebuild the specs from the loaders and evaluate whole properties;
  outcomes are reported in sequential order (the head property live).
  Deadlines cross processes as `time.time` instants; worker temporary
  fixtures are adopted by the run's scope; counterexample arguments and
  exceptions that do not round-trip through pickle come back as `Shown`
  and `RemoteException` (shrink path arguments too); a property's
  recorded draws travel in its task and are redrawn in the worker, and
  `on_reported` sees each outcome after the reporter. A worker ends by
  running its `atexit` handlers
  and terminating its remaining child processes, from a finalizer ahead
  of the queues' (priority 10); multiprocessing would otherwise join a
  process pool a law left running and hang the run.
- `cli.py` - Command-line interface and test discovery. Modules are
  registered in `sys.modules` before execution, as submodules of a package
  per test directory (`minigun_discovered.d<digest>`, `__path__` the
  directory) so relative helper imports work; `--modules` imports only the
  selected modules (repeatable); `--select`/`-k` runs only properties
  whose descriptions contain a pattern, with unchanged draws;
  `--jobs`/`-j` sets the worker count, each worker loading modules with
  `load_test_module`; `--regressions`/`-r DIR` keeps regressions files;
  `--verbose` shows shrink paths; `--examples`/`-e N` prints each
  selected property's first arguments for a seed without running laws
  (rejects run-only flags). `--footprints`/`-f FILE`, and
  `--changed PATH...` (`-` reads stdin) or `--since REF`, exclusive and
  needing `--footprints`; changes are found before discovery, and only
  the modules of `changes.plan_imports` are imported; with `--since`,
  under `footprint.computing()` and `recording()`, and a run importing
  every module records `Imports`. Whole specs are passed to `run` with the
  selection patterns.

## Key Patterns

### Test Module Contract
Test modules in `tests/` export a module-level `spec: Spec` (typically
`spec = conj(...)`). The CLI discovers these; a module that fails to
import, or defines the retired `test()` contract, is reported as broken
and fails the run. With `--modules` only the selected modules are
imported, and a selected module without a `spec` is an error. Files
starting with an underscore are helpers, imported relatively
(`from ._support import x`); property descriptions must be unique across
all modules of a run. Modules can still be run standalone via
`if __name__ == "__main__": check(spec)`.

### Property DSL
Properties are defined with `@prop` (generators inferred from type
annotations via `get_type_hints`) plus optional `@context` (explicit
generators) and composed with `conj()` and `neg()`. `neg` distributes over
`conj` by De Morgan. Every property in a spec is evaluated and reported.
A law rejects arguments outside a multi-parameter precondition with
`assume(cond)` (counted as a discard), and `@prop(desc, attempts=n)`
declares what an expensive or statistical property is worth. A law
labels attempts with `label(name)` to report its test data distribution,
and `cover(fraction, condition, name)` makes a share of the attempts a
requirement. Self tests are laws too, so their own `label`/`cover` calls
are recorded by the search evaluating them; a test of what the calls do
outside a search runs them in a fresh `contextvars.Context()`.

### Seeded Reproducibility
Every run has a concrete integer seed, printed in the run header and on
failure. Each property draws from `property_rng(seed, desc)`, and its
attempts draw in sequence from that source, so a property's samples depend
only on the seed and its description; `--seed` replays a run exactly and
the reported attempt index identifies the failing draw. Regressions files
rest on this: an entry is just (property, seed, attempt), redrawn exactly
while the generators are unchanged. Attempts are not
forked individually: a fresh `random.Random` costs about 6 microseconds,
more than a cheap attempt.

### Time Budget
There is no calibration. `TimeBudget` hands each starting property an
`Allowance` (attempt limit plus a deadline) from the time remaining;
attempts continue past the deadline until the law has been evaluated
`MINIMUM_ATTEMPTS` (10) times (bounded by `max_attempts`), so a property
squeezed by the budget or started late under load is not starved or
reported as untested because its early attempts were discarded. A property that declares its
attempts gets no deadline and makes all of them; it still counts as one
of the properties sharing the time. The rich reporter shows a passing
property's attempts against its limit when it stopped short, and counts
such properties in the summary. Shrinking may run until the end of the
whole budget, then stops between candidates and reports the smallest
counterexample so far. `check()` uses a property's declared attempts,
else `baseline_attempts`, and no deadline for attempts or shrinking.
With `--jobs N`, N properties run at once and the budget is worker time;
worker startup and module imports come out of the budget.

### No Silent Fallbacks
Broken test modules, unknown module names, `--select` patterns matching
no property, missing test directories, duplicate property descriptions (within a spec and across the modules of
a run), missing generators and invalid arguments are hard errors
(`SpecificationError`, `ValueError`, `TypeError`), as are malformed
regressions files and entries naming a property the module does not
define (`RegressionsError`, before anything runs), as are malformed
footprints files (`FootprintsError`), selecting by changes without
`--footprints`, and git failing to find changes (`ChangesError`).
Changes that reach no property pass, saying so. A regressions
entry whose attempt no longer draws its recorded arguments (a changed
generator) fails its property. A property most of whose attempts are
discarded fails loudly. `--examples` rejects the flags of a run. Unreachable match arms use
`typing.assert_never`.

### Self-testing
`tests/` holds one module per library module plus `algebra` (end-to-end
laws) and `examples` (the tutorial examples under `docs/examples/`,
which the tutorial includes with `literalinclude`). `tests/_support.py`
models generators as programs and interprets them, so universal
properties quantify over all generators; a new generator belongs in that
model, or a shrink leaving its domain goes unnoticed. A law that needs a
git repository builds one under a temporary path with `_support.git`,
which leaves the user's git configuration out. A law that scans or
clears the fixture directories runs under `isolated_fixtures()`, since
properties may run beside it in other worker processes.

## CI

CI runs only when a `v*` tag is pushed, beside the release workflow
(not on branch pushes or pull requests). It runs the tests with coverage (60% minimum) on Linux and Windows with
Python 3.12, 3.13 and 3.14, each job limited to 15 minutes so a hung run
fails; `ruff format --check` and `ruff check` (including import sorting)
run on Linux only, as does the distribution build/install check. Scope includes the `minigun`, `tests`,
`scripts` and `docs/examples` directories. Locally, pre-commit runs ruff
at commit (fixing what it can; a changed file fails the hook) and mypy on
`minigun`, `scripts/bench` and `scripts/mutate.py` at pre-push. The hooks
run the locked tools through `uv run`, so no tool version is pinned twice;
install them with `uv run pre-commit install`.

Dependabot proposes grouped uv and GitHub Actions updates monthly. Since
CI does not run on pull requests, they are verified locally, usually by
one branch running `uv lock --upgrade` that supersedes them. Minimum
versions in `pyproject.toml` are ones the code was checked with.

## Project Configuration

- Uses uv for dependency management
- Python >=3.12 required; single runtime dependency (rich)
- Configured with ruff for linting/formatting (80 char line limit)
- mypy strict settings; `uv run mypy minigun/` must pass with no errors
- Versions are managed by hand. The version is recorded once, in
  `pyproject.toml`; `minigun.__version__` reads it from the installed
  package metadata

## Releasing

Commit messages are free-form and do not decide versions; the maintainer
chooses the bump.
Record changes under `## Unreleased` in `CHANGELOG.md` as they land.
To release:
```bash
uv version --bump patch     # or minor / major; updates pyproject.toml and uv.lock
# rename "## Unreleased" in CHANGELOG.md to "## vX.Y.Z (YYYY-MM-DD)"
# merge, then tag the merged commit on main
git tag -a vX.Y.Z -m vX.Y.Z && git push origin vX.Y.Z
```
The tag push runs `.github/workflows/release.yml`, which refuses a tag
that does not match the version or has no changelog entry, then builds,
publishes to PyPI and creates the GitHub release with that entry as notes.
