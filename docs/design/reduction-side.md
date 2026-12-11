# The reduction side - from a source of truth to one declaration snapshot, and the adapter that proposes against it

- **Status:** living
- **Describes:** `src/crosslink/project.py`, `src/crosslink/dbt.py`,
  `src/crosslink/declarations.py`, `src/crosslink/context.py`,
  `src/crosslink/model.py`, the seam they satisfy in
  `src/crosslink/protocol.py`, the contract that checks them in
  `src/crosslink/conformance.py`, the formats built to fail it in
  `src/crosslink/conformance_calibration.py`, and the model-backed proposer
  at the bottom of `src/crosslink/generate.py` (`render_request`,
  `claude_proposer`, `GenerationError`)
- **Reviewed:** 2026-12-11 - every line reference, each against the file
  it cites, at `a2bf5e8`: a range that did not hold there was rewritten,
  and so were two passages the re-read found the cited code contradicts.
  Nothing else re-read.

A design document, as `docs/design/README.md` defines one: it **describes
and never decides**. Every
decision it touches cites the record that made it - a bare `ADR-NNNN` below
is this corpus's; nothing is settled by
appearing here. It exists because the read side is stated nowhere else as a
shape: the
reduction is what `write-path.md`'s first box (`ProjectTree.reduce()`) hands
downstream, and adding a third format needs the reduction shape and the
conformance contract, which no other document holds.

## What decided this shape

- **ADR-0001** - the seam is tiered and a tier is *checked*, never claimed:
  a format implements the tiers it can serve and does not implement the
  rest, and `isinstance` against a nested protocol is what says which.
- **ADR-0002** - a proposal is made against code, never the declarative
  layer. On the read side that decides *direction*: the reduction reads a
  source of truth and never writes one, and the Dagster format stops at
  tier 2 because its truth is regenerated from elsewhere.
- **ADR-0003** - a proposal is verified against the reduction it claims to
  change. The reduction is therefore the oracle's eyes, and what it cannot
  see is the oracle's blind spot (`write-path.md`, "What the oracle can
  say"); this document says what it sees.
- **ADR-0004** - the first wire payload is a fingerprint. The fingerprint
  *itself* is this side's to compute (`model.py`); the payload and envelope
  are drawn in `write-path.md`.
- `src/crosslink/PROVENANCE.md` - the read side shares its origin with the
  public `dagster-dex` and depends on it nowhere; `dex.py`, that package's
  mapping onto an engine's model, is deliberately not here.
- One rule the modules carry and no record states: the reduction settles a
  conflicting duplicate identity itself, so no snapshot holds one. Both
  formats and both parsers carry it; where each does is anchored below.

## The neutral model, and its four departures

`model.py` is the vocabulary every format reduces *to*. Its module docstring
(l.3-35) names four departures from the dbt-shaped model it could have
reused, each a decision the code carries rather than makes:

| departure | where it lands | what it refuses |
| --- | --- | --- |
| a key is a tuple of columns, always | `DeclaredKey.columns` (l.249); `is_composite` is `len > 1` (l.256-258) | a single-column grain as a different kind of thing |
| there is no project directory | `ProjectDeclarations` has `format` and `name` and no path (l.408-417); `context.py` holds the construction question instead | a path-free format carrying an empty or misleading field |
| freshness is a tri-state | `Freshness.NOT_APPLICABLE` (l.71-87) | "nothing to be stale about" reading as "checked, current" |
| a required field refuses invention | `ExternalSource.system` required, `__post_init__` raises (l.145, l.152-154) | a fabricated source system indistinguishable from a declared one |

The snapshot is `ProjectDeclarations` (l.398-438): `format`, `name`, six
declaration nouns - `models`, `sources`, `declared_keys`, `declared_joins`,
`semantic_models`, `metrics` - plus `freshness` and `notes`. `is_empty`
counts sources too (l.419-435). `notes` is the one channel by which a reduction
degrades *with a reason* rather than raising; every "never raises" claim
below is honoured through it.

Three predicates hold rules the reductions' notes share with `findings`,
each docstring saying so: `absent_join_sides` (l.193-205), which `findings`
calls, and which the reductions reach through `dangling_declaration_names`
(l.208-223), which both reductions call for their notes; and
`unknown_reader_names` (l.226-236), which the asset-graph reduction calls
for its notes, and whose rule the findings layer's stale-reader kind
applies. `source_identity`
(l.165-176) is the triple `(system, schema_name, table)`, *not* `identifier`,
which omits the schema, and `source_sort_key` (l.179-190) orders a source
collection and tolerates `None`. Each docstring names the disagreement that
put it there.

## Two formats, one snapshot

Drawn from the signatures, READ. Both constructors take plain
data; the one method per format that touches the world is a classmethod, and
importing either module imports no orchestrator and no dbt.

```mermaid
flowchart LR
    G["a live asset graph - keys, metadata_by_key, asset_deps"] -->|"DagsterProject.from_asset_graph()"| DP["DagsterProject - models + three text mappings"]
    T["a dbt tree - dbt_project.yml, models/**/*.sql, *.yml"] -->|"DbtProject.from_directory()"| DB["DbtProject - {relative path: text}"]
    DP -->|"declarations()"| P["parse_declarations, parse_semantics, parse_source_declarations"]
    DB -->|"declarations() - header, route, models from SQL"| P
    P --> C["ProjectDeclarations - format, name, six nouns, freshness, notes"]
    DP -->|"fingerprint()"| F["layered_fingerprint(models, sources) -> Fingerprint"]
    DB -->|"fingerprint() - via declarations()"| F
    C -.->|"snapshot_digest - wire.py, drawn in write-path.md"| W["the fingerprint payload"]
    F -.-> W
```

### The asset-graph format (`project.py`)

`DagsterProject` (l.74) reaches tier 2 and stops. It has no `propose_edits`
at all (l.78-80), and `isinstance(project, EditableProject)` reads `False`.
The records for why are ADR-0001 and ADR-0002, and the module docstring
cites the first (l.5-9).

**Construction is duck-typed.** `from_asset_graph` (l.198-270) reads three
attributes named structurally in two unexported protocols, `_AssetKey`
(l.43-48, one attribute: `path`) and `_AssetDefinition` (l.51-68: the
attributes `keys`, `metadata_by_key` and `asset_deps`). Nothing imports the orchestrator - the
package docstring (`__init__.py` l.5-9) says so. The reduction is: model name = the key's last path segment
(l.256); `depends_on` = the parents' last segments, sorted (l.257-259);
`layer` = `metadata["layer"]`, lower-cased, or `None` (l.253, 260).

**Duplicates are refused against the raw definitions, case-folded, before
any graph is built** (l.237-246, with the docstring at l.215-226), and the
refusal is an *error*, not a note. The constructor repeats the same
refusal (l.94-108) so a project built from plain data cannot
carry what `from_asset_graph` would have refused.

**What the graph cannot supply is declared.** Three text mappings ride
beside the models: `declaration_sources` (the schema-test vocabulary: keys
and joins), `semantic_sources` (semantic models and metrics) and
`source_declarations`, keyed by the *reading model* rather than by file path
(l.113-117); `ExternalSource` (`model.py` l.111-162) is the type a stated
read becomes. `from_asset_graph` passes the mapping through untouched (l.228-232).

**`declarations()` never raises** (l.121-179). It runs the three parsers,
gathers their notes, then adds two of its own: declarations naming models
the graph does not build (kept, with a note, l.129-132 and l.144-150) and
sources attributed to readers the graph does not build (l.152-163, named
apart because the cause differs). `freshness` is `NOT_APPLICABLE` because
there is no compiled artifact between the graph and the reduction to fall
out of date (l.174-177).

**`fingerprint()`** (l.183-194) parses the source declarations and calls the
shared `layered_fingerprint` - every decision about what a layer's hash
covers lives there, once.

### The dbt format (`dbt.py`)

`DbtProject` (l.105) is the second format. It takes `{relative path: text}`
(l.117-123, backslashes
normalised to forward slashes so a tree built on Windows reads identically);
`from_directory` (l.232-283) is the only thing that touches a disk; a file
it cannot read, and one that a link resolves to outside the root, each
become a walk note surfaced by `declarations()` rather than a raise or a
read (l.252-264). It also stops at tier 2, with no `propose_edits`
(l.106-113). The Dagster absence is structural; this one is provisional.

Three decisions its module docstring states (l.19-42), described here by
what the code does:

- `ref()` and `source()` calls are matched by a regex over the SQL text
  (`_REF_CALL` l.90-95, `_SOURCE_CALL` l.96-99); nothing renders Jinja, and nothing
  imports dbt. A call inside a SQL comment matches; a Jinja comment
  `{# ... #}` is stripped first (`_JINJA_COMMENT`, l.89, applied at l.402
  and l.423). An expression the regex does not match adds no edge.
  Neither does a `ref()` with `v=` or `version=`, a model version, which is
  noted instead (`_sql_refs`, l.429-447), as
  [#48's ruling 3.1](https://github.com/catincloud-labs/crosslink/issues/48#issuecomment-7596913550)
  rules.
- `freshness` is `NOT_APPLICABLE` (l.28-34, l.216).
- `read_by` is built from the `source()` calls found in the *kept* models'
  files only (l.146-160, `_readers_by_table` l.418-426), and this format has no
  note for readers that do not exist (l.36-42).

The walk in pieces: `_project_header` (l.287-320) reads `dbt_project.yml`
and falls back, with a note, to the name `"unnamed"` on every failure shape
(missing, unreadable, not a mapping, no name), and to the model paths
`("models",)` on the first three;
`_normalized_model_paths` (l.461-534) reads `model-paths` for the router
and the disk walk alike. It drops `.` segments, and empty segments except a
leading one, which makes the entry absolute, so `./models`, `models/` and
`models/./staging` route as `models` and `models/staging` do; and it drops,
noting each, an absolute entry, an entry with a `..` segment, and an entry
left empty; `_route`
(l.322-367) sorts files under the model paths into the parsers' channels **by
top-level key**, so one schema file carrying `models:` beside `sources:`
feeds two parsers, and a file declaring none of the four vocabularies is
noted; `_models_from_sql` (l.369-416) turns each SQL file into a model,
named by its stem, depending on its `ref()` targets other than a model
version, and layered by its
first directory below the model path (`_layer_of`, l.450-458); on a
**duplicate stem it keeps the first in path order with a note**
(l.396-401).

One shape is surfaced twice, deliberately (l.162-195): a `source()` read no
declaration covers is a note *and* a lineage edge on the reading model by
bare table name, because the SQL states the read and dropping it would hide
the "graph reads something nothing declares" contradiction in exactly this
format - parity with the Dagster reduction, which surfaces the same class as
a `depends_on` entry, is the findings layer's stated test.

### The parsers (`declarations.py`)

Three functions, none of which raises on bad input (l.12-15): an unreadable
or contradictory file is skipped, with a note. Which of dbt's spellings
they read, for both formats, is stated once, in the README's *Which of
dbt's spellings it reads*; this section describes the code that reads them.
They read the column tests `unique` and `relationships`
(`_single_column_keys`, l.328-354); `not_null` is accepted and reaches no
key and no join there, as any other column test does. They read
`unique_combination_of_columns` for a composite key, bare or as
`dbt_utils.unique_combination_of_columns` (`_COMPOSITE_TEST` and
`_COMPOSITE_NAMES` l.277-279, read by `_composite_keys` at l.308).
An entry's tests are read under `tests:` and `data_tests:` both
(`_entry_tests`, l.185-198), a test named by `test_name:` is read
(`_test_names`, l.131-162), and a test's inputs are read beside its name or
under `arguments:` (`_test_arguments`, l.165-177). How each form of dbt's
spelling is read is
[#48's decision 3](https://github.com/catincloud-labs/crosslink/issues/48#issuecomment-7596713485).
Three of its readings depart from dagster-dex's, and each is stated in the
docstring of the code that reads it, as
[#48's ruling 1.2](https://github.com/catincloud-labs/crosslink/issues/48#issuecomment-7596043774)
rules: a composite under a prefix other than `dbt_utils.` is no key
(`_composite_keys`, l.287-294), a `source()` as a relationship's target
is no join (`_relationship_target`, l.93-101), and two keys are one only
when written identically
(`_once`, l.262-270, [#48's ruling 3.3](https://github.com/catincloud-labs/crosslink/issues/48#issuecomment-7600852469)).

- `parse_declarations` (l.201-246): keys and joins. A
  `unique_combination_of_columns` test on a model and a column's `unique` are two
  tests dbt runs, and **both are read, with no note** (l.238-244). Every
  composite a model declares is read. A key written identically more than
  once, in one file or across files, is read once, and two keys are one
  only when they are the same model, the same columns in the same order
  and case, and the same source, so a composite is never one key with a
  column's `unique` (`_once`, l.249-273). `relationships` becomes a `DeclaredJoin` whose
  target is resolved by `_relationship_target` (l.76-110): `ref('x')` or the
  two-argument form (model second, the same reading `dbt.py`'s regex
  applies). Anything else is refused with a note rather than half-parsed,
  a bare name included, and the note names a model version or a `source()`
  by its form (`_relationship_join` l.357-387, `_unread_target_form`
  l.113-128).
- `parse_source_declarations` (l.390-456): keyed by the reading model. Two
  models declaring one table yield **a single source that both read**
  (l.401-405, and `_declare_tables` l.492-503); columns are unioned in first-seen order
  because a narrower list is a narrower statement, not a contradiction. A
  file that parsed but declared no table is the failure worth naming
  (l.443-450): it reads as "this model has no external reads", a claim
  indistinguishable from having no file. The result is sorted by
  `source_sort_key`, never the raw identity triple, because the triple holds
  `str | None` and sorting it is a `TypeError` on valid input (l.452-456).
- `parse_semantics` (l.507-544): semantic models and metrics, each carrying
  a `definition_sha` over a sorted re-dump of its entry (l.585, l.600). The
  duplicate rule is stated here (l.512-517) and carried by `_converge`
  (l.557-571): a repeat with identical content collapses, and with different
  content **the first is kept and the others are noted**.
- A file in dbt's newer semantic-layer spelling gets one note naming it
  from each parser that reads it, `parse_declarations` (l.228) and
  `parse_semantics` (l.539) (`_newer_spelling_note`, l.641-656), so the dbt
  format, which routes a file holding `models:` and `metrics:` to both,
  notes such a file twice. What is read from it does not change.

### The construction question (`context.py`)

`protocol.py` leaves construction out of the seam (l.23-27 of that file).
`ProjectContext` (`context.py` l.31-61) holds it: two fields, `repo_root`
(`None` with no repository) and `options`, the format's own coordinates,
handed on untouched. Its docstring carries two rules: refuse an option you
cannot honour rather than accept and ignore it, and **no secret arrives
here**. Read, and found none: `git grep -l ProjectContext -- '*.py'` returns only
`context.py` and `__init__.py`. Neither format's constructor
takes a `ProjectContext`, so the contract is stated ahead of its consumer.

## The seam, and the contract that checks it

`protocol.py` (l.45-126) nests three `runtime_checkable` protocols -
`ProjectSource` (`declarations()`), `FingerprintedProject` (`+ fingerprint()`),
`EditableProject` (`+ propose_edits()`) - and `tier_of` tests from the most
specific down (l.112-126). Why tiers rather than capability flags is
ADR-0001, whose own text says the design predates it. The tier-1 contract is
behavioural: `declarations()` **must not raise** (l.58-66), which no
shape check can see.

`conformance.py` ships that behavioural half as an importable contract,
inside the package so an implementer outside it can run it (l.5-8). Subclass
`FingerprintedProjectContract` and implement `make_project(declarations,
semantics, sources)` (l.244-255); every arm runs. What the arms assert, READ:

| arm (tier 1, `ProjectSourceContract`, l.235-497) | the failure it exists for |
| --- | --- |
| `test_satisfies_the_tier_one_protocol`, `test_declares_a_stable_format_name` | shape, and a `format` a registry could resolve |
| `test_an_empty_project_never_raises`, `test_malformed_input_never_raises`, `test_malformed_input_is_explained_rather_than_silent` | raising on absent or malformed input, or degrading with no note (l.29-34, l.284-290) |
| `test_a_malformed_source_declaration_never_raises_and_is_explained` | the same on the *other* parser, tested on its own (l.293-295) |
| `test_a_single_column_key_is_read` | a one-column key not read, or read as anything but its one column (l.305-310) |
| `test_a_composite_key_keeps_every_column_and_their_order` | a truncated key; the fixture has four columns, so a format that special-cases pairs fails it (l.103-105) |
| `test_a_declared_join_carries_both_sides` | a declared join read with a side or its columns missing (l.325-332) |
| `test_a_dangling_join_side_is_agreed_by_notes_and_findings` | the notes and `findings` disagreeing about one snapshot - the tripwire for `absent_join_sides` (l.334-346) |
| `test_a_key_listed_under_data_tests_is_read`, `test_a_composite_key_listed_under_data_tests_is_read` | a key listed under `data_tests:`, dbt's current key, on a column or on a model, read as no key (l.361-380) |
| `test_a_composite_key_with_its_columns_under_arguments_is_read`, `test_a_join_with_its_inputs_under_arguments_is_read` | a composite's columns, or a relationship's `to` and `field`, under `arguments:`, where dbt asks for them, read as none (l.382-404) |
| `test_semantic_models_and_metrics_are_read` | semantic models and metrics declared and not read (l.406-411) |
| `test_an_external_source_is_read_and_attributed_to_its_reader` | a source read without its system, schema, table, columns or the model that reads it (l.415-425) |
| `test_a_source_requires_a_system_it_cannot_invent` | a placeholder system, and with it a finding about a table under a system nobody declared |
| `test_mixed_schema_presence_under_one_system_never_raises` | the `None`/`str` sort crash on valid input; asserts the canonical order, unschema'd first |
| `test_one_table_declared_twice_is_one_source_with_two_readers`, `test_a_project_that_only_declares_sources_is_not_empty` | double-counted contracts; sources not counting as a statement |
| `test_the_declared_channel_is_not_vacuous` | the builders producing nothing while every arm above still passes (l.479-491) |
| `test_freshness_is_never_a_bare_boolean` | "current" where the honest answer is "not applicable" |

| arm (tier 2, `FingerprintedProjectContract`, l.500-556) | the failure it exists for |
| --- | --- |
| `test_satisfies_the_tier_two_protocol`, `test_a_fingerprint_is_stable_across_calls`, `test_fingerprinting_never_raises_on_an_empty_project` | an unstable or raising fingerprint |
| `test_two_identical_projects_fingerprint_alike` | two identical projects reading as drift |
| `test_gaining_an_external_source_is_visible_as_drift` | a new warehouse dependency reading as no change |
| `test_repointing_a_source_to_another_schema_is_drift` | a hash over only the table's name, which misses a dataset swap (l.546-548) |

The contract's `make_project` takes three arguments, all of them required
(l.22-27), and the arm names become public surface when a format depends
on them (l.36-38).

Which format passes is a value the suite returns, not a claim this file
makes: `tests/test_conformance.py` l.26 and l.37 subclass the tier-2
contract for `DagsterProject` and `DbtProject`. The dbt adapter's docstring
(l.38-49) is worth reading for how the *derived* `read_by` meets a contract
keyed by a *declared* reader: it generates a reader model per channel key
whose SQL `source()`-references every table its file declares, so
attribution is genuinely derived by the format rather than replayed from
the test's key. The negative arm ships beside the contract:
`conformance_calibration.py` holds stand-in formats that refuse malformed
input, swallow it silently, fingerprint unstably, read no tests under
`data_tests:`, or read no test's inputs under `arguments:`, each wrapping a
real `DagsterProject`, and `tests/test_conformance_calibration.py` asserts that
each fails the *named* arms and no others, as `write-path.md` describes ("The
seam the path hangs off").

## What the fingerprint sees, and what it cannot

`Fingerprint` (`model.py` l.307-335) is `layers: {layer name: hash}` plus
`models: tuple[str, ...]`: one hash per layer, not one for the whole
(l.316-318). `changed_layers` (l.324-335) returns every layer whose hash
differs, **including a layer that only one side has**.

`layered_fingerprint(models, sources)` (l.338-395) is the house shape, shared
by both formats so what a layer's hash covers is decided once. Its inputs,
READ from the code:

- Models group by `layer or "unassigned"` (l.372). Each layer's hash is over
  `name(dep,dep,...)` lines, models sorted by name (l.374-382) - so
  **dependencies are in the hash**.
- When any source is declared, a `"sources"` entry hashes
  `system.schema.table` lines in canonical order (l.384-393), and there is
  **no such entry when no source is declared**. A real layer literally
  named `"sources"` has its hash *combined* with the source hash, not
  overwritten (l.391-392); a layer literally named `"unassigned"` is
  indistinguishable from the layerless by construction - both caveats travel
  with the function (l.360-366).

**Four of the six nouns are outside every layer hash.** `declared_keys`,
`declared_joins`, `semantic_models` and `metrics` are not inputs to
`layered_fingerprint`; only `models` (name, dependencies, layer) and `sources`
(identity) are. A key widened, a join re-pointed, a metric's measure changed -
none moves any layer's hash. That is why the wire payload carries a second
digest beside the layers: `snapshot_digest` (`wire.py` l.140-163) hashes the
canonicalised snapshot over `format`, `name` and **all six nouns**, with
`freshness` and `notes` on a drop-list rather than the nouns on an include
list. The comparer then reports a change only the digest sees as a `DRIFT`
with `digest_changed` true and no changed layers - the digest-only shape
`write-path.md` draws and ADR-0004 prices. This document's contribution is
the input list: what reaches a layer hash is exactly the two collections
named above, and nothing else.

Two more things the reduction does not see, stated in the modules and
carried here: **column-level anything** except a source's declared column
names (`ExternalSource.columns`, unioned, and not part of any hash), and
**declaration text the parsers ignore** - a `not_null` test, a description,
a tag. ADR-0003 prices that as the oracle's structural blind spot; the
target project's own suite is the second verifier.

## The proposer adapter

Everything from `generate.py` l.299 down is **one adapter behind the
`Proposer` seam** (l.220: `Callable[[ProposalRequest], TreeEdit]`), and the
loop above it is proven on hand-written proposers with no network anywhere
near it (module docstring l.18-24; the loop itself is drawn in
`write-path.md`, "The search, as a sequence"). This section describes only
the adapter.

Where it sits in the reduction's terms: a `ProposalRequest` (l.202-215)
carries the `ProjectTree` - the plain-data inputs `DagsterProject` is
constructed from (`verify.py` l.61-84), so the proposer edits **the inputs to
the reduction, never the reduction** (ADR-0002) - the stated `Delta`, and
the refused `Attempt`s so far. A `TreeEdit` (l.83-175) sets or removes
entries in the tree's models and in its three text mappings, and `apply`
compiles it to a `Patch`, the same type a hand-written proposal is.

Three pieces, and what each may not do:

- **`render_request`** (l.433-479) is pure. It renders the tree entry by
  entry, its declaration text as written, the stated delta as its dataclass
  repr, and each refused attempt with its per-noun disagreement or the
  sandbox's error: what the request holds, and no more (l.208-210).
- **The reply is schema-constrained, then re-validated.** `_EDIT_SCHEMA`
  (l.344-367) states the exact shape with `additionalProperties` refused
  everywhere; entries are `{key, value}` pairs rather than objects so the
  schema can say so (l.325-330). `_edit_from_json` (l.393-421) then
  applies the duplicate rule the schema cannot express: a repeated identical
  entry collapses, and a key given two values refuses (`_entries`,
  l.381-390). Every model value is built by `ProjectModel`'s own
  constructor (l.403-415).
- **`claude_proposer`** (l.482-525) takes an injectable client shaped like
  the SDK's; when omitted, `anthropic` is imported in this function alone
  (l.504-507) - the `generate` optional extra, the `generate` entry under
  `pyproject.toml`'s `[project.optional-dependencies]`, which says the
  coupling a package declares should be exactly the coupling its code has -
  and the client finds its credentials in the operator's environment on each
  call, so the adapter keeps none (l.493-497). The returned proposer raises
  `GenerationError` (l.77-80) for a failed channel, as when a response
  stopped for a refusal or at the token ceiling (l.517-521); a search that
  does not close is a `Generation`, and wrong input a `ValueError`.

Defaults READ: `model="claude-opus-5"`, `max_tokens=16000`
(l.485-486). The system prompt (`_SYSTEM`, l.369-378) tells the model that
an edit doing more than the delta states is refused even if the extra work
looks like an improvement - the oracle's "closes means equals" rule, stated
to the searcher in advance. Not read: any calibration run of this adapter
against a live model. The suite exercises it with a duck-typed stand-in
(l.303-304); the roadmap's step 5 says "if the model disappoints, the system
still accepts human patches and proves they did what was intended".

## Sharp edges a reader should carry

- **Two formats treat duplicates differently.** A duplicate model name is an
  *error* in the Dagster format and a *note* in the dbt format, which keeps
  the first in path order. Each module's docstring gives its reason
  (`project.py`'s `from_asset_graph`, `dbt.py`'s `_models_from_sql`).
- **What a layer is belongs to each format.** Medallion tier from asset
  metadata in one format, first directory under `model-paths` in the other;
  the comparer needs only that a format compute it identically each time. Two formats
  are not required to fingerprint alike, and the shared symbol exists to
  stop a drift channel, not to promise cross-format equality (`model.py`
  l.341-346).
- **`"sources"` and `"unassigned"` are reserved by collision, not by rule.**
  A model layer with either name changes what the fingerprint means without
  anything refusing it; the caveat lives on `layered_fingerprint` and
  nowhere else.
- **`context.py` has no caller yet** (read, not assumed: the grep above).
  The construction contract is stated ahead of the first format that takes
  it; the first format that resolves by name is the first consumer of this
  contract.
- **The proposer edits inputs, the oracle reads outputs.** Nothing in the
  adapter may reach the reduction, the verdict, or a credential; it sees one
  rendered request and returns one edit.

When a claim above stops being true, the change that falsifies it edits this
document in the same pull request (`docs/design/README.md`). Every file this
document describes is in this repository.
