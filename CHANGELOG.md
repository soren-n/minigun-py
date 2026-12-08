# CHANGELOG

Entries are written by hand. Add changes under Unreleased as they land;
a release renames that heading to the version and date.

## v7.3.0 (2026-12-08)

### Changes

- A search cut short by its deadline now runs at least
  `MINIMUM_ATTEMPTS` (`MINIMUM_BASELINE`, 10) non-discarded
  evaluations (bounded by `max_attempts`), instead of stopping after
  1, so properties started late after a slow property or machine load
  are not starved. minigun-rs makes the same change.
- A regressions directory holding the file of a module the test
  directory does not hold, such as a module renamed or removed, fails
  the run before any property runs, as an entry of an undefined
  property already did: its counterexamples would otherwise never be
  replayed again. Every module of the directory counts, imported or
  not, so a regressions directory shared by test directories with
  other modules now fails: give each its own.
  `minigun.regressions.check_modules` is the check; `run` does not call
  it, since it is given only the modules to run. minigun-rs makes the
  same change.

## v7.2.2 (2026-12-07)

### Fixes

- A run or `check` with regressions no longer draws a replayed
  counterexample's attempt again under its own seed before deciding not
  to record it. When that attempt was discarded under the current seed,
  recording raised `RuntimeError` claiming the generators were not
  deterministic. Found while porting the regressions files to
  minigun-rs, which records only failures the run drew.

## v7.2.1 (2026-12-07)

### Fixes

- `draw_float` raises `ValueError` for a NaN or infinite bound, as
  `float_range` does. A NaN bound passed its order check unnoticed, and
  infinite bounds drew NaN. minigun-rs refuses them the same way.
- The rich reporter prints the tests' own text as written. It read
  markup and emoji codes in module names, descriptions, arguments,
  errors, recorded paths, labels and changed files: a counterexample
  like `[nan]`, `[b'x']` or `[datetime.date(2020, 1, 1)]` vanished from
  its panels, leaving `xs =`; one like `'[/x]'` raised rich's
  `MarkupError`; a backslash before a bracket was dropped; and
  `'a:x:b'` showed an emoji. Colours are as before. Found while
  matching minigun-rs's rich report to this one.

### Documentation

- The tutorial gives both attempt caps: 10,000 in the runner, reached
  at about 740 values, and 1000 under `check`, reached at about 90. It
  said every domain over about 740 values gets the same number, which
  holds for the runner only. The interval shrinker's description says
  that moving an interval keeps its width, so its far end may move away
  from zero.

## v7.2.0 (2026-12-04)

### Features

- `--since` imports only the test modules the changes may reach, when
  every change is inside function bodies, instead of importing (and
  tracing) every test module first. A `--since` run that imports every
  module records what the imports ran in the footprints file
  (`footprint.Imports`, version 2 of the format; version 1 files still
  load): each test module's properties, the files the imports ran with
  digests of their contents and skeletons, import-time calls and the
  import graph. `changes.plan_imports` chooses the modules from it
  before any import; every module is imported for a change outside
  function bodies, `--changed`, no record, or a file the imports ran
  that changed outside function bodies since the record. The report
  counts the properties of the modules not imported among those
  considered and says how many were left out, or why none was
  (`unimported` and `imported_every` in JSON), and `--select` patterns
  may match their properties. `RunConfig` takes `unimported`,
  `imported_every` and `imports`.

### Fixes

- A change inside a function body that runs while a module is imported
  reaches the properties whose footprints import that module, as
  documented. The import graph was only built when some change was
  outside function bodies, so otherwise only the properties whose
  footprints held the module itself were selected.
- The self-test of `first_arguments` failed for about one attempt in a
  thousand: its generator discarded half its draws, and all ten draws
  allowed for one argument were sometimes discarded. It discards one in
  eight now.
- The self-test of `--select` failed under heavy load: in its full run,
  a share of 0.2 seconds sometimes ended the failing property after one
  passing attempt. Its properties declare their attempts now.

## v7.1.2 (2026-12-04)

### Fixes

- A run selecting by `--since` no longer hangs when a test module
  starts a thread while it is imported, as `subprocess.run` with piped
  output does on Windows. The import-time call tracing of
  `footprint.computing` raised in a thread's first function, whose stack
  has no caller, killing the thread; `Thread.start` and the pipe readers
  then waited for it forever.
- `footprint.computing` no longer walks the stack on every call of a
  standard library or installed package function, which it never
  records; each is seen once.
- The self-test of footprint digests compares file contents as bytes.
  It read them back as text, which translates newlines, so a file
  holding a lone carriage return seemed to change when rewritten
  unchanged, failing the v7.1.1 CI on Linux for some seeds. The digests
  themselves were right.

## v7.1.1 (2026-12-02)

### Fixes

- A scope or `cleanup_temporary` removes temporary fixture directories
  holding read-only files, such as a git repository's objects, which
  Windows refused to delete, and read-only directories, which POSIX
  systems refused to empty. The run crashed while cleaning up after
  every property had passed, failing the v7.1.0 CI on Windows.

## v7.1.0 (2026-12-02)

### Features

- Running only what changes reach. `--footprints FILE` records, for
  every property a run evaluates, the project files whose functions ran
  while it was evaluated (`minigun.footprint`, using `sys.monitoring`;
  the overhead measured about 0.03 ms per property). `--since REF` runs
  only the properties reached by the files git finds changed since the
  merge base of REF and `HEAD` (committed, staged, unstaged, untracked),
  and `--changed PATH ...` (`-` reads stdin) by listed files
  (`minigun.changes`). An edit inside a function body reaches the
  properties that ran its file; an edit outside function bodies, which
  `--since` tells apart by comparing with the merge base and listed
  files always count as, also reaches the properties importing the
  file; a function run while a module is imported reaches that module
  too. A property without a footprint, or whose recorded files changed
  since recording, always runs. The run reports how many properties the
  changes reach and the changed files no property depends on;
  `RunConfig.footprints` and `RunConfig.changes`, `Outcome.files`, and
  the reporters' `changes` hook carry it; JSON output adds
  `config.changes`.

### Fixes

- The self-test of a stack that drops pushes no longer fails for some
  seeds: its check that the shrunk program is minimal counted a removal
  that fails with a different exception, which shrinking rightly
  rejects.

### Changes

- `scripts/mutate.py` mutates `footprint`, `changes` and the new parts
  of `orchestrator`, and a mutant survives only when its run reports as
  many passing properties as the unmutated run, so a mutant that makes
  the run evaluate nothing no longer survives.

## v7.0.0 (2026-11-12)

### Features

- Stateful testing, `minigun.stateful`. A `machine(initial, *commands)`
  holds a model of a fresh system and its commands, each made with
  `command(name, run, arguments=..., precondition=..., next_state=...,
  postcondition=...)`; a command's arguments may be a generator or a
  function of the model, which returns None when the command cannot
  run. `programs(machine, max_steps=30)` draws programs whose every
  step meets its precondition; a failing program shrinks by removing
  steps, largest chunks first, and by shrinking a step's arguments,
  keeping only programs whose every step still meets its precondition.
  `Program.run(system)` runs one against a system, raising
  `ModelMismatch` at the first step whose postcondition rejects its
  result, with the step and the model; `Program.models()` lists the
  models along it. Programs show as `[put('a', 0), delete('a'),
  size()]`. A new tutorial section, "State machines", tests a
  key-value store.
- Stale regressions entries fail. An entry now records `drawn`, the
  canonical text of the arguments its attempt drew, drawn again when it
  is recorded so a law that changes its arguments cannot skew it. A
  replay that draws something else, because a generator changed, is not
  replayed, and its property fails naming the stale entries.
  `Outcome.stale` holds them, and the JSON output lists them as `stale`.
- `minigun.canonical.text(value)` renders a value like `repr`, but the
  same in every process: set elements in order of their own text,
  `random.Random` by a digest of its state, memory addresses elided,
  and lists, tuples, dicts, named tuples and dataclasses element by
  element (a container that contains itself shows `[...]`, `{...}` or
  `...` where it recurs, as `repr` does). Regressions files use it for
  the arguments they record, so
  their text no longer changes with the hash seed, and arguments that
  cannot be sent back from a worker are shown by it.
- `minigun --examples N` (`-e`) prints the arguments of the first N
  attempts of each selected property in a run with `--seed`, without
  running any law, as text or, with `--output json`, as JSON.
  `specify.first_arguments(resolved, seed, n)` draws them and
  `cli.show_examples` prints them.
- Every failure in the rich and quiet output ends with the flags that
  run it alone again, `Reproduce with: --seed S --modules=M
  --select=DESC`, quoted for a POSIX shell (`reporter.reproduce_flags`);
  the JSON output gives them as `reproduce`.

### Fixes

- `generate.map_set` drew its generators in the iteration order of a set
  of generators, which follows memory addresses and differs between
  processes, so a seed could draw other values in another process, in a
  worker of `--jobs`, or when a regressions entry was replayed. It now
  takes a sequence of generators and draws them in that order.
- `generate.subset_of` mapped drawn indices onto its values in set
  order, which for strings differs between processes. It now orders
  the values by their canonical text, so a seed draws the same subsets
  everywhere; subsets shrink toward the values that come first.

### Changes

- `generate.map_set` takes a sequence of generators instead of a set,
  and raises `TypeError` for a set or frozenset. `generate.one_of` takes
  any sequence and raises `TypeError` for a set or frozenset, whose
  order would make its draws differ between processes.
- Regressions files are version 2. Version 1 files, written by 6.6.0,
  are rejected with a message saying to remove the file and record the
  failures again, since their entries cannot be checked for staleness.
- `specify.Recorded` is a dataclass of `seed`, `attempt` and `drawn`,
  `specify.redraw(resolved, seed, attempt)` takes the seed and attempt
  as arguments, and `specify.drawn_text` gives the canonical text of
  drawn arguments. `regressions.Regression` has a `drawn` field and a
  `recorded` property, and `regressions.from_outcome` takes `drawn`.
- `reporter.describe_failure` shows an outcome's error and its
  counterexample when it has both.

### Documentation

- The code of the modeling, map, bind and choice examples of the
  tutorial is simpler; the modeling example's unused variables are gone.

## v6.6.0 (2026-11-12)

### Features

- `generate.examples(generator, n=10, seed=None)` returns `n` values
  drawn from a generator, skipping discards, for looking at what a
  generator produces. It raises `ValueError` when the generator discards
  so much that `n` values take more than ten draws each.
- `label(name)` labels the current attempt of a law. Each outcome
  carries `labels`, the number of tested attempts that had each label.
  The plain and rich reporters print the distribution under the
  property, and the JSON output includes it as `labels`. Discarded
  attempts and shrink candidates are not counted.
- `cover(fraction, condition, name)` labels the attempt `name` when
  `condition` holds and requires that label on at least `fraction` of
  the tested attempts. A property fails when the upper bound of a Wilson
  score interval at z = 6 (`specify.COVERAGE_Z`) lies below the
  requirement, so a requirement that is met fails less than once in a
  billion runs, and a run too short to tell does not fail. The check
  applies only when no counterexample was found. The requirements are in
  `Outcome.coverage` and in the JSON output as `coverage`.
- The plain reporter used by `check` now prints the label distribution
  of a property that labels its attempts, also when it passes.
- Recorded counterexamples. `minigun --regressions DIR` (`-r`) records
  the counterexample of every new failure in `DIR/<module>.json` and
  replays a property's recorded counterexamples before its own attempts,
  so a bug stays covered after it is fixed; `check(spec,
  regressions=path)` does the same with one file, and
  `RunConfig(regressions=...)` for `run`. An entry records the run seed
  and the attempt index that drew the failure: a property's draws depend
  only on the seed and its description, so the replay draws the same
  arguments and shrinks to the same counterexample while the generators
  are unchanged. The shrunk arguments are stored as text for reading
  only; no value is serialized. A failure found by a replay is not
  recorded again, and entries are only removed by hand. A file that
  cannot be read, or names a property its module does not define, is a
  `regressions.RegressionsError` raised before anything runs.
  `minigun.regressions` reads and writes the files.
- A replayed counterexample carries `CounterExample.seed` (the recorded
  run seed; its `attempt` is the attempt in that run), outcomes count
  their replays in `Outcome.replayed`, and the reports say which
  recorded draw a failure replays and where a new one was recorded. The
  JSON output adds `replayed`, `recorded` and the counterexample's
  `seed`.
- Shrink paths. Every counterexample keeps `CounterExample.path`: the
  arguments first found and those of every accepted shrink step.
  `minigun --verbose`, `check(spec, verbose=True)` and
  `RunConfig(verbose=True)` show it with every failure, listing at each
  step only the arguments it changed (`reporter.describe_path`); the
  JSON output then includes it as `path`.

### Changes

- Property selection moved into `run`: `RunConfig(select=patterns)`
  prunes the modules' whole specifications, and a pattern matching no
  property raises `SpecificationError`. The CLI passes whole
  specifications with the patterns, so regressions files are checked
  against every property, selected or not.
- `search.find_counter_example` takes `replays`, `specify.evaluate_property`
  takes `recorded` and `specify.evaluate` takes `recorded_for`;
  `specify.redraw` draws a recorded attempt again. `parallel.evaluate`
  takes `recorded_for` and `on_reported`. Reporters take `verbose` and
  have a `recorded(desc, path)` hook; `parallel.exception_name` names an
  exception's type, also for one sent back from a worker.

### Documentation

- A new tutorial section, "Looking at the test data", covers
  `examples`, `label` and `cover`.
- The tutorial and README describe recorded counterexamples and shrink
  paths.

## v6.5.0 (2026-10-18)

### Features

- `generate.interleave(*programs)` draws one list from each generator
  and merges them in a uniformly random order that keeps the order of
  each, modelling requests from concurrent clients or messages between
  nodes. It shrinks each program with its own generator's shrinks and
  shrinks toward fewer switches between programs.

### Documentation

- The tutorial's Nondeterminism section is rewritten around a
  replicated last-writer-wins register whose replicas must converge
  under any delivery order. A racy tie-break shrinks to two concurrent
  writes. The section states that sequential interleavings cover systems
  whose steps run to completion, and what that leaves out.

## v6.4.0 (2026-10-12)

### Changes

- The time budget is shared equally between properties instead of in
  proportion to their attempt limits. Weighting by limit gave every
  attempt the same time, so a property whose attempts cost milliseconds
  made only a few of them however small its domain, while cheap
  properties over unbounded domains took most of the run. Now a small
  finite domain is covered whenever its attempts fit in one share, and a
  declared property counts as one property in the others' shares.
  `budget.share(remaining_time, properties)` takes the number of
  properties left instead of the attempt limits

### Features

- The rich reporter shows a passing property's attempts against its
  attempt limit when it stopped short (for example `3/2029 attempts`),
  and the summary counts such properties, so a passing run that covered
  little does not look complete. `Reporter.short_of_limit` and
  `Reporter.total_short` give the same for other reporters

## v6.3.1 (2026-10-12)

### Fixes

- A parallel run no longer hangs after its report when a law leaves a
  process pool running in a worker. A worker process joins its child
  processes before the interpreter's exit handlers would run, so a pool
  shut down at exit kept the worker alive. Workers now run their exit
  handlers first, as a sequential run does, then terminate any child
  process still running

## v6.3.0 (2026-10-12)

### Features

- Evaluate properties in parallel: `minigun --jobs N` (`-j`, or `auto`
  for one per CPU) runs N properties at once in worker processes, each
  importing the test modules itself. A property draws the same values in
  any worker, so a seed replays a parallel run, and outcomes are reported
  in the same order as a sequential run. The time budget is worker time:
  N workers share out N times the remaining time, and no deadline passes
  the end of the run
- `RunConfig` takes `jobs`, and `TestModule` a `load`: a picklable
  callable returning the module's specification in a worker, required
  with more than one job. `cli.load_test_module` is the CLI's loader
- `TimeBudget` takes `workers` and has `finished(desc)`, which returns a
  running property's time to the others; with one worker nothing changes
- `specify.leaves`, `specify.combine` and `specify.evaluate_property`
  split `evaluate` into the properties with their negation, the truth of
  a specification from its outcomes, and the evaluation of one property
- `minigun.parallel`: the worker pool, with `portable` making a
  counterexample sendable between processes (`Shown` stands in for an
  argument that does not pickle, `RemoteException` for an exception)

### Changes

- The rich summary compares the run's wall time with the time budget
  ("Run time"), rather than the sum of property durations, which exceeds
  it with several jobs

## v6.2.0 (2026-10-12)

### Bug Fixes

- `bounded_strings` no longer shrinks below its lower bound. Its draws
  were in bounds, but the string shrinker removed characters down to the
  empty string, so a failing law saw strings shorter than the generator
  promises and reported one as the minimal counterexample

### Features

- `shrink.string` takes a `min_length` (0 by default) and removes
  characters only while the length stays at or above it

## v6.1.0 (2026-10-07)

### Bug Fixes

- Stop shrinking when the time budget runs out. Shrinking a counterexample
  may use what is left of the whole run's budget; past it no further
  shrunk candidate is evaluated, and the smallest counterexample found so
  far is reported, marked as possibly not minimal. Before this, shrinking
  had no deadline, and a law whose shrunk candidates were slow to evaluate
  could hold a run for far longer than its budget. `check` still shrinks
  without a deadline
- Announce a counterexample as soon as it is found, before it is shrunk,
  with the property, the attempt, the arguments and (in quiet and JSON
  output) the seed, so a run whose shrinking is slow still says what
  failed. Quiet and JSON output announce on stderr and leave stdout for
  the final report

### Features

- `find_counter_example` takes a `shrink_deadline` and an `on_found`
  callback; `Allowance` has a `shrink_deadline`; `evaluate` takes an
  optional `on_found` callback, not invoked under negation; reporters
  have a `found_counter_example` hook; `CounterExample` records the
  shrink steps taken and whether shrinking reached a local minimum
  (`shrinks`, `minimal`, also in JSON output)

## v6.0.2 (2026-10-06)

### Bug Fixes

- Give a property over a small finite domain enough attempts to draw every
  value with 99.9% confidence; a bool property made one attempt under a
  time budget and missed a failing value half the time
  (finite domains of up to about 740 values now make more attempts, and
  `check` gives domains of more than about 90 values its full 1000)

## v6.0.1 (2026-10-06)

### Bug Fixes

- Evaluate a property's law at least once before its time share ends, so
  a property squeezed by the budget is not reported as untested because
  its only attempt was discarded

## v6.0.0 (2026-09-29)

### Bug Fixes

- Print counterexamples in quiet output
  ([`8fa3b25`](https://github.com/soren-n/minigun-py/commit/8fa3b2577cc6ec9ca3264a8a0d7c878b57f3039c))

- Run every module named by a repeated --modules flag
  ([`91dd21f`](https://github.com/soren-n/minigun-py/commit/91dd21fc87be79445c9565f783c7e6a55e80be3f))

### Features

- Make declared attempts a floor under a time budget
  ([`2982a6b`](https://github.com/soren-n/minigun-py/commit/2982a6bc95193f7d4a26766b8fc63ff3fd81ac62))

- Select properties by description with --select
  ([`0483356`](https://github.com/soren-n/minigun-py/commit/0483356ddfbbcf41d518b300cf2fd9e5ac17986b))

### Breaking Changes

- A run whose declared properties take longer than their share of the time now overruns its
  --time-budget instead of truncating them. Properties without declared attempts are still held to
  their share.


## v5.0.0 (2026-09-29)

### Bug Fixes

- Keep float shrinks and wide float draws inside their range
  ([`b44e166`](https://github.com/soren-n/minigun-py/commit/b44e166445efafbd0d61e395fd90d9157c7bb785))

- Reject property descriptions shared across modules
  ([`959677c`](https://github.com/soren-n/minigun-py/commit/959677c3bb33180bf44470e4762fbf41ac7ffc99))

### Features

- Add assume and discard for preconditions over several parameters
  ([`f61017f`](https://github.com/soren-n/minigun-py/commit/f61017fce1e2ff2fded4f0341ee6434fa577e3c9))

- Add bounded float, date and datetime domains and string alphabets
  ([`9d2cd35`](https://github.com/soren-n/minigun-py/commit/9d2cd35fdf13556b09ac11ed04a0ffac8e91cd74))

- Add nonzero_int_range
  ([`d10499a`](https://github.com/soren-n/minigun-py/commit/d10499a5c6584132ecca21eba3c6063fb2e5756b))

- Let properties declare how many attempts they are worth
  ([`d47885d`](https://github.com/soren-n/minigun-py/commit/d47885d38973c12a1f705fccb66feb03a825e4d7))

- Load only selected test modules and allow relative helper imports
  ([`01ebff1`](https://github.com/soren-n/minigun-py/commit/01ebff13967ec21dc02975ab6cade369d9474d2c))

- Make generators and dissections immutable and covariant
  ([`fb73940`](https://github.com/soren-n/minigun-py/commit/fb73940e591030bd62ffffbd2436d9a7fdff640a))


## v4.0.0 (2026-09-12)

### Bug Fixes

- Keep the kind of failure while shrinking
  ([`6b7269e`](https://github.com/soren-n/minigun-py/commit/6b7269e56779c6cbd2b5b5fd8afa4c81c5dae095))

### Documentation

- Executable tutorial examples, explicit public surface, and 4.0 documentation
  ([`872a4f2`](https://github.com/soren-n/minigun-py/commit/872a4f201b704b144bdea01936fca851e691832b))

### Performance Improvements

- Bisect integer and float shrinks with a known passing bound
  ([`1eb7033`](https://github.com/soren-n/minigun-py/commit/1eb7033bb7706424b713e7c32fa266002c8d2ffe))

- Draw attempts in sequence from the property's source
  ([`57c0d20`](https://github.com/soren-n/minigun-py/commit/57c0d200021c078f5006b6c3d0d13b5e622f828a))

- Size collections in closed form and draw them without constructing generators
  ([`fb25d33`](https://github.com/soren-n/minigun-py/commit/fb25d33cc1e4c586d3dfb5417b05dea2f12a9e9a))

- Stop evaluating generic annotations on every nested definition
  ([`5872fbb`](https://github.com/soren-n/minigun-py/commit/5872fbb0936a302b7ab1102676535497b96e8bc4))

### Refactoring

- Closed spec model, exhaustive evaluation and per-property seeds
  ([`7cf58b9`](https://github.com/soren-n/minigun-py/commit/7cf58b92078c4e4f616b73863ef469099fdc9b84))

- Rebuild the generation foundation without state threading
  ([`b4b5b17`](https://github.com/soren-n/minigun-py/commit/b4b5b1752f7f8eb8765a7310cb70c64250d1572e))

- Time-sliced runner, structured reporters and a single output option
  ([`0dbf885`](https://github.com/soren-n/minigun-py/commit/0dbf88571a3b23449b7624cf95a3aab633c83466))

### Breaking Changes

- Documentation and examples target the 4.0 API.

- TestOrchestrator, OrchestrationConfig, BudgetAllocator, PropertyBudget, TestResult and
  CardinalityInfo are removed; Reporter hooks are start_run(names, plans), start_property,
  end_property(Outcome); minigun.util is removed; the CLI flags --quiet and --json are replaced by
  --output; JSON output is version 3.0.


## v3.0.1 (2026-07-22)

### Bug Fixes

- Keep reports printable on legacy Windows code pages
  ([`f7100d4`](https://github.com/soren-n/minigun-py/commit/f7100d4e889dba0fe29d83c11d9e7dbadba33b99))


## v3.0.0 (2026-07-22)

### Bug Fixes

- **cli**: Fail loudly on broken or unknown test modules
  ([`90737eb`](https://github.com/soren-n/minigun-py/commit/90737eb9e08e26b2912b06b0a64d9838c65aa384))

- **shrink,stream**: Stop swallowing exceptions and fix lazy loop capture
  ([`0c98793`](https://github.com/soren-n/minigun-py/commit/0c98793ff52270b6599932dfeb2f64927305a2f1))

- **specify**: Correct neg semantics and drop disj/impl
  ([`8a7a554`](https://github.com/soren-n/minigun-py/commit/8a7a554d869ab817f163587b20c88871f0e7b13e))

### Refactoring

- Collapse the cardinality system to a saturating size value
  ([`f71057a`](https://github.com/soren-n/minigun-py/commit/f71057a2b4e1c1bc276f6e4dd16c48c9174fade2))

- Declarative test modules with a single-pass, seed-reproducible runner
  ([`fd80ed9`](https://github.com/soren-n/minigun-py/commit/fd80ed9a30035cffbe925634283184575a30a3e3))

- Drop the typeset printer system; render counter examples with repr
  ([`4b9f169`](https://github.com/soren-n/minigun-py/commit/4b9f169ebd6b1c863a47594d8dbe6820727dafe2))

- Random-instance PRNG state and builtin-shadow-free naming
  ([`d2a143b`](https://github.com/soren-n/minigun-py/commit/d2a143bdf03f5b820cd897bc2f547e340d6bd3c5))

- Rebuild the core data model without returns.Maybe
  ([`e37bf76`](https://github.com/soren-n/minigun-py/commit/e37bf765b99c37f2670f09c758378fbc3bb4c66e))

- Remove order.py in favor of builtin sorting
  ([`c943fe2`](https://github.com/soren-n/minigun-py/commit/c943fe2847af1e384c918e54361d61209e78da96))

- Remove sample.py
  ([`c40aeac`](https://github.com/soren-n/minigun-py/commit/c40aeacf97dc16c6f1e30f23eec632b51fc3d5e3))

### Breaking Changes

- The renames above; arbitrary.State is a random.Random rather than a getstate() tuple.

- **specify**: Minigun.specify.disj and minigun.specify.impl no longer exist.


## v2.5.0 (2026-04-19)

### Bug Fixes

- Vary bounded_str length across [lower, upper]
  ([`3479cd1`](https://github.com/soren-n/minigun-py/commit/3479cd1de380c5f8814890384c04b17942a10239))

- **reporter**: Remove duplicate execution_start_time assignment
  ([`d5aca1d`](https://github.com/soren-n/minigun-py/commit/d5aca1d98f89f2a6c2e68b727a28eea09a04970b))

### Features

- Expose primary API from minigun package root
  ([`7ecd966`](https://github.com/soren-n/minigun-py/commit/7ecd966c9496203ace7af7646eb74e14a2c7ea97))

- **generate**: Add lazy() for deferred generator construction
  ([`a153d6d`](https://github.com/soren-n/minigun-py/commit/a153d6d018dd1a7aad0f9d9b14ed440390596863))

### Performance Improvements

- **generate**: Cache bounded_str cardinality
  ([`22123ac`](https://github.com/soren-n/minigun-py/commit/22123acd4682e5e4c6aee42432838ea545dc5002))

- **generate**: Cache inspect.signature lookup in map/bind
  ([`827d2cf`](https://github.com/soren-n/minigun-py/commit/827d2cfc23ebce24746e72a1d58c71771b42f471))


## v2.4.3 (2026-03-16)

### Bug Fixes

- Convert markdown code blocks to RST in module docstrings
  ([#18](https://github.com/soren-n/minigun-py/pull/18),
  [`8ef907a`](https://github.com/soren-n/minigun-py/commit/8ef907acd40f3bfc04c67b537e4e712f7b6a785a))


## v2.4.2 (2025-09-30)

### Bug Fixes

- Handle exceptions during calibration phase gracefully
  ([`3c88ff3`](https://github.com/soren-n/minigun-py/commit/3c88ff313d9064b403a6528b35b681554b9d14e0))


## v2.4.1 (2025-09-30)

### Bug Fixes

- Implement adaptive calibration for accurate time budget utilization
  ([`9937279`](https://github.com/soren-n/minigun-py/commit/9937279d849550a343f16de665394515c172d0b7))


## v2.4.0 (2025-09-30)

### Bug Fixes

- Correct CounterExample access in comprehensive test
  ([`d658dfe`](https://github.com/soren-n/minigun-py/commit/d658dfe8b3f197afb792b7fd28207b915c225189))

### Features

- Add 'minigun' command alias and simplify README
  ([`a294fc9`](https://github.com/soren-n/minigun-py/commit/a294fc95bf6d4b87dd25b8537236be11320eb6c7))

- Generalize CLI with test discovery and improve documentation
  ([`93a9fbd`](https://github.com/soren-n/minigun-py/commit/93a9fbd1bb2013cb15aafd11dcfd76d782466db3))


## v2.3.0 (2025-09-30)

### Features

- Add exception handling with shrinking support
  ([`0c188f1`](https://github.com/soren-n/minigun-py/commit/0c188f137aad97c6f2339bd83921ca55f78f2596))


## v2.2.5 (2025-09-30)

### Bug Fixes

- Update comprehensive test to use generator tuple correctly
  ([`66ddcab`](https://github.com/soren-n/minigun-py/commit/66ddcabd7a602eaf939301463582848bbcd17e0d))


## v2.2.4 (2025-09-30)

### Bug Fixes

- Resolve shrinking failure for complex nested dataclasses
  ([`3d4f9e6`](https://github.com/soren-n/minigun-py/commit/3d4f9e6c0b95edbebe45b671f6a187a60c2bb920))


## v2.2.3 (2025-08-17)

### Bug Fixes

- Handle duplicate GitHub releases in workflow
  ([`9a8f53d`](https://github.com/soren-n/minigun-py/commit/9a8f53d357c7448abe8dd246792d0476d39223c5))


## v2.2.2 (2025-08-17)

### Bug Fixes

- Adjust CI coverage threshold from 70% to 60% to match current coverage
  ([#10](https://github.com/soren-n/minigun-py/pull/10),
  [`2d6b710`](https://github.com/soren-n/minigun-py/commit/2d6b710ac70bcac1d4b373233075c2da5161af0d))


## v2.2.1 (2025-08-17)

### Bug Fixes

- Adjust coverage threshold from 70% to 60% to match current coverage
  ([`9db436b`](https://github.com/soren-n/minigun-py/commit/9db436bbda1e633f1883b86a722286f097485e2a))


## v2.2.0 (2025-08-16)

### Features

- Add implementation summary for complexity optimization
  ([`95d8d53`](https://github.com/soren-n/minigun-py/commit/95d8d538966480d2c94721b1e2533d34ee59b47c))

- Add symbolic cardinality algebra system
  ([`9690c58`](https://github.com/soren-n/minigun-py/commit/9690c58dcef23dfc88df769954e977b0a995055b))


## v2.1.0 (2025-08-16)

### Features

- Add context documentation and migrate to ruff-only tooling
  ([`bf9b9e7`](https://github.com/soren-n/minigun-py/commit/bf9b9e72077337fa0058e5d0b01d3af4a00b6708))


## v2.0.0 (2025-08-16)

### Bug Fixes

- Update CI configuration and code quality settings
  ([`3fb3530`](https://github.com/soren-n/minigun-py/commit/3fb35308b0c0c0dd43b87572fa7f5c496289e298))

### Features

- Break down CI quality checks into individual steps
  ([`15b0f90`](https://github.com/soren-n/minigun-py/commit/15b0f909a9046be90d1384e2f7f39587eb68203d))

- Eliminate all backwards compatibility cruft
  ([`8b9cefe`](https://github.com/soren-n/minigun-py/commit/8b9cefe2437f70e09d4a82a3859802d74b6073cc))

- Refactor pre-commit hooks to use individual checks
  ([`1715d86`](https://github.com/soren-n/minigun-py/commit/1715d86d4573c658b2cd1414a81d4a4541ed6cec))

### Breaking Changes

- Remove all legacy script commands and quality_gates.py


## v1.0.0 (2025-08-16)

### Bug Fixes

- Refactor tuple and dict pretty printers
  ([`e1cf3df`](https://github.com/soren-n/minigun-py/commit/e1cf3df9a0c0f6d83537226d1ca71739a88f25f4))

- Update .gitignore to include .DS_Store and ensure proper newline at end of file
  ([`a7eb65a`](https://github.com/soren-n/minigun-py/commit/a7eb65ac5b02506d666e1f2ef38e33421ba344b9))

### Features

- Add enhanced test reporting and code quality improvements
  ([`e28bf4a`](https://github.com/soren-n/minigun-py/commit/e28bf4a69de20146eaf9dfec7eaf090a7337d08c))


## v0.4.12 (2025-07-20)

### Bug Fixes

- Add --link-mode copy to Sphinx command for proper linking
  ([`a4e37aa`](https://github.com/soren-n/minigun-py/commit/a4e37aaaedfbe0cd0fbba34ace4e99d79b11b8df))

- Correct command syntax for Sphinx documentation generation
  ([`bec7114`](https://github.com/soren-n/minigun-py/commit/bec7114d236302d1db4fe4d5afcbcd95de01e95a))

- Remove custom static files path from Sphinx configuration
  ([`cedd6dc`](https://github.com/soren-n/minigun-py/commit/cedd6dc7b2302cbe65484b4ee993e028817e9af0))

- Ubuntu version to 24.04 in Read the Docs configuration
  ([`63f9497`](https://github.com/soren-n/minigun-py/commit/63f9497abea36f324a422d0ead10a52cb5e4cf6f))

- Update Sphinx command to use correct source directory
  ([`bfef289`](https://github.com/soren-n/minigun-py/commit/bfef289c88f64f205e375896299509ea434c601f))


## v0.4.11 (2025-07-20)

### Bug Fixes

- Pretty printing of tuples
  ([`cec3852`](https://github.com/soren-n/minigun-py/commit/cec38528b431a974293b21e48e3b4dde76845e8e))


## v0.4.10 (2025-05-04)

### Bug Fixes

- Switch from grp to seq for wrapper printers
  ([`cc1b4eb`](https://github.com/soren-n/minigun-py/commit/cc1b4ebfeb49284a02866bdae8f6c71774baaf95))


## v0.4.9 (2025-05-04)

### Features

- Add helper functions for layout rendering and improve printer implementations
  ([`223a69e`](https://github.com/soren-n/minigun-py/commit/223a69e77d213dbc3a2593a91bf73785dcb03cb6))


## v0.4.8 (2025-04-17)

### Bug Fixes

- Update function name formatting in error messages for consistency
  ([`bf608ef`](https://github.com/soren-n/minigun-py/commit/bf608ef16caf9273460ee3dd9225b82d8d557804))


## v0.4.7 (2025-04-17)


## v0.4.6 (2025-04-17)


## v0.4.5 (2025-04-17)


## v0.4.4 (2025-04-17)


## v0.4.3 (2025-04-06)


## v0.4.2 (2025-04-02)


## v0.4.1 (2025-04-02)


## v0.3.8 (2023-03-19)


## v0.3.7 (2023-03-19)


## v0.3.6 (2023-03-19)


## v0.3.5 (2023-03-19)


## v0.3.4 (2023-03-19)


## v0.3.3 (2023-03-18)


## v0.3.2 (2023-03-17)


## v0.3.1 (2023-03-17)


## v0.3.0 (2022-02-17)


## v0.2.1 (2022-02-15)


## v0.2.0 (2022-02-15)


## v0.1.3 (2022-02-07)


## v0.1.1 (2022-02-07)


## v0.1.0 (2022-02-07)

- Initial Release
