Tutorial
========
This tutorial covers property-based testing techniques and how to apply them with Minigun.

For motivation on why you should use a QuickCheck-like system for testing, we recommend watching the following videos:

- `Computerphile ft. John Hughes - Code Checking Automation <https://www.youtube.com/watch?v=AfaNEebCDos>`_
- `John Hughes - Testing the Hard Stuff and Staying Sane <https://www.youtube.com/watch?v=zi0rHwfiX1Q>`_
- `John Hughes - Certifying your car with Erlang <https://vimeo.com/68331689>`_

.. note::

    If you wish to learn more about the subject beyond this tutorial, we recommend Jan Midtgaard's `lecture materials <https://janmidtgaard.dk/quickcheck/index.html>`_. It is OCaml based but translates easily to other QuickCheck-like libraries for other languages, such as Minigun.

Installation
------------
Minigun requires Python >=3.12; it relies on Python 3.12 generics syntax and will not import on older versions. It is distributed via PyPI and can be installed with the following command:

.. code-block:: shell

    $ python3 -m pip install minigun-soren-n

Introduction
------------
First an overview of the concept and history of property-based testing and QuickCheck.

Why do we want to test software?
^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
At first software testing might seem paradoxical: what is the implementation of a program, if not an expression of the intended functionality? Why should we write additional code to express the intended functionality? It seems like a duplicate effort.

From the perspective of a programmer, the discipline of testing and verification forces us to abstract away the functionality of software from its implementation details. That is, there might be many possible implementations of a piece of software, but there should only be one definition of its functionality.

When authoring production code we care about more than the bare minimum of providing the intended functionality; we also care about performance and other runtime characteristics. These additional properties add complexity to our codebases, which during development *will* be at odds with functionality. Testing pins down functionality regardless of how it is optimized or what implementation details are used, such that we can focus our efforts on the engineering of said implementation details without losing functionality.

Additionally, having a testing strategy improves the maintainability of our projects long term; making it possible to make large changes to the codebase without loss of functionality: confidently upgrading dependencies, large scale refactoring and rewrites, sometimes even migrating to another language or platform. It encodes the semantics of our projects; *what* they are supposed to do, in contrast to *how* they do it. It becomes part of the documentation of our projects, making it possible for programmers to come and go, without leaving knowledge gaps.

The problems with unit-testing
^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
Traditionally we do software testing by writing unit-tests by hand. Since it is not tractable to test all input-output cases of a program (neither to write nor to evaluate them), we instead break these cases into classes based on some definition of similarity. We then find representatives within these classes to write tests for, in the hope that if a test passes for a representative, then the other cases in its class would pass as well. Notice that this assumption relies on implementations being well-behaved with regards to these classes; i.e. that the evaluation of any test case in a given class, would traverse similar or the same code paths.

This leads us to the first problem with hand written unit-tests; an arbitrary implementation of an interface would most likely not be well-behaved in this way. As such, a representative passing testing does not give us much confidence; i.e. hand written unit-tests give a very shallow level of testing.

The second problem with hand written unit-tests is that they become a ball and chain around the interfaces of the programs we are developing; it makes it difficult to refactor them (which we would often need to do during development) because we need to rewrite a lot of unit-tests whenever we do. This incentivizes us to either try to define good interfaces and tests prior to implementation, a.k.a. waterfall, or to wait with testing altogether until we are much further with the development, again not agile.

Property-based testing is the solution
^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
The solution to the first problem is to realize that the aforementioned test case classes simply *are* the properties that our specifications are composed of, and that the representatives should be automatically and randomly selected rather than hand picked as a fixed set. This is property-based testing in a nutshell.

Ideally we should formally verify our software against the specification rather than test it; e.g. in Coq or some other proof assistant, however this is still quite time consuming, and as such is still mostly reserved for critical or foundational systems. It also requires a different skillset from what most programmers have, and often further, programmers are not even aware this is a possibility.

Property-based testing serves as a practical approximation towards what we do in formal verification. The random selection of test cases means, that with each evaluation of our testing strategy, we grow more confident in our implementation as more cases are shown to be covered.

Regarding the second problem, property-based testing does not definitively solve it; in general it is not solvable, we can not avoid having to write *some* testing code. But property-based testing does alleviate the second problem, since we do end up writing *much less* testing code; as such refactoring it or entirely scrapping it is less painful.

QuickCheck
^^^^^^^^^^
QuickCheck is a library and REPL for property-based testing. The initial design and the first implementation was authored in `Haskell <https://github.com/nick8325/quickcheck>`_ by `Koen Claessen <https://www.cse.chalmers.se/~koen/>`_ and `John Hughes <https://www.cse.chalmers.se/~rjmh/>`_ at Chalmers University, with initial release in 1999.

Implementations of QuickCheck-like libraries are now available for all major and mainstream `programming languages <https://en.wikipedia.org/wiki/QuickCheck>`_.

.. note::

    Some implementations allow you to test interfaces in different languages than the language the QuickCheck library was implemented in; watch the presentations linked to earlier, where C interfaces were tested in Erlang.

QuickCheck implements utility for working with the following two concepts:

:Generation:
    The library provides implementations of random instance generators for the built-in types of the target language; such as integers, floats, strings and combinators for collection types such as list; as well as utility and combinators for users to define custom generators.

:Shrinking:
    Since a randomly generated input instance can be quite large, and it is only a small or specific part of the input that is causing the failure, we work with the concept of shrinking. The failing input instance is iteratively shrunk or trimmed, until a smallest possible failing instance is found. Again, the library provides implementations for shrinkers of the built-in types of the target language; as well as utility and combinators for user defined shrinkers.

In Minigun these two concepts are joined under one type :code:`Generator[A]`: a generator draws values together with their shrink trees. Counter examples are printed with Python's own :code:`repr`.

Every example in this tutorial is a complete program under ``docs/examples`` in the repository, and every one of them is run by Minigun's own test suite; the tutorial cannot drift from the library.

Basic usage
-----------
Lets start with a simple example where we define a law for an interface interaction between list concatenation, list length and integer addition. Then we will define a brief executable section, that when evaluated will check the implementation of the referenced interfaces, against the specification that we defined.

.. literalinclude:: ../../examples/basic.py
   :language: python
   :lines: 3-

Declared at the top are the imports to the relevant dependencies of Minigun. When defining basic specifications, you should not need any other imports than those listed.

Next a law is defined with the name :code:`_list_len_concat_add_dist`. It is decorated with a specification header of :code:`@prop` and :code:`@context`.

The :code:`@context` decorator will quantify the input domain of the law; here positionally giving the parameters :code:`xs` and :code:`ys` the type :code:`list[int]` via :code:`g.lists(g.ints())`.

The :code:`@prop` decorator defines a human readable description for the specification, and in turn converts the law into a property.

At last there is the executable section, where the implementation is checked against the specification with :code:`check`.

.. tip::
    Parameter generators can also be quantified by name, e.g:

    .. code-block:: python

        @context(
            xs = g.lists(g.ints()),
            ys = g.lists(g.ints())
        )

    And in the usual mixed positional and named Pythonic way, e.g:

    .. code-block:: python

        @context(
            g.lists(g.ints()),
            ys = g.lists(g.ints())
        )

.. tip::

    For simple and general input domains such as lists of integers, Minigun is actually able to infer the generator from the typehints annotated for the law's parameters. As such it is not necessary to fully write out the generators if you are quantifying over basic Python types. The following specification would have been valid as well:

    .. code-block:: python

        @prop('Length distributes over concatenation via addition')
        def _list_len_concat_add_dist(xs: list[int], ys: list[int]) -> bool:
            return len(xs + ys) == len(xs) + len(ys)

    Inference covers :code:`bool`, :code:`int`, :code:`float`, :code:`str`, :code:`None`, :code:`X | None`, and :code:`tuple`, :code:`list`, :code:`set` and :code:`dict` of those. Annotating a parameter with :code:`random.Random` gives the law a random source of its own, reproducible from the run seed.

Running tests
^^^^^^^^^^^^^
Save the example above as :code:`test_list.py` and run it directly:

.. code-block:: shell

    $ python3 test_list.py

Minigun also ships with a CLI test runner that discovers and runs test modules with a time budget. A test module is a Python file that exports its specification as a module-level attribute named :code:`spec`:

.. literalinclude:: ../../examples/lists.py
   :language: python
   :lines: 3-

If you have a :code:`tests/` directory with such test modules, you can run:

.. code-block:: shell

    $ minigun --time-budget 30

This will discover all test modules and evaluate every property in every module. A property's description is its identity in the run: the time budget, the report and the property's random source are all keyed by it, so descriptions must be unique across all modules of a run, not only within one. A description used twice is reported as an error naming both modules before anything runs. There is no calibration phase: the time budget is shared equally between the properties, whatever their attempts cost, each property runs until it has spent its share or reached its attempt limit (how many attempts its input domain is worth), and time a property leaves unspent flows to the properties after it. A property whose attempts are expensive therefore gets as much time as one whose attempts are cheap, and a small finite domain is covered whenever its attempts fit in one share. A property that held without reaching its attempt limit shows its attempts against the limit (for example :code:`42/2029 attempts`), and the summary counts such properties. A property whose share has run out still makes attempts until its law has been evaluated at least :code:`MINIMUM_ATTEMPTS` (10) times (bounded by its attempt limit), so a property squeezed by the budget is never starved or reported as untested just because its early attempts were discarded. A property that declares its attempts is the exception: it always makes all of them (see below). Shrinking a counterexample may use whatever is left of the whole budget. Once the budget is spent no further shrunk candidate is evaluated, and the smallest counterexample found so far is reported with a note that it may not be minimal; a candidate already being evaluated is not interrupted. A counterexample is also announced as soon as it is found, before shrinking starts, so a run whose shrinking is slow still says what failed; quiet and JSON output announce it on stderr. The output ends with a summary like:

.. code-block:: text

    Test Summary
    ╭──────────┬───────┬────────┬────────┬──────────┬─────────╮
    │ Module   │ Tests │ Passed │ Failed │ Duration │ Status  │
    ├──────────┼───────┼────────┼────────┼──────────┼─────────┤
    │ lists    │  1    │   1    │   0    │  0.398s  │ PASS    │
    ├──────────┼───────┼────────┼────────┼──────────┼─────────┤
    │ TOTAL    │  1    │   1    │   0    │ 0.412s   │ PASS    │
    ╰──────────┴───────┴────────┴────────┴──────────┴─────────╯

Every run is seeded, and the seed is printed in the run header and again when a property fails. Each property draws from its own random source derived from the run seed and the property's description, so to reproduce a failing run exactly, pass the reported seed back:

.. code-block:: shell

    $ minigun --time-budget 30 --seed 5015299433215186410

To replay only the failing property, add :code:`--select` with part of its description. Only the properties whose descriptions contain the given text run, and each draws the same values as in the full run, so the counterexample is found again without waiting for everything else:

.. code-block:: shell

    $ minigun --time-budget 30 --seed 5015299433215186410 --select "sensitivities"

Every failure in the rich and quiet output ends with these flags spelled out, its module included, as in :code:`Reproduce with: --seed 5015299433215186410 --modules=lists --select='sensitivities hold'`, quoted for a POSIX shell, and the JSON output gives them as :code:`reproduce`.

To see what a property is tested with without running it, :code:`--examples N` prints the arguments of the first N attempts of each selected property in a run with :code:`--seed` (a fresh seed, printed, when none is given). No law runs, so a slow or failing property can be looked at too:

.. code-block:: shell

    $ minigun --examples 3 --seed 5015299433215186410 --select "sensitivities"

To use several cores, pass :code:`--jobs` with a number of worker processes, or :code:`auto` for one per CPU:

.. code-block:: shell

    $ minigun --time-budget 30 --jobs 4

Each worker imports the test modules itself and evaluates whole properties. A property draws only from its own random source, so it draws the same values whichever worker evaluates it, and a seed replays a parallel run just as it does a sequential one. The report lists the outcomes in the same order as a sequential run: the property at the head of that order is reported as it runs, the others when their turn comes. The time budget becomes worker time: with four workers, each property's share comes out of four times the remaining time, less what the properties already running hold, and no property runs past the end of the run. Starting the workers and importing the test modules in each takes some of the budget. A law that scans or clears the fixture directories as a whole, such as one calling :code:`cleanup_temporary`, sees the fixtures of the properties running beside it. Workers end with the run as an interpreter does: the exit handlers registered in them run, so a process pool shared by a module's laws can be shut down with :code:`atexit.register`, and a child process still running after them is terminated.

A seed replays a failure on demand. To have every run replay it, before the fix and long after, give the run a regressions directory:

.. code-block:: shell

    $ minigun --time-budget 30 --regressions tests/regressions

When a property fails, its counterexample is recorded in :code:`tests/regressions/<module>.json`, and from then on every run replays the property's recorded counterexamples before its own attempts. A replay that still fails is shrunk and reported like any counterexample, marked with the recorded seed and attempt; a replay that holds, because the bug was fixed, lets the property go on to its attempts. A failure found by a replay is not recorded again. :code:`check(spec, regressions="spec_regressions.json")` does the same with a single file.

An entry records the seed of the run that found the failure and the index of the attempt that drew it, the arguments that attempt drew, and the shrunk arguments for whoever reads the file, all as text:

.. code-block:: json

    {
      "property": "sums stay small",
      "seed": 7,
      "attempt": 4,
      "drawn": {"xs": "[64, 59, 53, 74, 82, 68, 91, 77]", "k": "12"},
      "arguments": {"xs": "[64, 59, 53, 74, 82, 68]", "k": "0"},
      "exception": null
    }

A property's draws depend only on the seed and its description, so the entry draws exactly the same arguments again, and shrinking reaches the same counterexample, for as long as the property's generators are unchanged. Nothing is replayed from the recorded text, so no value has to survive being written to a file. The text is canonical, the same in every process for the same value: set elements are listed in order of their own text rather than hash order, a :code:`random.Random` is shown by a digest of its state and memory addresses are left out (:code:`minigun.canonical`).

After a generator changes, the entry's attempt draws something else, which no longer covers the recorded failure. The replay compares the text of what it draws with :code:`drawn`, and an entry that does not match is stale: it is not replayed, and its property fails, naming the stale entries, so the lost coverage cannot go unnoticed. Remove the stale entries, after turning the recorded case into a test of its own if it is worth keeping. A value whose :code:`repr` shows other per-process state, such as an object identifier, makes its entries stale in every other process; give its type a :code:`repr` of its own. A generator that draws in the iteration order of a set draws differently in every process too, since string hashes are salted per process: :code:`map_set` and :code:`one_of` reject a set for this reason, and :code:`subset_of` orders its values by their canonical text. Sort a set before drawing from it, as in :code:`g.one_of(sorted(names))`; :code:`list(names)` keeps the per-process order. Keep the directory in version control so that everyone replays the same failures. Entries are only removed by hand, and an entry naming a property the module no longer defines is an error reported before anything runs, so renaming a property cannot silently drop the failures recorded for it; nor can renaming a module, since a file in the directory named after no test module is an error too. Give each test directory its own regressions directory.

A shrunk counterexample can be surprising. :code:`--verbose` shows how it was reached: the arguments first found, then, at each accepted shrink step, the arguments it changed:

.. code-block:: text

    Shrink path, 8 steps:
    found:
      xs = [67, 66, 81, 61, 86, 38, 97, 82, 58, 91, 85, 75, 4, 68, 63, 53, 74, 0, 17, 82, 24, 68]
      k = 29
    step 1:
      xs = [75, 4, 68, 63, 53, 74, 0, 17, 82, 24, 68]
    step 2:
      xs = [68, 63, 53, 74, 0, 17, 82, 24, 68]
    ...
    step 5:
      k = 0
    ...
    step 8:
      xs = [64, 59, 53, 74, 82, 68]

Every step fails the law in the same way as the arguments found. :code:`check(spec, verbose=True)` prints the path too, and with :code:`--output json` each counterexample then carries its path as a list of the arguments at every step.

To run only what a change can affect, keep footprints. A run given :code:`--footprints FILE` records in it, for each property it evaluates, the project files whose functions ran while the property was evaluated: its law, its generators and everything they call. A later run given the changed files then evaluates only the properties those changes reach:

.. code-block:: shell

    $ minigun --time-budget 30 --footprints .minigun/footprints.json
    $ minigun --time-budget 30 --footprints .minigun/footprints.json --since main

:code:`--since REF` asks git for every file changed since the merge base of the reference and :code:`HEAD`: committed, staged, unstaged and untracked. :code:`--changed PATH ...` takes the files instead, with :code:`-` reading them from stdin, which suits a pre-commit hook or a list of files from CI. The run says how many properties the changes reach and names the changed files no property depends on; changes that reach no property pass, saying so. The selected properties share the whole budget, so each gets more of it, and each draws what it draws in a full run, so the reproduce flags of a failure still hold. Running the properties a change reaches again and again is worthwhile, as each run draws from a new seed.

A footprint holds the files a property ran, so an edit inside a function body reaches the properties whose footprints hold its file. An edit outside function bodies, such as a constant, a class attribute, a decorator or an import, may matter to a property that never runs a function of the file, so it also reaches the properties whose footprints import the file. A function that runs while a module is imported computes that module's values, so an edit to it also reaches the properties whose footprints hold or import that module; a function run by a thread the import starts is not seen as part of it, since the thread's calls do not pass through the import. :code:`--since` tells these edits apart by comparing each file with its version at the merge base; a file given to :code:`--changed` may have changed anywhere, so it reaches every property importing it.

:code:`--since` also imports only the test modules the changes may reach, which matters when importing is a large part of a run. A run that imports every test module under :code:`--since` records in the footprints file what the imports ran: each test module's properties, the files whose code ran with digests of their contents and of their code outside function bodies, which functions ran while which modules were imported, and the import graph. A later run whose changes are all inside function bodies then imports a test module only when the record does not know it, when a change reaches its file, or when one of its properties has no current footprint or a footprint a change reaches. It imports every test module when a change is outside function bodies (it reaches importers, which footprints do not name), when :code:`--changed` gives the files, when there is no record yet, or when a file the imports ran changed outside function bodies since the record was made; the run says why, or how many test modules it did not import. A file the imports ran that changed only inside function bodies since the record was made counts as changed for choosing the imports, though not for selecting properties, so the first run after a commit imports a little more than the next.

A property is evaluated whatever the changes when it has no footprint yet, or when a file of its footprint changed since the footprint was recorded, as after switching branches. Footprints are merged with what earlier runs recorded while their files are unchanged, since one run of a property may not reach every file another does. A property can still miss a file it would reach only on inputs it has not drawn yet, and footprints know nothing of data files, code a law runs in another process, or installed packages: keep running the whole suite, in CI for instance. Footprint paths are relative to the current directory, only files under it count, outside virtual environments and the fixture directory, and the file belongs to one checkout: keep it out of version control.

See :code:`minigun --help` for all available options, including :code:`--modules` to select specific test modules (given once with several names, or repeated) and :code:`--output quiet` or :code:`--output json` for CI and tool integration. With :code:`--modules`, only the selected modules are imported, so a module that fails to load does not stop the others from running on their own.

Files whose names start with an underscore are not test modules; use them for helpers shared between test modules. Test modules are imported as a package of their directory, so they import helpers with relative imports, including from subdirectories:

.. code-block:: python

    from ._models import levy_models
    from .support.market import quotes

Measuring coverage
^^^^^^^^^^^^^^^^^^
The CLI is an ordinary Python module, so :code:`coverage` can run it like any other program. Start it under :code:`coverage run -m minigun` so that measurement begins before your test modules import the code under test, and name your package with :code:`--source`:

.. code-block:: shell

    $ coverage run --source=mylib -m minigun --time-budget 60
    $ coverage report --show-missing

To measure a project that also has a pytest suite in one report, run both in parallel mode and combine the data:

.. code-block:: shell

    $ coverage run -p --source=mylib -m pytest
    $ coverage run -p --source=mylib -m minigun --time-budget 60
    $ coverage combine
    $ coverage report --show-missing

.. note::

    A property is only as good as the values it is tested on. When a generator discards most of its draws, for example because a :code:`g.filter` predicate is too restrictive, the property fails with a message saying how many attempts were discarded, rather than passing untested. A discard propagates to everything built from the discarded value: a list with one rejected element is discarded whole, so filtering elements multiplies the rate. For elements, prefer a generator of exactly the wanted values, such as :code:`g.nonzero_int_range` instead of :code:`g.filter(bool, g.ints())`.

Composing specifications
------------------------
A specification in Minigun's environment is a value of type :code:`Spec`: a property, or a composition of specifications. You have seen one constructor, namely the decorator :code:`minigun.specify.prop`, but there are others.

``minigun.specify.conj``
    For a check of a conjunction to succeed, checks of all of its terms must succeed. Every term is evaluated and reported, even after a failure.

``minigun.specify.neg``
    For a check of a negation to succeed, the check of its term must fail; that is, a counter example must be found.

A simple example of how to use :code:`conj`, is to extend our example from earlier with an additional specification:

.. literalinclude:: ../../examples/composition.py
   :language: python
   :start-after: # -- start: properties --
   :end-before: # -- end: properties --

Notice that we are testing the conjunction of the two specifications.

Template specifications
-----------------------
We might wish to capture certain concepts as specifications, and repurpose them by instantiating them for different implementations. For example we could wish to define specifications for queues, stacks or some network protocol, or more abstractly for concepts such as monoids or abelian groups.

To do this with Minigun you can use the technique of template specifications (we could also call it parameterized or higher-kinded specifications). Python supports this naturally via functions, so we can template (or parameterize) our specifications as we otherwise would.

.. literalinclude:: ../../examples/templates.py
   :language: python
   :start-after: # -- start: template --
   :end-before: # -- end: template --

.. literalinclude:: ../../examples/templates.py
   :language: python
   :start-after: # -- start: instance --
   :end-before: # -- end: instance --

What we are saying here is that :code:`[]`, :code:`len`, :code:`_push` and :code:`_pop` together implement the specification of :code:`stack`, a relationship which is represented by :code:`spec`. We can then run :code:`check` to test if the implementation adheres to the specification of :code:`stack` (at least for the unit test cases generated during that given run).

The above example is a naive and shallow specification for immutable stacks; it does not capture more complex interactions with the stack interface; and therefore does not challenge the implementation very deeply. A more complete specification would be to model programs over the stack interface; i.e. arbitrary sequences of applications of :code:`push` and :code:`pop`.

.. note::
    For Python implementations you generally do not need to go any deeper that the above example does (in practice). It is mostly for lower level languages where you have to deal with concepts such as under- and over flows, and generally have more administrative implementation details to get right regarding resource management. But if you want to be more complete in your specifications, and want to go deeper, please checkout the section about Modeling.

Refining generators
-------------------
Often the input domains to interfaces are not as general as their types suggests. Therefore to make useful and concise specifications we need to be able to define these more refined generators.

Map
^^^
As our first example, lets consider generators for even and odd natural numbers, both of which are subsets of the Python type :code:`int`.

.. literalinclude:: ../../examples/refine_map.py
   :language: python
   :start-after: # -- start: generators --
   :end-before: # -- end: generators --

Here we :code:`map` over the natural numbers, and use them as indices into the sets of even and odd natural numbers.

To use our new generators, we instantiate them the same as we would other generators defined in :code:`minigun.generate`:

.. literalinclude:: ../../examples/refine_map.py
   :language: python
   :start-after: # -- start: properties --
   :end-before: # -- end: properties --

Bind
^^^^
As another example, lets consider representing directed graphs using the type :code:`dict[int, list[int]]`. Each node in the graph is represented with an index, and the edges are represented with a map from indices to lists of indices.

If we were to simply define the input domain with the following direct translation of the type:

.. code-block:: python

    @context(g.dicts(g.ints(), g.lists(g.ints())))

We would end up generating and testing with instances of dictionaries that do not represent valid directed graphs.

To generate valid instances we need to define a refined generator:

.. literalinclude:: ../../examples/refine_bind.py
   :language: python
   :start-after: # -- start: generators --
   :end-before: # -- end: generators --

Here we define two generators over directed graphs. The first generates directed graphs of a given size, the second is defined using :code:`bind` which draws from the domain of small natural numbers (0 <= n <= 100) and use it as the size argument for the sized generator.

.. note::

    A generator built with :code:`bind` does not know the size of its domain up front, so it reports an unbounded cardinality. When you do know the size, wrap it with :code:`g.with_cardinality`; the runner uses cardinality to decide how many attempts a property is worth.

Choice
^^^^^^
When defining generators for inductive datastructures such as various forms of trees, e.g. ASTs, it is useful to use :code:`choice` and :code:`weighted_choice`. Where :code:`choice` takes a variadic number of generators over the same type, and uniformly selects one during sampling. :code:`weighted_choice` is the weighted version of :code:`choice`, where you additionally define the relative weight for each generator to be chosen.

Lets consider an AST for arithmetic expressions:

.. literalinclude:: ../../examples/refine_choice.py
   :language: python
   :start-after: # -- start: ast --
   :end-before: # -- end: ast --

Now lets define a generator for this abstract datatype :code:`Arith`. Generators are covariant in the type of their values, so generators of the individual node types combine into a generator of the union :code:`Arith` without any conversion, as long as the expected type is annotated, here by the return type of :code:`sized_arith`. The same holds for a protocol that several classes implement. Without an annotation, a type checker infers the nearest common supertype, often :code:`object`:

.. literalinclude:: ../../examples/refine_choice.py
   :language: python
   :start-after: # -- start: generators --
   :end-before: # -- end: generators --

The parameter :code:`size` is used here to control the height of the tree; you can think of :code:`size` as fuel for growing the tree. It is used in the application of :code:`weighted_choice` to skew the probability of a branch of the tree from terminating with a leaf, if :code:`size` is relatively large.

.. tip::

    For recursive generators, :code:`minigun.generate.lazy` defers construction of the inner generator until the first sample is drawn. Without it, :code:`sized_arith` would build its subtrees eagerly and the construction cost would grow exponentially with the depth.

Beyond
^^^^^^
You will not be able to compose generators for all datatypes using the combinators that Minigun provide. If you do not see a way to compose one for your specific use case, you can implement your own shrinker and generator. Three pieces are involved:

:Stream:
    :code:`minigun.stream.Stream[A]` is a lazy, re-traversable sequence: a zero-argument function returning a fresh iterator. Nothing is computed until the iterator is advanced, so a stream can describe a large space of values without materializing it, and calling it again walks the same values afresh. Generator functions are the natural way to write one.

:Trimmer:
    :code:`minigun.shrink.Trimmer[A]` takes an instance of :code:`A` and produces a stream of its immediate shrunk alternatives, most aggressive first.

:Shrinker:
    :code:`minigun.shrink.Shrinker[A]` takes an instance of :code:`A` and produces a :code:`Dissection[A]`: the value together with a lazy tree of shrunk alternatives. :code:`minigun.shrink.unfold` builds one from trimmers, applying every trimmer recursively to every alternative.

Consider closed integer intervals, a type whose invariant :code:`lower <= upper` a generic shrinker would break:

.. literalinclude:: ../../examples/custom_generator.py
   :language: python
   :start-after: # -- start: type --
   :end-before: # -- end: type --

Two trimmers describe what a smaller interval is: narrower, and closer to zero. Both reuse the bundled integer shrinker for the numbers involved, so the alternatives come in the same most-aggressive-first order as for plain integers. Moving an interval keeps its width, so its far end may move away from zero, even past the bound the generator drew within: a shrunk value need only keep the type's invariant and still fail the law:

.. literalinclude:: ../../examples/custom_generator.py
   :language: python
   :start-after: # -- start: shrinker --
   :end-before: # -- end: shrinker --

A generator is a sampler paired with the cardinality of its domain. A sampler takes the random source, draws with the functions of :code:`minigun.arbitrary`, and returns the dissection of the drawn value, or :code:`None` when the draw is to be discarded:

.. literalinclude:: ../../examples/custom_generator.py
   :language: python
   :start-after: # -- start: generator --
   :end-before: # -- end: generator --

Use :code:`minigun.cardinality.finite(n)` when the domain has :code:`n` values and :code:`minigun.cardinality.INFINITE` when it is unbounded for practical purposes.

The bundled shrinkers cover the primitive types: :code:`s.boolean()` shrinks :code:`True` to :code:`False`; :code:`s.integer(target)` and :code:`s.floating(target)` shrink toward a target; :code:`s.string(min_length)` removes chunks of characters, largest first, down to :code:`min_length` (0 by default). :code:`s.map` combines dissections with a function, shrinking one argument at a time, and :code:`s.filter` restricts a dissection to values satisfying a predicate. Please also check out the implementation of Minigun, where there are generators and shrinkers for all of Python's built-in types.

Bounded domains
---------------
Numerical code is usually specified over ranges of its parameters, and it tends to fail at the edges of those ranges: at the limits themselves, and near zero, where products underflow and special functions lose precision. :code:`minigun.generate.float_range(lower, upper)` draws floats in a closed range with those edges in mind. Each bound is drawn with probability 5%; when the range holds zero, zero and tiny magnitudes down to the smallest subnormal float, :code:`5e-324`, are drawn with probability 10% together; every other draw is uniform over the range. Pass :code:`edges=False` for uniform draws only. Values shrink toward zero, or toward the bound nearest zero, and never leave the range:

.. literalinclude:: ../../examples/domains.py
   :language: python
   :start-after: # -- start: floats --
   :end-before: # -- end: floats --

:code:`nonzero_int_range(lower, upper)` draws the integers of a closed range other than zero, each equally likely, for divisors, step counts and similar parameters. A value shrinks toward the non-zero value nearest zero on its own side, so it never shrinks to zero:

.. literalinclude:: ../../examples/domains.py
   :language: python
   :start-after: # -- start: nonzero --
   :end-before: # -- end: nonzero --

:code:`dates(first, last)` draws dates in a closed range, and :code:`datetimes(first, last, resolution)` draws the datetimes :code:`first + k * resolution` up to :code:`last`. Both shrink toward :code:`first`:

.. literalinclude:: ../../examples/domains.py
   :language: python
   :start-after: # -- start: dates --
   :end-before: # -- end: dates --

:code:`strings(alphabet)` and :code:`bounded_strings(lower, upper, alphabet)` draw strings over an alphabet of your choosing, for example ticker symbols of one to five capital letters:

.. literalinclude:: ../../examples/domains.py
   :language: python
   :start-after: # -- start: strings --
   :end-before: # -- end: strings --

Preconditions and effort
------------------------
A generator decides which values a single parameter takes. When a precondition relates several parameters, filtering would mean generating them together as one value; instead, the law can reject its arguments with :code:`minigun.assume(condition)`, or unconditionally with :code:`minigun.discard()`:

.. literalinclude:: ../../examples/preconditions.py
   :language: python
   :start-after: # -- start: assume --
   :end-before: # -- end: assume --

A rejected attempt counts as a discard, just like a draw a filtered generator rejected, and a shrunk counterexample always satisfies the precondition. A property most of whose attempts are discarded fails, so a precondition that is rarely met is reported rather than silently leaving the law untested.

By default the number of attempts a property gets follows the size of its argument domain. A small finite domain gets enough attempts to draw each of its values with 99.9% confidence, so a property over a :code:`bool` makes 11 attempts and one over ten values 88, which sees every case without being told to. The number stops growing at a cap: in the runner, 10,000 attempts, reached by domains of more than about 740 values; under :code:`check`, which has no time budget to share, 1000, reached at about 90 values. Floats, and any other unbounded domain, get the cap. A property whose attempts are expensive, or which is statistical so that each attempt is a whole experiment, can say how many attempts it is worth:

.. literalinclude:: ../../examples/preconditions.py
   :language: python
   :start-after: # -- start: attempts --
   :end-before: # -- end: attempts --

:code:`check` makes exactly that many attempts, and so does a budgeted run. A declared count is what the property needs, such as the sample size of a statistical test, so the time budget never cuts it short: the property has no deadline and runs until it has made every attempt. It still counts as one of the properties sharing the time, so the others leave it a share of room; when its attempts take longer than that room, the run takes longer than its budget, and the summary shows the time used against the budget. Every other property is held to its share.

Looking at the test data
------------------------
A property that passes says nothing about the cases it never drew, and generators are easy to get subtly wrong: a key drawn independently of a table is rarely in it, so a law about lookups mostly tests lookups that miss. Before trusting a generator, look at what it produces. :code:`minigun.generate.examples(generator, n, seed)` draws :code:`n` values, skipping discards, exactly as a property over the generator would see them:

.. code-block:: python

    >>> g.examples(g.dicts(g.ints(), g.ints()), n=3, seed=1)
    [{4: 2}, {2: -10, -32: -42, -74: -938, 10: -3, 8: 35, 4: 132, -3: 94}, {}]

For a property in a test module, :code:`minigun --examples N --select "<part of its description>"` prints the arguments of its first N attempts, all its parameters together, without running the law (see Basic usage).

Examples show what values look like, but not how often the interesting cases come up. For that, a law labels its attempts with :code:`minigun.label(name)`, and the run reports what fraction of the tested attempts carried each label:

.. literalinclude:: ../../examples/distribution.py
   :language: python
   :start-after: # -- start: label --
   :end-before: # -- end: label --

:code:`check` draws a fresh seed on every run, so the counts vary a little; one run printed:

.. code-block:: text

    LABELS: A deleted key is no longer in the table (1000 tested)
       91.9% absent (919)
        8.1% present (81)

Nine attempts in ten delete a key that was never there. The plain reporter of :code:`check` prints the distribution of every property that labels its attempts, the rich reporter prints it under the property's result, and the JSON output has the counts under :code:`labels`. A label counts once per attempt however often it is given; discarded attempts and the candidates tried while shrinking are not counted.

Once the cases that matter are known, :code:`minigun.cover(fraction, condition, name)` turns the observation into a requirement: it labels the attempt :code:`name` when :code:`condition` holds and fails the property when too few attempts do. Here the key and the table's keys are drawn from the same small range, so a good share of the deletions find their key:

.. literalinclude:: ../../examples/distribution.py
   :language: python
   :start-after: # -- start: cover --
   :end-before: # -- end: cover --

The fraction is a fraction, not a percentage, and must lie in :code:`(0, 1]`. Attempt counts vary with the time budget, so the requirement is checked statistically: the property fails when its attempts show with overwhelming confidence, about one chance in a billion of a false alarm, that the condition holds less often than required. With the first table generator above, a requirement of :code:`0.2` fails over a thousand attempts; a run of a few dozen attempts is too short to tell and does not fail on it. Coverage is only checked when no counterexample was found. Outside a search, such as when a law is called directly, :code:`label` and :code:`cover` do nothing.

Modeling
--------
Modeling in the context of property-based testing is a general technique where we build a simplified, unoptimized and ideally correct reference implementation for an interface under test. We then use this implementation as the ground truth to test other implementations against; think of it as running both systems side-by-side and comparing their behavior. There are various strategies for doing this, depending on what we are testing.

Before we get into specifics, let us put emphasis on simplified and unoptimized; this is such that we have a better argument for correctness; the smaller the reference code is relative to the production code, all else being equal, it should have fewer bugs. Also, If we build the reference implementation in a language which handles various administrative aspects of the runtime, such as memory and other resources, then we again have a better argument for correctness. The same goes for type-safe languages such as Haskell, OCaml and others in that family. Ultimately, if we were to extract the reference implementation from a specification in a proof assistant then we would have the best grip on correctness.

Lets consider modeling strategies for software with different challenges:

:Immutable state:
    E.g. functions or programs without side-effects or mutable state between evaluations. Implement a simpler and correct version of the function, compare the outputs of this implementation against the outputs of the implementation under test.

:Mutable state:
    E.g. datastructures or programs with IO. Create a denotation of programs over the system under test; e.g. for the stack example we can push, pop and get the size; we then implement a generator and shrinker for sequences of these denoted commands. Define a correct reference implementation of the system. Define an interpreter which will evaluate terms of the defined language of programs, while also managing an instance of the state of the system under test, as well an instance of the state of the reference implementation. Compare observable values of the two systems that are important with regards to the specification, e.g. outputs. Report failure and shrink the test case when the two systems diverge under evaluation.

:Nondeterminism:
    E.g. concurrent clients of a server, or nodes of a distributed system exchanging messages. Generate what each client or node does, interleave those programs in a random order, and run the interleaving sequentially against the system under test, checking that it behaves correctly whatever the order.

Let us consider the modeling of the stack example from earlier. First the reference model:

.. literalinclude:: ../../examples/modeling.py
   :language: python
   :start-after: # -- start: model --
   :end-before: # -- end: model --

Then a denotation of programs over the stack interface:

.. literalinclude:: ../../examples/modeling.py
   :language: python
   :start-after: # -- start: programs --
   :end-before: # -- end: programs --

A generator of programs, whose trimmer drops one operation at a time so failing programs shrink to the shortest sequence that still diverges:

.. literalinclude:: ../../examples/modeling.py
   :language: python
   :start-after: # -- start: generator --
   :end-before: # -- end: generator --

The evaluator runs a program against both the model and the implementation under test and compares what is observable:

.. literalinclude:: ../../examples/modeling.py
   :language: python
   :start-after: # -- start: evaluator --
   :end-before: # -- end: evaluator --

With all the pieces in place, we can now define a property that generates random stack programs, evaluates them against both the model and our implementation, and reports failure if the two diverge:

.. literalinclude:: ../../examples/modeling.py
   :language: python
   :start-after: # -- start: property --
   :end-before: # -- end: property --

Notice how the property is expressed at a high level: we simply state that running any random stack program should yield the same observable behavior from both the model and the implementation. The generator takes care of producing valid programs, the evaluator compares the two systems, and the shrinker will find a minimal failing program if the implementation diverges.

.. tip::

    If you would like to see an example of modeling in the real world, we would like to plug Typeset (one of our other projects); where modeling is used to test a more complex and performant implementation of a compiler of a DSL for pretty printers, via a much simpler and slower implementation of the compiler.

    `Typeset - An embedded DSL for defining source code pretty printers <https://github.com/soren-n/typeset-py>`_

State machines
^^^^^^^^^^^^^^
The stack example built every piece by hand: the denotation of programs, their generator and shrinker, and the evaluator. :code:`minigun.stateful` provides those pieces for any system with mutable state. We describe each command once: how it draws its arguments, when it may run (its precondition, over the model), how it changes the model (its next state) and what it must return (its postcondition, over the model before it ran). :code:`programs(machine)` then draws programs whose every step meets its precondition, and :code:`Program.run` runs one against a fresh system, checking every result against the model.

Let us consider a key-value store that keeps a count of its entries, and a leaky one that forgets to count down when a key is deleted:

.. literalinclude:: ../../examples/stateful.py
   :language: python
   :start-after: # -- start: system --
   :end-before: # -- end: system --

The model is a plain dict. It must never be changed in place, because generation and shrinking replay it through a program many times, so each next state is a new dict. Every function of a command gets the command's arguments, None for a command without :code:`arguments`. A deletion draws its key from the model, and says so in its precondition: the arguments function returns None when the model is empty, meaning the command cannot run yet, and the precondition keeps a shrunk program from deleting a key whose put was removed:

.. literalinclude:: ../../examples/stateful.py
   :language: python
   :start-after: # -- start: machine --
   :end-before: # -- end: machine --

The property runs each program against a fresh store:

.. literalinclude:: ../../examples/stateful.py
   :language: python
   :start-after: # -- start: property --
   :end-before: # -- end: property --

The store holds. Checking the leaky store instead, with :code:`check(behaves("leaky store behaves like a dict", LeakyStore))`, fails within a few attempts, and the program shrinks to the three steps that show the bug:

.. code-block:: text

    FAIL: leaky store behaves like a dict
    A test case of "leaky store behaves like a dict" raised ModelMismatch: Step 3, size(), returned 1, which its postcondition rejects in the model {}
    program = [put('a', 0), delete('a'), size()]

A failing program shrinks by removing steps, largest chunks first, then by shrinking the arguments of single steps, and only programs whose every step meets its precondition are tried. A run raises :code:`ModelMismatch` at the first step whose postcondition rejects its result, saying which step it was and in which model; an exception the system raises itself propagates as it is. The key above may shrink to :code:`'b'` or :code:`'c'` instead of :code:`'a'` in another run: the delete's key was drawn from the model, so changing the put's key alone would make the delete invalid.

Nondeterminism
^^^^^^^^^^^^^^
When several clients use a system at once, or the nodes of a distributed system exchange messages, the order in which requests and messages arrive is not under our control. Different runs of the same work may produce different results, depending on scheduling and network delays.

We do not need to run anything concurrently to test this. When each step runs to completion before the next one starts, such as a request handled by a server, a message handled by a node, or a transaction in a database, the order of arrival is the only nondeterminism there is. A generator can draw that order, and running the steps sequentially in that order then covers every behaviour the real system can have. The test stays reproducible from its seed, and a failing order shrinks like any other value.

:code:`g.interleave` draws one program from each of several generators, a list of steps per client or node, and merges them in a random order that keeps the order of each program. The interleaving shrinks each program with its own generator's shrinks, so a program keeps whatever structure its generator gives it, and it shrinks toward fewer switches between programs, so a counterexample keeps only the switches it needs.

Let us consider a replicated register, as found in distributed key-value stores. Each node holds a replica; a client writes a value at a node with a timestamp, and the node sends the write to every other node. A replica keeps the write with the latest timestamp, and when two writes have the same timestamp the node that wrote it breaks the tie. :code:`RacyReplica` gets that last part wrong: it compares timestamps only, so of two writes with the same timestamp the one that arrives last wins:

.. literalinclude:: ../../examples/nondeterminism.py
   :language: python
   :start-after: # -- start: replica --
   :end-before: # -- end: replica --

What can happen in the network are writes at a node and receipts of messages from another node:

.. literalinclude:: ../../examples/nondeterminism.py
   :language: python
   :start-after: # -- start: events --
   :end-before: # -- end: events --

The simulation runs the events against the replicas, connected by first-in first-out channels, as TCP connections would be. A node receiving from an empty channel is waiting, so nothing happens. The network delivers every message eventually, so the simulation ends by delivering what is still in flight:

.. literalinclude:: ../../examples/nondeterminism.py
   :language: python
   :start-after: # -- start: simulation --
   :end-before: # -- end: simulation --

Each node's program is a list of writes and receipts, and the schedule interleaves the programs of all nodes:

.. literalinclude:: ../../examples/nondeterminism.py
   :language: python
   :start-after: # -- start: generator --
   :end-before: # -- end: generator --

The property needs no reference model of the schedule. It states what the replicas must agree on once the network is quiet, whatever order the messages arrived in: they converge on the same value:

.. literalinclude:: ../../examples/nondeterminism.py
   :language: python
   :start-after: # -- start: property --
   :end-before: # -- end: property --

The correct replicas converge. Checking the racy ones instead, with :code:`check(converges("racy replicas converge", RacyReplica))`, finds a counterexample within a few attempts and shrinks it to two writes:

.. code-block:: text

    FAIL: racy replicas converge
    A test case of "racy replicas converge" failed with the following counter example:
    events = [Write(node=2, value=1, time=9), Write(node=1, value=0, time=9)]

Two nodes write different values at the same time before either hears of the other's write. Each node then receives the other's write last and adopts it, so the replicas swap values and never agree. The timestamps do not shrink to zero, because shrinking either one alone would break the tie that the failure needs. Had either node received the other's write before writing its own, the replicas would have converged; the interleaving is what exposes the bug.

.. note::

    This works because every step runs to completion before the next one starts. A race *within* a step, such as two threads interleaving the read and the write of :code:`self.value += 1`, needs interleaving points inside the steps, for instance generator functions that :code:`yield` where another client may run, or :code:`await` points in asynchronous code. Races inside native code that runs in parallel are beyond what a generated schedule can reach.

Filesystem fixtures
-------------------
Some laws need a place on disk: a file to round-trip through, or a directory of inputs to copy and mutate. :code:`minigun.fixture` provides directories under :code:`.minigun` for this. :code:`temporary_path` gives a fresh directory that is removed when the run ends, optionally populated with a copy of a source directory:

.. literalinclude:: ../../examples/fixtures.py
   :language: python
   :start-after: # -- start: temporary --
   :end-before: # -- end: temporary --

:code:`permanent_path` gives a fresh directory that outlives the run, for artifacts you want to inspect afterwards, such as renderings of generated structures. Create it once, when the module loads, so a run produces one directory rather than one per attempt:

.. literalinclude:: ../../examples/fixtures.py
   :language: python
   :start-after: # -- start: permanent --
   :end-before: # -- end: permanent --

Cleanup is scoped to the run that created the paths: a Minigun test that itself runs Minigun does not disturb the outer run's fixtures. In a run with several jobs, the temporary paths a worker process creates also belong to the run and are removed when it ends.

Running specifications programmatically
---------------------------------------
Tools that embed Minigun have two entry points below the CLI. :code:`minigun.orchestrator.run` is the CLI's behaviour as a library call: a time budget, a seed, and a reporter chosen by :code:`OutputMode`:

.. literalinclude:: ../../examples/programmatic.py
   :language: python
   :start-after: # -- start: run --
   :end-before: # -- end: run --

A :code:`RunConfig` with :code:`jobs` greater than one evaluates in worker processes, which cannot be handed the specifications themselves: give each :code:`TestModule` a :code:`load`, a picklable callable such as a module-level function or a :code:`functools.partial` of one, that returns the module's specification in a worker. Workers are started with :code:`spawn` on every platform, so the program's entry point must be guarded by :code:`if __name__ == "__main__":`.

The other options of the CLI are fields of :code:`RunConfig` too. :code:`select` holds the patterns of :code:`--select`: give :code:`run` whole specifications and it prunes them itself, raising :code:`SpecificationError` for a pattern that matches no property. :code:`regressions` is the directory of :code:`--regressions`, whose files are checked against every property, selected or not, before anything runs, raising :code:`RegressionsError` from :code:`minigun.regressions` for a file it cannot read or an entry naming a property the module does not define. The CLI also refuses a file named after no module of its test directory; :code:`run` cannot tell, since it is given only the modules to run, so call :code:`check_modules` from :code:`minigun.regressions` with the names of all of them first. :code:`verbose` shows shrink paths. :code:`footprints` is the file of :code:`--footprints`, and :code:`changes` a :code:`minigun.footprint.Changes`, made by :code:`minigun.changes.since` or :code:`listed`, which needs it; footprints are relative to the current directory, and :code:`FootprintsError` reports a file :code:`run` cannot read.

Below that, :code:`minigun.specify.evaluate` runs a specification with an allowance of your choosing and hands every property's :code:`Outcome` to a callback: whether it held, attempts and discards, the counterexample with the attempt that found it, and the reason when the failure is not a counterexample. An optional :code:`on_found` callback receives each counterexample that makes a property fail as soon as it is found, before it is shrunk, and :code:`Allowance(shrink_deadline=...)` bounds the shrinking with a :code:`time.perf_counter` instant. An optional :code:`recorded_for` callback gives each property recorded draws to replay before its attempts, as :code:`Recorded` values of a seed, an attempt index and the canonical text of what it drew (:code:`drawn_text` of :code:`redraw`), and an outcome's :code:`stale` lists those that drew something else; a counterexample's :code:`seed` is set when it came from one, and its :code:`path` holds the arguments of every shrink step.

.. literalinclude:: ../../examples/programmatic.py
   :language: python
   :start-after: # -- start: evaluate --
   :end-before: # -- end: evaluate --

Both resolve the specification before anything runs, raising :code:`SpecificationError` for a parameter without a generator or a duplicate description. :code:`minigun.specify.first_arguments(resolve(prop), seed, n)` gives the arguments of a property's first :code:`n` attempts in a run with a seed, as :code:`--examples` prints them.

Summary
-------

Let us end this tutorial with a brief summary of what we covered:

* Why we want to do testing, and what the problems are.
* What property-based testing is, and what problems it solves.
* QuickCheck is a conceptual framework for property-based testing, and Minigun is an instantiation of it.
* Learned how to define basic specifications.
* Learned how to compose specifications.
* Learned how to abstract over specifications.
* Learned how to make user defined generators and shrinkers.
* Learned about bounded domains, preconditions and declaring effort.
* Learned how to look at the test data with examples, labels and coverage requirements.
* Learned about modeling, and testing systems with mutable state as state machines.
* Learned about testing nondeterministic systems by generating random operation orderings.
* Learned about filesystem fixtures and running specifications from your own tools.

Moving on from this tutorial, please:

* Consult the reference to see what else is available in Minigun's toolbox.
* File an issue if you find anything that is broken or missing!

**Happy testing!**
