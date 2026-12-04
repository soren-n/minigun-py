"""Properties of specifications and their evaluation, modeled as trees."""

import random
import time
from dataclasses import dataclass
from typing import Any, assert_never

import minigun.generate as g
import minigun.search as s
import minigun.specify as sp
from minigun import assume, check
from minigun.specify import Spec, conj, context, neg, prop

###############################################################################
# Trees of constant properties
###############################################################################


@dataclass(frozen=True)
class Leaf:
    holds: bool


@dataclass(frozen=True)
class Not:
    inner: "Tree"


@dataclass(frozen=True)
class And:
    items: tuple["Tree", ...]


type Tree = Leaf | Not | And


def _sized(depth: int) -> g.Generator[Tree]:
    leaf: g.Generator[Tree] = g.map(Leaf, g.bools())
    if depth == 0:
        return leaf
    sub = _sized(depth - 1)

    def _and(items: list[Tree]) -> Tree:
        return And(tuple(items))

    return g.weighted_choice(
        (2, leaf),
        (1, g.map(Not, sub)),
        (2, g.map(_and, g.bounded_lists(0, 3, sub))),
    )


def trees() -> g.Generator[Tree]:
    return _sized(3)


def truth(tree: Tree) -> bool:
    match tree:
        case Leaf(holds):
            return holds
        case Not(inner):
            return not truth(inner)
        case And(items):
            return all(truth(item) for item in items)
        case _:
            assert_never(tree)


def expected_outcomes(tree: Tree, negated: bool = False) -> list[bool]:
    """Whether each leaf, in order, holds under its negation parity."""
    match tree:
        case Leaf(holds):
            return [holds != negated]
        case Not(inner):
            return expected_outcomes(inner, not negated)
        case And(items):
            return [
                outcome
                for item in items
                for outcome in expected_outcomes(item, negated)
            ]
        case _:
            assert_never(tree)


def build(tree: Tree) -> Spec:
    counter = 0

    def _build(node: Tree) -> Spec:
        nonlocal counter
        match node:
            case Leaf(holds):
                counter += 1

                @prop(f"leaf {counter}")
                def _leaf(x: int) -> bool:
                    # Labels that depend on the draws, so outcomes compared
                    # by stable() also compare what was drawn; the
                    # requirement is too small for a few attempts to miss.
                    sp.label(f"r{x % 3}")
                    sp.cover(0.01, x % 2 == 0, "even")
                    return holds

                return _leaf
            case Not(inner):
                return neg(_build(inner))
            case And(items):
                return conj(*[_build(item) for item in items])
            case _:
                assert_never(node)

    return _build(tree)


def stable(outcome: sp.Outcome) -> tuple[Any, ...]:
    """An outcome without its wall-clock duration."""
    return (
        outcome.desc,
        outcome.negated,
        outcome.holds,
        outcome.attempts,
        outcome.discards,
        outcome.counter_example,
        outcome.error,
        outcome.labels,
        outcome.coverage,
    )


def run(
    spec: Spec, seed: int, attempts: int = 5
) -> tuple[bool, list[sp.Outcome]]:
    outcomes: list[sp.Outcome] = []
    holds = sp.evaluate(
        seed,
        spec,
        lambda resolved: sp.Allowance(attempts),
        lambda p: None,
        outcomes.append,
    )
    return holds, outcomes


###############################################################################
# Evaluation of trees
###############################################################################


@context(trees())
@prop("evaluation agrees with the tree's truth value")
def _truth(tree: Tree, seed: int) -> bool:
    holds, _ = run(build(tree), seed)
    return holds == truth(tree)


@context(trees())
@prop("every property is reported exactly once, in order")
def _exhaustive(tree: Tree, seed: int) -> bool:
    _, outcomes = run(build(tree), seed)
    expected = expected_outcomes(tree)
    return [outcome.holds for outcome in outcomes] == expected and [
        outcome.desc for outcome in outcomes
    ] == [f"leaf {index}" for index in range(1, len(expected) + 1)]


@context(trees())
@prop("selection keeps exactly the chosen properties, each as it was judged")
def _select(tree: Tree, seed: int, rng: random.Random) -> bool:
    spec = build(tree)
    descs = [p.desc for p in sp.collect(spec)]
    chosen = {desc for desc in descs if rng.random() < 0.5}
    selected = sp.select(spec, lambda p: p.desc in chosen)
    if selected is None:
        return not chosen
    _, outcomes = run(selected, seed)
    _, whole = run(spec, seed)
    expected = [
        holds
        for desc, holds in zip(descs, expected_outcomes(tree), strict=True)
        if desc in chosen
    ]
    # A selected property draws what it draws in the whole run, so its
    # outcome, labels included, is the same.
    return (
        [o.desc for o in outcomes] == [desc for desc in descs if desc in chosen]
        and [o.holds for o in outcomes] == expected
        and [stable(o) for o in outcomes]
        == [stable(o) for o in whole if o.desc in chosen]
    )


@prop("an expected counterexample that is not found is reported as such")
def _neg_unmet(seed: int) -> bool:
    @prop("always holds")
    def _holds(x: int) -> bool:
        return True

    _, outcomes = run(neg(_holds), seed)
    outcome = outcomes[0]
    return (
        outcome.negated
        and not outcome.holds
        and outcome.error is not None
        and "expected" in outcome.error
    )


@context(trees())
@prop("counterexamples are announced only when they make a property fail")
def _announced(tree: Tree, seed: int) -> bool:
    found: list[tuple[str, s.CounterExample]] = []
    outcomes: list[sp.Outcome] = []
    sp.evaluate(
        seed,
        build(tree),
        lambda resolved: sp.Allowance(5),
        lambda p: None,
        outcomes.append,
        lambda p, example: found.append((p.desc, example)),
    )
    failed = [
        o for o in outcomes if o.counter_example is not None and not o.negated
    ]
    return [desc for desc, _ in found] == [o.desc for o in failed] and all(
        example.attempt == o.counter_example.attempt
        for (_, example), o in zip(found, failed, strict=True)
        if o.counter_example is not None
    )


###############################################################################
# The pieces of evaluation
###############################################################################


def parities(tree: Tree, negated: bool = False) -> list[bool]:
    """Whether each leaf, in order, is under an odd number of negations."""
    match tree:
        case Leaf():
            return [negated]
        case Not(inner):
            return parities(inner, not negated)
        case And(items):
            return [
                parity for item in items for parity in parities(item, negated)
            ]
        case _:
            assert_never(tree)


def relabel(tree: Tree, values: list[bool]) -> Tree:
    """The tree with its leaves, in order, holding the given values."""
    remaining = iter(values)

    def _relabel(node: Tree) -> Tree:
        match node:
            case Leaf():
                return Leaf(next(remaining))
            case Not(inner):
                return Not(_relabel(inner))
            case And(items):
                return And(tuple(_relabel(item) for item in items))
            case _:
                assert_never(node)

    return _relabel(tree)


@context(trees())
@prop("leaves lists the collected properties, each with its negation parity")
def _leaves(tree: Tree) -> bool:
    spec = build(tree)
    leaves = sp.leaves(spec)
    return [p for p, _ in leaves] == sp.collect(spec) and [
        negated for _, negated in leaves
    ] == parities(tree)


@context(trees())
@prop("combine computes the truth of a tree from its properties' outcomes")
def _combine(tree: Tree, seed: int, rng: random.Random) -> bool:
    spec = build(tree)
    holds, outcomes = run(spec, seed)
    reported = {o.desc: o.holds for o in outcomes}
    if sp.combine(spec, reported.__getitem__) != holds:
        return False
    # Drawn outcomes: a property's outcome under negation holds when its
    # law fails, so the model's leaf holds the outcome flipped by parity.
    descs = [p.desc for p in sp.collect(spec)]
    drawn = {desc: rng.random() < 0.5 for desc in descs}
    laws = [
        drawn[desc] != negated
        for desc, negated in zip(descs, parities(tree), strict=True)
    ]
    return sp.combine(spec, drawn.__getitem__) == truth(relabel(tree, laws))


@context(trees())
@prop("evaluate_property reports what evaluate does, announcing no negation")
def _evaluate_property(tree: Tree, seed: int) -> bool:
    spec = build(tree)
    _, expected = run(spec, seed)
    found: list[str] = []
    outcomes = []
    for p, negated in sp.leaves(spec):
        outcome = sp.evaluate_property(
            seed,
            sp.resolve(p),
            negated,
            sp.Allowance(5),
            lambda example, desc=p.desc: found.append(desc),
        )
        outcomes.append(outcome)
    failed = [
        o.desc
        for o in outcomes
        if o.counter_example is not None and not o.negated
    ]
    return found == failed and [stable(o) for o in outcomes] == [
        stable(o) for o in expected
    ]


###############################################################################
# Reproducibility and independence
###############################################################################


def _threshold_prop(desc: str, threshold: int) -> Spec:
    @prop(desc)
    def _below(x: int) -> bool:
        sp.label("low" if x < threshold // 2 else "high")
        return x < threshold

    return _below


@context(g.int_range(0, 1000))
@prop("evaluation is a function of the seed")
def _reproducible(threshold: int, seed: int) -> bool:
    spec = _threshold_prop("threshold", threshold)
    first_holds, first = run(spec, seed, 50)
    second_holds, second = run(spec, seed, 50)
    return first_holds == second_holds and [stable(o) for o in first] == [
        stable(o) for o in second
    ]


@context(g.int_range(1, 20), g.int_range(1, 20))
@prop("a property's outcome does not depend on its neighbours' allowances")
def _independent(first_attempts: int, second_attempts: int, seed: int) -> bool:
    def _run(neighbour_attempts: int) -> sp.Outcome:
        outcomes: list[sp.Outcome] = []
        sp.evaluate(
            seed,
            conj(
                _threshold_prop("neighbour", 0), _threshold_prop("subject", 100)
            ),
            lambda resolved: sp.Allowance(
                neighbour_attempts if resolved.prop.desc == "neighbour" else 50
            ),
            lambda p: None,
            outcomes.append,
        )
        return outcomes[1]

    return stable(_run(first_attempts)) == stable(_run(second_attempts))


@prop("the reported attempt index reproduces the counterexample")
def _attempt_index(seed: int) -> bool:
    spec = _threshold_prop("threshold", 100)
    _, outcomes = run(spec, seed, 50)
    example = outcomes[0].counter_example
    if example is None:
        return True
    rng = sp.property_rng(seed, "threshold")
    for _ in range(example.attempt):
        rng.getrandbits(64)
    _, replay = run(spec, seed, example.attempt + 1)
    return replay[0].counter_example == example


###############################################################################
# Discards
###############################################################################


@prop("a property whose generator rejects everything fails loudly")
def _discards(seed: int) -> bool:
    @context(g.filter(lambda x: False, g.ints()))
    @prop("never tested")
    def _never(x: int) -> bool:
        return True

    holds, outcomes = run(_never, seed)
    outcome = outcomes[0]
    return (
        not holds
        and outcome.error is not None
        and "discarded" in outcome.error
        and outcome.discards == outcome.attempts
    )


@prop("a property whose law rejects everything fails loudly")
def _assumptions(seed: int) -> bool:
    @prop("never accepted")
    def _never(x: int) -> bool:
        sp.assume(False)
        return True

    holds, outcomes = run(_never, seed)
    outcome = outcomes[0]
    return (
        not holds
        and outcome.error is not None
        and "discarded" in outcome.error
        and outcome.discards == outcome.attempts
    )


@context(g.int_range(1, 50), g.int_range(0, 50))
@prop("a property fails for discards exactly above the discard ratio")
def _discard_ratio(attempts: int, discarded: int, seed: int) -> bool:
    assume(discarded <= attempts)
    calls = 0

    @prop("partly discarded")
    def _partly(x: int) -> bool:
        nonlocal calls
        calls += 1
        sp.assume(calls > discarded)
        return True

    holds, outcomes = run(_partly, seed, attempts)
    tested = discarded < attempts
    within = discarded <= sp.MAX_DISCARD_RATIO * attempts
    return holds == (tested and within) and outcomes[0].discards == discarded


@context(trees())
@prop("reported durations lie within the wall time of the evaluation")
def _durations(tree: Tree, seed: int) -> bool:
    started = time.perf_counter()
    _, outcomes = run(build(tree), seed)
    elapsed = time.perf_counter() - started
    return all(0.0 <= o.duration <= elapsed for o in outcomes)


###############################################################################
# Declared attempts
###############################################################################


@context(g.int_range(1, 200))
@prop("check makes exactly the attempts a property declares")
def _declared_attempts(attempts: int, seed: int) -> bool:
    import contextlib
    import io

    calls = 0

    @prop("counted", attempts=attempts)
    def _counted(x: int) -> bool:
        nonlocal calls
        calls += 1
        return True

    with contextlib.redirect_stdout(io.StringIO()):
        holds = check(_counted, seed=seed)
    return holds and calls == attempts


@context(g.int_range(1, 200))
@prop("declared attempts survive context and set the budgeted limit")
def _declared_limit(attempts: int) -> bool:
    import minigun.budget as b

    @context(g.bools())
    @prop("declared", attempts=attempts)
    def _declared(x: int) -> bool:
        return True

    @prop("derived")
    def _derived(x: int) -> bool:
        return True

    plans = b.plan(sp.resolve_all(conj(_declared, _derived)))
    return (
        _declared.attempts == attempts
        and plans[0].attempt_limit == attempts
        and plans[0].declared
        and not plans[1].declared
    )


@context(g.choice(g.int_range(0, 1), g.int_range(-10, 10)))
@prop("prop accepts exactly the positive attempt counts")
def _declared_positive(attempts: int) -> bool:
    if attempts < 1:
        return _raises(lambda: prop("bad", attempts=attempts), ValueError)

    @prop("good", attempts=attempts)
    def _law(x: int) -> bool:
        return True

    return _law.attempts == attempts


###############################################################################
# Construction errors
###############################################################################


def _raises(action: Any, error: type[BaseException]) -> bool:
    try:
        action()
    except error:
        return True
    return False


@prop("duplicate descriptions are rejected before evaluation")
def _duplicates(seed: int) -> bool:
    spec = conj(_threshold_prop("same", 1), _threshold_prop("same", 2))
    return _raises(lambda: run(spec, seed), sp.SpecificationError)


@prop("a parameter without a generator is rejected before evaluation")
def _missing_generator(seed: int) -> bool:
    @prop("unannotated")
    def _law(x) -> bool:  # type: ignore[no-untyped-def]
        return True

    return _raises(lambda: run(_law, seed), sp.SpecificationError)


@prop("a law whose annotations cannot be resolved is rejected by prop")
def _unresolvable(seed: int) -> bool:
    def _law(x: "NoSuchType") -> bool:  # type: ignore[name-defined]  # noqa: F821
        return True

    return _raises(lambda: prop("unresolvable")(_law), sp.SpecificationError)


@prop("context validates its arguments")
def _context_validation(seed: int) -> bool:
    @prop("two parameters")
    def _law(x: int, y: int) -> bool:
        return True

    return (
        _raises(lambda: context(g.ints(), g.ints(), g.ints())(_law), TypeError)
        and _raises(lambda: context(z=g.ints())(_law), TypeError)
        and _raises(lambda: context(g.ints())(conj(_law)), TypeError)
        and context(g.ints(), y=g.bools())(_law).generators["y"] is not None
    )


@prop("string annotations are resolved for inference")
def _string_annotations(rng: random.Random) -> bool:
    @prop("postponed annotation")
    def _law(x: "int") -> bool:
        return isinstance(x, int)

    generator = _law.generators["x"]
    if generator is None:
        return False
    dissection = generator.sample(rng)
    return dissection is not None and isinstance(dissection.head, int)


@prop("the standalone check prints failures and the seed")
def _check_prints(seed: int) -> bool:
    import contextlib
    import io

    buffer = io.StringIO()
    with contextlib.redirect_stdout(buffer):
        holds = check(_threshold_prop("threshold", -1), seed=seed)
    text = buffer.getvalue()
    return not holds and "FAIL: threshold" in text and str(seed) in text


###############################################################################
# Coverage
###############################################################################


@context(g.int_range(1, 100000), g.int_range(0, 100000))
@prop("the coverage bound lies between the observed fraction and one")
def _coverage_bound(evaluations: int, drawn: int) -> bool:
    hits = drawn % (evaluations + 1)
    bound = sp.coverage_upper_bound(hits, evaluations)
    more = sp.coverage_upper_bound(min(hits + 1, evaluations), evaluations)
    return hits / evaluations <= bound <= more <= 1.0


@context(g.int_range(-5, 5), g.int_range(-5, 5))
@prop("the coverage bound rejects impossible counts")
def _coverage_bound_rejects(hits: int, evaluations: int) -> bool:
    try:
        sp.coverage_upper_bound(hits, evaluations)
        accepted = True
    except ValueError:
        accepted = False
    return accepted == (evaluations >= 1 and 0 <= hits <= evaluations)


def _shortfall(outcome: sp.Outcome, required: float) -> str:
    hits = outcome.labels.get("low", 0)
    share = 100 * hits / outcome.evaluations
    return (
        f"coverage over {outcome.evaluations} tested attempts: "
        f'"low" on {hits} ({share:.1f}%), required {100 * required:g}%; '
        '"never" on 0 (0.0%), required 50%'
    )


@context(g.int_range(1, 100000), g.int_range(0, 100000))
@prop("the coverage bound is the upper root of the Wilson quadratic")
def _coverage_root(evaluations: int, drawn: int) -> bool:
    # The Wilson bound u solves n (u - p)^2 = z^2 u (1 - u) with u >= p;
    # checked here in that form, independent of the closed form used.
    hits = drawn % (evaluations + 1)
    n, p, z = evaluations, hits / evaluations, sp.COVERAGE_Z
    u = sp.coverage_upper_bound(hits, evaluations)
    residual = n * (u - p) ** 2 - z * z * u * (1 - u)
    return u >= p and abs(residual) <= 1e-9 * max(1.0, n * (u - p) ** 2)


@context(
    g.int_range(1, 1000),
    g.bounded_dicts(0, 3, g.one_of(["a", "b", "c"]), g.int_range(0, 1000)),
    g.bounded_dicts(0, 3, g.one_of(["a", "b", "c"]), g.float_range(0.01, 1)),
)
@prop("coverage shortfalls are the labels whose bound is below the requirement")
def _coverage_shortfalls(
    evaluations: int, labels: dict[str, int], coverage: dict[str, float]
) -> bool:
    counts = {name: n % (evaluations + 1) for name, n in labels.items()}
    expected = [
        name
        for name, required in coverage.items()
        if sp.coverage_upper_bound(counts.get(name, 0), evaluations) < required
    ]
    # A single evaluation without the label is short of requiring it on
    # every attempt, checked on every attempt.
    single = sp.coverage_shortfalls({}, {"all": 1.0}, 1)
    return (
        sp.coverage_shortfalls(counts, coverage, evaluations) == expected
        and sp.coverage_shortfalls(counts, coverage, 0) == []
        and single == ["all"]
    )


def _covered(required: float, below: int, never: bool = False) -> sp.Resolved:
    @context(g.int_range(0, 99))
    @prop("covered")
    def _law(x: int) -> bool:
        sp.cover(required, x < below, "low")
        if never:
            # A requirement no attempt meets, so a label without hits is
            # reported on every attempt of the test.
            sp.cover(0.5, False, "never")
        return True

    return sp.resolve(_law)


# Over 1000 attempts the bound is at most about 0.1 above the observed
# fraction, which deviates from the true one by far less than the 0.2
# margin; a met requirement fails in fewer than one run in a billion.
@context(g.int_range(0, 40))
@prop("a coverage requirement fails a property exactly when clearly unmet")
def _coverage(below: int, seed: int) -> bool:
    met = _covered(max(below, 1) / 100 if below else 0.01, below)
    required = min(1.0, 2 * below / 100 + 0.2)
    unmet = _covered(required, below, never=True)
    allowance = sp.Allowance(1000)
    met_outcome = sp.evaluate_property(seed, met, False, allowance)
    unmet_outcome = sp.evaluate_property(seed, unmet, False, allowance)
    return (
        (met_outcome.holds or below == 0)
        and not unmet_outcome.holds
        and unmet_outcome.counter_example is None
        and unmet_outcome.error is not None
        and unmet_outcome.error.endswith(_shortfall(unmet_outcome, required))
        and unmet_outcome.labels == met_outcome.labels
        and set(unmet_outcome.coverage) == {"low", "never"}
    )


@context(g.bools())
@prop("coverage is not judged when the search found a counterexample")
def _coverage_counterexample(negated: bool, seed: int) -> bool:
    @context(g.int_range(0, 99))
    @prop("uncovered and falsified")
    def _law(x: int) -> bool:
        sp.cover(1.0, False, "never")
        return False

    outcome = sp.evaluate_property(
        seed,
        sp.resolve(_law),
        negated,
        sp.Allowance(100),
    )
    return (
        outcome.holds == negated
        and outcome.error is None
        and outcome.coverage == {"never": 1.0}
    )


@prop("too many discards and an unmet negation are reported before coverage")
def _coverage_precedence(seed: int) -> bool:
    # Each of the three verdicts is checked on every attempt; every law
    # requires a label it never gives, over enough attempts to show it.
    @context(g.int_range(0, 99))
    @prop("mostly discarded")
    def _discarded(x: int) -> bool:
        sp.cover(1.0, False, "never")
        assume(x == 0)
        return True

    @context(g.int_range(0, 99))
    @prop("uncovered")
    def _uncovered(x: int) -> bool:
        sp.cover(1.0, False, "never")
        return True

    allowance = sp.Allowance(200)
    discarded = sp.evaluate_property(
        seed, sp.resolve(_discarded), False, allowance
    )
    negated = sp.evaluate_property(
        seed, sp.resolve(_uncovered), True, allowance
    )
    plain = sp.evaluate_property(seed, sp.resolve(_uncovered), False, allowance)
    return (
        discarded.error is not None
        and "was not tested" in discarded.error
        and negated.error is not None
        and "however one was expected" in negated.error
        and plain.error is not None
        and "did not reach its coverage" in plain.error
    )


###############################################################################
# Recorded draws
###############################################################################


@context(g.int_range(1, 30))
@prop("redraw draws a recorded attempt again, discarded draws counted")
def _redraw(failing: int, seed: int) -> bool:
    calls = 0

    # Half the draws are discarded, so attempt indices run ahead of the
    # law's evaluations.
    @context(g.filter(lambda x: x % 2 == 0, g.int_range(0, 10**6)))
    @prop("fails late")
    def _law(x: int) -> bool:
        nonlocal calls
        calls += 1
        return calls < failing

    resolved = sp.resolve(_law)
    found: list[s.CounterExample] = []
    outcome = sp.evaluate_property(
        seed, resolved, False, sp.Allowance(1000), found.append
    )
    example = outcome.counter_example
    if example is None:
        return False
    replay = sp.redraw(resolved, seed, example.attempt)
    try:
        sp.redraw(resolved, seed, -1)
        negative_rejected = False
    except ValueError:
        negative_rejected = True
    return (
        replay.dissection is not None
        and replay.dissection.head == found[0].args
        and (replay.seed, replay.attempt) == (seed, example.attempt)
        and example.attempt == failing - 1 + outcome.discards
        and negative_rejected
    )


@context(g.int_range(0, 20))
@prop("first_arguments are the arguments of a run's first tested attempts")
def _first_arguments(n: int, seed: int) -> bool:
    tested: list[dict[str, int]] = []

    # One draw in eight is discarded, so attempts and arguments differ;
    # with half, all ten draws allowed for one argument were discarded
    # once in 1024 attempts (seed 3191581299139104710).
    @context(
        g.filter(lambda x: x % 8 != 0, g.int_range(0, 10**6)),
        g.int_range(-5, 5),
    )
    @prop("records its arguments")
    def _law(x: int, y: int) -> bool:
        tested.append({"x": x, "y": y})
        return len(tested) < n

    resolved = sp.resolve(_law)
    sp.evaluate_property(seed, resolved, False, sp.Allowance(10**4))
    first = sp.first_arguments(resolved, seed, n)
    try:
        sp.first_arguments(resolved, seed, -1)
        negative_rejected = False
    except ValueError:
        negative_rejected = True

    @context(g.filter(lambda x: False, g.int_range(0, 9)))
    @prop("discards everything")
    def _never(x: int) -> bool:
        return True

    try:
        sp.first_arguments(sp.resolve(_never), seed, n)
        discarding_rejected = n == 0
    except ValueError as error:
        discarding_rejected = n > 0 and "discards everything" in str(error)
    return (
        first == tested[:n]
        and len(first) == n
        # The boundary on every attempt, not only when n is drawn as 0.
        and sp.first_arguments(resolved, seed, 0) == []
        and negative_rejected
        and discarding_rejected
    )


spec = conj(
    _first_arguments,
    _truth,
    _exhaustive,
    _select,
    _neg_unmet,
    _announced,
    _leaves,
    _combine,
    _evaluate_property,
    _reproducible,
    _independent,
    _attempt_index,
    _discards,
    _assumptions,
    _discard_ratio,
    _durations,
    _declared_attempts,
    _declared_limit,
    _declared_positive,
    _duplicates,
    _missing_generator,
    _unresolvable,
    _context_validation,
    _string_annotations,
    _check_prints,
    _coverage_bound,
    _coverage_bound_rejects,
    _coverage_root,
    _coverage_shortfalls,
    _coverage,
    _coverage_counterexample,
    _coverage_precedence,
    _redraw,
)


if __name__ == "__main__":
    import sys

    sys.exit(0 if check(spec) else 1)
