# Changelog

**This is not a release log.** A release's summary is on its GitHub
release, which `gh release view <tag> --repo catincloud-labs/crosslink`
prints. This file is the history home of every living document here that has
no `<name>.history.md` tracked beside it (`AGENTS.md`, *Living documents and
records*). When a sentence in such a document is found dead, the change that
finds it rewrites the sentence where it stood and moves the old text here,
quoted, under a heading that names the document and the section it came
from, with the date it was read and what it was read against. This lead is
living; the entries below it are the record: read each as of when it was
written.

## `README.md`, *What the comparer and the producer write*, a fourth time

Read 2026-12-27 against `src/crosslink/serve.py` at `fc5578c`, in the change
that has the comparer read a whole request against one deadline and handle a
limited number of connections at once. A `refused` line now also records a
connection refused before its request is read, which the row left out. The row
was rewritten to name it. It read:

> | comparer | `"event": "refused"` | `serve.EVENT_REFUSED` | a request refused, its layer and its control saying where and why |

## `AGENTS.md`, *Repo conventions*, what `power-of-ten.json` declares, again

Read 2026-12-27 against `power-of-ten.json` at `fc5578c`, in the same change.
The declaration gained two reads, the whole of a request against one deadline
and what a refused connection still sends, each with its reader and its
violator, and the bullet was rewritten to list them. The two sentences read:

> Rule 3 lists `src`'s reads of what another process sends: the comparer's receive, bounded at a whole frame at `ration`'s maximum and read by `tests/test_serve.py::TestTheReceiveIsBounded`; the comparer's drain of what a client still sends after a refusal decided from its request's head, bounded in bytes and in time by `drain_bytes` and `drain_seconds` in `src/crosslink/serve.py` and read by `tests/test_serve.py::TestTheDrainIsBounded`; the producer's read of the body of the comparer's answer, bounded at `MAX_ANSWER_BYTES` and read by `tests/test_produce.py::TestTheAnswerIsBounded`; and every byte `http.client` reads for an answer, bounded in number by `_MAX_RECEIVED_BYTES` in `src/crosslink/produce.py` and in time by the post's timeout, and read by `tests/test_produce.py::TestTheWholeAnswerIsLimited`. Each names a violator: for the receive and the answer's body, one that refuses too late, for the drain, one that reads until the client closes, and for the whole answer, `http.client`'s own reader.

## `SECURITY.md`, *The surface, stated honestly*, the producer's answer

Read 2026-12-27 against `src/crosslink/produce.py` at `d4588be`, in the change
that has the producer count every byte `http.client` reads for an answer, and
hold the whole answer to one deadline. The maximum was on the
body alone, and nothing counted what `http.client` reads around a body, so the
sentence held for the body and not for the answer. It was rewritten to name
both maximums, what counts and the deadline. It read:

> It reads the answer up to `MAX_ANSWER_BYTES`, in `src/crosslink/produce.py`, on a success and on a refusal alike, a redirect being one, and refuses a longer one with the rest left unread.

## `README.md`, *What the comparer and the producer write*, a third time

Read 2026-12-27 against `src/crosslink/produce.py` at `d4588be`, in the same
change. The producer's `unreachable` row left out an answer that keeps arriving
and is not whole in time, which now ends a run. The row was rewritten to name
it. It read:

> | producer | `"event": "unreachable"` | `produce.EVENT_UNREACHABLE` | nothing answered in HTTP, or the answer could not be read whole, nested too deep for JSON, or ran past the most the producer reads |

## `docs/design/write-path.md`, *The producer as a process*, the diagram's answer, a fourth time

Read 2026-12-27 against `src/crosslink/produce.py` at `d4588be`, in the same
change. The diagram's last message named the body's maximum alone, and was
rewritten to name the maximum in all and the deadline. It read:

> C-->>P: status + answer - line `answered` (or `unreachable` if nothing answered in HTTP, or the answer could not be read whole, nested too deep for JSON, or ran past MAX_ANSWER_BYTES)

## `AGENTS.md`, *Repo conventions*, what `power-of-ten.json` declares

Read 2026-12-27 against `power-of-ten.json` at `d4588be`, in the same change.
The declaration gained a read, every byte `http.client` reads for an answer to
the producer, with its reader and its violator, and the bullet was
rewritten to list it. The two sentences read:

> Rule 3 lists `src`'s reads of what another process sends: the comparer's receive, bounded at a whole frame at `ration`'s maximum and read by `tests/test_serve.py::TestTheReceiveIsBounded`; the comparer's drain of what a client still sends after a refusal decided from its request's head, bounded in bytes and in time by `drain_bytes` and `drain_seconds` in `src/crosslink/serve.py` and read by `tests/test_serve.py::TestTheDrainIsBounded`; and the producer's read of the comparer's answer, bounded at `MAX_ANSWER_BYTES` and read by `tests/test_produce.py::TestTheAnswerIsBounded`. Each names a violator: for the receive and the answer, one that refuses too late, and for the drain, one that reads until the client closes.

## `README.md`, *What the comparer and the producer write*, again

Read 2026-12-27 against `src/crosslink/produce.py` at `8c5fab1`, in the change
that has the producer log a redirect as its own answer, and an answer it
cannot read whole as `unreachable` (part of #94). The producer followed a
redirect and logged the second page's status and answer, which the `answered`
row did not say, and an answer that ended before its `Content-Length` was
`answered`, so the `unreachable` row left it out. Both were rewritten to say
what is true after the change. They read:

> | producer | `"event": "answered"` | `produce.EVENT_ANSWERED` | the comparer answered, and the line carries its status and its answer |
> | producer | `"event": "unreachable"` | `produce.EVENT_UNREACHABLE` | nothing answered in HTTP, reading the answer failed part way, or the answer ran past the most the producer reads |

## `docs/design/write-path.md`, *The producer as a process*, the diagram's answer, a third time

Read 2026-12-27 against `src/crosslink/produce.py` at `8c5fab1`, in the same
change (part of #94), and for the same reason. The diagram's last message was
rewritten, and a sentence under the diagram now says that a redirect is not
followed. The message read:

> C-->>P: status + answer - line `answered` (or `unreachable` if nothing answered in HTTP, reading the answer failed part way, or the answer ran past MAX_ANSWER_BYTES)

## `SECURITY.md`, *The surface, stated honestly*, the producer's request

Read 2026-12-27 against `src/crosslink/produce.py` at `8c5fab1`, in the same
change (part of #94). A 301, a 302 or a 303 had the producer send a `GET` to
the address it named, after reading the redirect's whole body with no maximum,
so neither sentence held for one. They were rewritten to say that no redirect
is followed and that its body is read as a refusal's is. They read:

> Unless it is run with `--dry-run`, each run connects to that store, publishes one pointer to it as the writer `--publisher` names, and, unless that publication is superseded, sends one `POST` to the address given as `--post`, which must be an http(s) URL. It reads the answer up to `MAX_ANSWER_BYTES`, in `src/crosslink/produce.py`, on a success and on a refusal alike, and refuses a longer one with the rest left unread.

## `README.md`, *What the comparer and the producer write*

Read 2026-12-23 against `src/crosslink/produce.py` at `67834b9`, in the change
that has the producer log a refusal whose body it fails to read (part of #91).
The producer's `unreachable` row left out an answer whose reading fails part
way, which a success already ended on and a refusal now does. The row was
rewritten to name it. It read:

> | producer | `"event": "unreachable"` | `produce.EVENT_UNREACHABLE` | nothing answered in HTTP, or the answer ran past the most the producer reads |

## `docs/design/write-path.md`, *The producer as a process*, the diagram's answer, again

Read 2026-12-23 against `src/crosslink/produce.py` at `67834b9`, in the same
change (part of #91), and for the same reason. The diagram's last message was
rewritten to name an answer whose reading fails part way. It read:

> C-->>P: status + answer - line `answered` (or `unreachable` if nothing answered in HTTP, or the answer ran past MAX_ANSWER_BYTES)

## `AGENTS.md`, *Repo conventions*, the coding standard bullet, again

Read 2026-12-22 against `main` at `e678206`, in the change that has the
comparer drain a refused request's unread body before it closes (part of #70).
The drain is one more read of what another process sends, so *two* was false,
and its violator does not refuse too late, so *each* was. The sentences were
rewritten to name the three reads and what each violator does. They read:

> Rule 3 lists `src`'s two reads of what another process sends: the comparer's receive, bounded at a whole frame at `ration`'s maximum and read by `tests/test_serve.py::TestTheReceiveIsBounded`, and the producer's read of the comparer's answer, bounded at `MAX_ANSWER_BYTES` and read by `tests/test_produce.py::TestTheAnswerIsBounded`. Each names a violator that refuses too late.

## `docs/design/write-path.md`, *The comparer as a process*, again

Read 2026-12-22 against `src/crosslink/serve.py` at `e678206`, in the same
change (part of #70). A path that is one segment and names no configured sender
is refused by `Comparer.receive`, which is handed the body already read. The
refusal that comes before the body is the one for a path that is not one
segment, so the sentence named the wrong condition. It was rewritten to tell
the two apart, and a sentence after it says what the process does with the body
it left unread. It read:

> Three refusals come before a body is read and are the process's own: `unknown-sender`, for a path that names no sender it was started with, `length-required` and `body-too-large`.

## `AGENTS.md`, *Merging, the cold review and the record*, its lead

Read 2026-12-15 against `main` at `5b42365`, in the change that carries the
owner's ruling of 2026-12-15 on what a session cleans up after its work. The
subsection now holds that rule, which the lead's first sentence left out and
its second called practice, so both were rewritten to name it. They read:

> Rules for a session's own pull requests. The owner ruled the stop, who runs the merge and its method, the commit trailer, the default against closing, the cold review, when a pull request leaves draft, the issue-correction rule and a value's one home; the rest is practice sessions learned, mostly from corrected posts.

## `AGENTS.md`, *Registries*, its lead

Read 2026-12-11 against `main` at `b1496c0`, in the change that builds #56's
ruling 8.8 (refs #56). Each of #56's sub-issues had closed, so the clause
saying some had not landed was false. The sentence was rewritten to say that
each has landed. It read:

> The builds that bring the tree to these rules are #56's sub-issues, and some have not landed: a rule whose build has not landed says what the tree is brought to, and is not a reading of it.

## `AGENTS.md`, *Registries*, *How a registry reaches its readers*

Read 2026-12-11 against `main` at `3d42f5a`, in the change that tables in
`README.md` the values the comparer and the producer write (part of #62).
That change gives the comparer's `event` values their constants and tables
them, and #56's ruling 4.7 adds its `objective` values to the table and
makes the list of constants left untabled a registry whose home is the test.
The section's list of rulings and the bullet describing the table were
rewritten to state that. They read:

> Ruled by [rulings 4.1 to 4.4](https://github.com/catincloud-labs/crosslink/issues/56#issuecomment-7601708310) and [ruling 4.5](https://github.com/catincloud-labs/crosslink/issues/56#issuecomment-7603041063).

and

> - The deployer's vocabulary is stated in a table in `README.md`, by *Running the comparer* and *Running the producer*, held equal to the constants in `src/` by a test: the wire's controls, the comparer's layers and its own refusals, the verdicts and `identity-mismatch`, and the producer's events. The finding kinds are left out, their first reader being the library user, whom `help()` reaches with the constants themselves (4.2). The comparer's `event` values `refused`, `verdict` and `listening` join the table once each has a constant (4.2, 7.3).

## `SECURITY.md`, *The surface, stated honestly*, the `crosslink.serve` bullet, again

Read 2026-12-10 against `src/crosslink/serve.py` at `b4954dd`, and again
2026-12-11 at `3d42f5a`, in the change that tables in `README.md` the values
the comparer and the producer write (part of #62). The module docstring
gives the order of the layers, and names neither `length-required` nor
`body-too-large`, so *every refusal* was false. The sentence was rewritten to
claim the order alone, and a sentence after it points at the table, as #56's
ruling 8.2 rules. It read:

> A request is judged in a stated order, frame before envelope before comparison, and its module docstring gives that order and every refusal.

## `docs/design/reduction-side.md`, its line citations, re-read at one commit

Read 2026-12-11 against `main` at `a2bf5e8`, in the change that adds
`tests/test_documents.py` (part of #63). #56's ruling 8.5 has every line
range on the page checked at the commit its `Reviewed` names. A range held
when it is exactly where the thing it cites is: a definition from its
decorator or `def` line to the last line of its body, a passage by the lines
that carry it. Those that did not hold were rewritten, sixteen passages in
the sections *The neutral model, and its four departures*, *The asset-graph
format*, *The dbt format*, *The parsers*, *The construction question*, *The
seam, and the contract that checks it* and *The proposer adapter*. They
read:

> | a key is a tuple of columns, always | `DeclaredKey.columns` (l.248-258); `is_composite` is `len > 1` | a single-column grain as a different kind of thing |

and

> | a required field refuses invention | `ExternalSource.system` required, `__post_init__` raises (l.145-155) | a fabricated source system indistinguishable from a declared one |

and

> **Construction is duck-typed.** `from_asset_graph` (l.199-270) reads three attributes named structurally in two unexported protocols, `_AssetKey` (l.43-48, one attribute: `path`) and `_AssetDefinition` (l.51-68: the attributes `keys`, `metadata_by_key` and `asset_deps`).

and

> It takes `{relative path: text}` (l.117-123, backslashes normalised to forward slashes so a tree built on Windows reads identically); `from_directory` (l.233-283) is the only thing that touches a disk; a file it cannot read, and one that a link resolves to outside the root, each become a walk note surfaced by `declarations()` rather than a raise or a read (l.252-264).

and

> It also stops at tier 2, with no `propose_edits` (l.105-113).

and

> An entry's tests are read under `tests:` and `data_tests:` both (`_entry_tests`, l.180-198), a test named by `test_name:` is read (`_test_names`, l.131-162), and a test's inputs are read beside its name or under `arguments:` (`_test_arguments`, l.165-177).

and

> `ProjectContext` (`context.py` l.32-61) holds it: two fields, `repo_root` (`None` with no repository) and `options`, the format's own coordinates, handed on untouched.

and

> The tier-1 contract is behavioural: `declarations()` **must not raise** (l.56-66), which no shape check can see.

and

> | `test_an_empty_project_never_raises`, `test_malformed_input_never_raises`, `test_malformed_input_is_explained_rather_than_silent` | raising on absent or malformed input, or degrading with no note (l.29-34) |

and

> | `test_a_composite_key_keeps_every_column_and_their_order` | a truncated key; the fixture has four columns, so a format that special-cases pairs fails it (l.101-105) |

and

> | `test_a_key_listed_under_data_tests_is_read`, `test_a_composite_key_listed_under_data_tests_is_read` | a key listed under `data_tests:`, dbt's current key, on a column or on a model, read as no key (l.348-380) |

and

> Where it sits in the reduction's terms: a `ProposalRequest` (l.203-215) carries the `ProjectTree` - the plain-data inputs `DagsterProject` is constructed from (`verify.py` l.62-82), so the proposer edits **the inputs to the reduction, never the reduction** (ADR-0002) - the stated `Delta`, and the refused `Attempt`s so far.

and

> A `TreeEdit` (l.84-175) sets or removes entries in the tree's models and in its three text mappings, and `apply` compiles it to a `Patch`, the same type a hand-written proposal is.

and

> Every model value is built by `ProjectModel`'s own constructor (l.400-403).

and

> **`claude_proposer`** (l.482-525) takes an injectable client shaped like the SDK's; when omitted, `anthropic` is imported in this function alone (l.505-508) - the `generate` optional extra, the `generate` entry under `pyproject.toml`'s `[project.optional-dependencies]`, which says the coupling a package declares should be exactly the coupling its code has - and the client finds its credentials in the operator's environment on each call, so the adapter keeps none (l.493-497).

and

> The suite exercises it with a duck-typed stand-in (l.301-307); the roadmap's step 5 says "if the model disappoints, the system still accepts human patches and proves they did what was intended".

## `docs/design/reduction-side.md`, *The neutral model, and its four departures* and *The dbt format*

Read 2026-12-11 against `src/crosslink/model.py`, `findings.py`,
`project.py` and `dbt.py` at `a2bf5e8`, in the same re-read. `findings`
calls only `absent_join_sides` of the three predicates, and the dbt
reduction does not call `unknown_reader_names`. `_project_header` falls
back to the default model paths only where the file is missing, unreadable
or not a mapping; with no name, it still reads them. The sentence and the
clause were rewritten to what the code does. They read:

> Three predicates are called both by the reductions, for their notes, and by `findings`: `absent_join_sides` (l.193-205), `dangling_declaration_names` (l.208-223), `unknown_reader_names` (l.226-236).

and

> `_project_header` (l.287-320) reads `dbt_project.yml` and falls back to the name `"unnamed"` and `("models",)` with a note on every failure shape (missing, unreadable, not a mapping, no name);

## `docs/design/README.md`, its lead and *The header*

Read 2026-12-11 against `main` at `a2bf5e8`, in the change that adds
`tests/test_documents.py` (part of #63). That test reads each design
document's header, so the lead's first sentence went false with it, and was
rewritten to name the test. #56's ruling 8.3 makes a commit in `Reviewed`
required of a page that cites code by line, so the sentence making it
optional was rewritten to say so. They read:

> No check reads the header below.

and

> It may also name the commit of this repository the page was judged at, in backticks.

## `AGENTS.md`, its opening paragraph, again

Read 2026-12-10 against `main` at `d3dd16c`, in the change that adds the
section `## Registries` to `AGENTS.md` (part of #61). The sentence listing
what the file covers was rewritten to name that section. It read:

> It covers the verification method, the change workflow, the repo conventions, the ASCII rule, living documents and records, the owner's workstation, the tests merged to main and the state of the tree.

## `AGENTS.md`, *Repo conventions*, the workflows' count

Read 2026-12-10 against `.github/workflows/` at the change that adds the
daily run against dbt's newest files (part of #54), from `main` at
`d3dd16c`. The directory held four files at `main` and holds five with that
change, so the count was false. The sentence was rewritten without a count,
pointing to a listing of the directory, as #56's ruling 8.1 rules for a
count written as a word. It read:

> The release path is two more workflows, in the release bullet below, so `.github/workflows/` holds four files. None of the four calls an action from another repository of this organisation, and none reads a secret but the run's own token.

## `README.md`, *What it offers, and what it does not*

Read 2026-12-10 against `src/crosslink/conformance_calibration.py` at the
change that gives the contract cases for dbt's current test spelling and
adds a calibration format for each defect they refuse (part of #51), from
`main` at `98d1da9`. The module shipped three formats there, and ships five
with that change. The sentence was rewritten without a count. It read:

> The calibration is evidence about the contract, not about your format: it shows the contract refusing three formats that are wrong on purpose.

## `docs/design/reduction-side.md`, *The seam, and the contract that checks it*, its line citations and the stand-in formats

Read 2026-12-10 against `src/crosslink/conformance.py` and
`src/crosslink/conformance_calibration.py` at the same change. It gives the
three key and join builders keyword-only arguments, adds two helpers below
them and four arms to the tier-1 contract, and adds two stand-in formats.
Every line citation into `conformance.py` below its docstring moved, the arm
table gained a row for each pair of new arms, and the sentence naming the
stand-in formats named three and was rewritten to name five. The passages
read:

> Subclass `FingerprintedProjectContract` and implement `make_project(declarations, semantics, sources)` (l.198-209); every arm runs.

and

> | arm (tier 1, `ProjectSourceContract`, l.189-393) | the failure it exists for |

and

> | `test_a_malformed_source_declaration_never_raises_and_is_explained` | the same on the *other* parser, tested on its own (l.247-249) |

and

> | `test_a_single_column_key_is_read` | a one-column key not read, or read as anything but its one column (l.259-264) |

and

> | `test_a_composite_key_keeps_every_column_and_their_order` | a truncated key; the fixture has four columns, so a format that special-cases pairs fails it (l.90-95) |

and

> | `test_a_declared_join_carries_both_sides` | a declared join read with a side or its columns missing (l.279-286) |

and

> | `test_a_dangling_join_side_is_agreed_by_notes_and_findings` | the notes and `findings` disagreeing about one snapshot - the tripwire for `absent_join_sides` (l.288-300) |

and

> | `test_semantic_models_and_metrics_are_read` | semantic models and metrics declared and not read (l.302-307) |

and

> | `test_an_external_source_is_read_and_attributed_to_its_reader` | a source read without its system, schema, table, columns or the model that reads it (l.311-321) |

and

> | `test_the_declared_channel_is_not_vacuous` | the builders producing nothing while every arm above still passes (l.375-387) |

and

> | arm (tier 2, `FingerprintedProjectContract`, l.396-452) | the failure it exists for |

and

> | `test_repointing_a_source_to_another_schema_is_drift` | a hash over only the table's name, which misses a dataset swap (l.442-444) |

and

> The negative arm ships beside the contract: `conformance_calibration.py` holds stand-in formats that refuse malformed input, swallow it silently, or fingerprint unstably, each wrapping a real `DagsterProject`, and `tests/test_conformance_calibration.py` asserts that each fails the *named* arms and no others, as `write-path.md` describes ("The seam the path hangs off").

## `docs/design/write-path.md`, *The seam the path hangs off*, the stand-in formats

Read 2026-12-10 against `src/crosslink/conformance_calibration.py` at the
same change, which adds two stand-in formats. The sentence named three and
was rewritten to name five. It read:

> Its stand-in formats, which refuse malformed input, swallow it silently, or fingerprint unstably, ship beside the contract in `conformance_calibration.py`, and `tests/test_conformance_calibration.py` asserts that each fails the *named* arms and no others.

## `docs/design/reduction-side.md`, *The parsers (`declarations.py`)*, the `not_null` clause

Read 2026-12-10 against `src/crosslink/declarations.py` at `main`,
`98d1da9`, in the change that writes the README's *Which of dbt's spellings
it reads* (part of #50). `_single_column_keys` (l.328-354) reads a column's
`unique` and `relationships` and nothing else, so `not_null` reaches no key
and no join; the same document's *What the fingerprint sees, and what it
cannot* and ADR-0003 already said the parsers ignore it. The citation
`l.5-10` was to the module docstring, which names the vocabulary the files
are written in, not what is read. The clause was rewritten to say that
`not_null` is accepted and reaches nothing, and to cite
`_single_column_keys`. The passage read:

> They read dbt's schema-test names, `unique`, `not_null` and `relationships` (l.5-10), and

## `docs/design/reduction-side.md`, *The parsers (`declarations.py`)*

Read 2026-12-10 against `src/crosslink/declarations.py` at the change that
reads the forms of dbt's spelling as #48's decision 3 rules (part of #49),
from `main` at `9fce3bc`. With that change a composite and a column's
`unique` on one model are both read, with no note, a relationship's bare
`to:` is no join, and `_composite_key` became `_composite_keys`. The
composite sentence was rewritten to say so, and every line citation into the
module, which the change moves, was rewritten to the line it names. Two
citations were already off by one at `9fce3bc`: `_composite_key` was defined
at l.136, and the paragraph on two models declaring one table ran
l.206-210. The passages read:

> and `unique_combination_of_columns` for a composite key (`_composite_key`, l.137 and l.140).

and

> - `parse_declarations` (l.84-133): keys and joins. A `unique_combination_of_columns` test on a model and a column's `unique` are two statements of the same grain; when both appear **the composite wins, with a note for the one dropped** (l.117-131). `relationships` becomes a `DeclaredJoin` whose target is resolved by `_referenced_model` (l.47-62): `ref('x')`, the two-argument form (model second, the same reading `dbt.py`'s regex applies), or a bare alphanumeric name; anything with punctuation is refused with a note rather than half-parsed.

and

> - `parse_source_declarations` (l.195-261): keyed by the reading model. Two models declaring one table yield **a single source that both read** (l.207-211, and `_declare_tables` l.297-308);

and

> A file that parsed but declared no table is the failure worth naming (l.248-255):

and

> because the triple holds `str | None` and sorting it is a `TypeError` on valid input (l.257-261).

and

> - `parse_semantics` (l.312-342): semantic models and metrics, each carrying a `definition_sha` over a sorted re-dump of its entry (l.383, l.398). The duplicate rule is stated here (l.317-322) and carried by `_converge` (l.355-369):

## `docs/design/reduction-side.md`, *The dbt format (`dbt.py`)*, the SQL bullet, the walk paragraph and the line citations

Read 2026-12-10 against `src/crosslink/dbt.py` at the same change, which
reads a `ref()` with `v=` or `version=` in SQL as no dependency, with a note
(#48, ruling 3.1). It adds a line to the comment above `_REF_CALL`, and a
helper, `_sql_refs`, above `_layer_of`, so every line below the comment
moved. The SQL bullet and the walk paragraph were rewritten to say that a
model version adds no dependency, and every line citation into the module
was rewritten to the line it names. The citation of `_REF_CALL` and
`_SOURCE_CALL` was already off by one at `9fce3bc`, where they ran l.89-94
and l.95-98. The passages read:

> `DbtProject` (l.104) is the second format. It takes `{relative path: text}` (l.116-122, backslashes normalised to forward slashes so a tree built on Windows reads identically); `from_directory` (l.232-282) is the only thing that touches a disk;

and

> become a walk note surfaced by `declarations()` rather than a raise or a read (l.251-263). It also stops at tier 2, with no `propose_edits` (l.104-112).

and

> - `ref()` and `source()` calls are matched by a regex over the SQL text (`_REF_CALL` l.89-95, `_SOURCE_CALL` l.96-98); nothing renders Jinja, and nothing imports dbt. A call inside a SQL comment matches; a Jinja comment `{# ... #}` is stripped first (`_JINJA_COMMENT`, l.88, applied at l.401 and l.418). An expression the regex does not match adds no edge.
> - `freshness` is `NOT_APPLICABLE` (l.28-34, l.215).
> - `read_by` is built from the `source()` calls found in the *kept* models' files only (l.145-159, `_readers_by_table` l.413-421),

and

> The walk in pieces: `_project_header` (l.286-319) reads `dbt_project.yml`

and

> `_normalized_model_paths` (l.435-508) reads `model-paths` for the router

and

> `_route` (l.321-366) sorts files under the model paths into the parsers' channels

and

> `_models_from_sql` (l.368-411) turns each SQL file into a model, named by its stem, depending on its `ref()` targets, and layered by its first directory below the model path (`_layer_of`, l.424-432); on a **duplicate stem it keeps the first in path order with a note** (l.395-400).

and

> One shape is surfaced twice, deliberately (l.161-194):

## `AGENTS.md`, *Merging, the cold review and the record*, two sentences

Read 2026-12-02 against `main` at `64d9732` and the owner's ruling that a
merge is never a session's act: every session now acts as the
organisation's own GitHub App, whose merge GitHub refuses, and the owner
runs the merge from a login no session holds. The subsection is kept
byte-identical across the organisation's repositories, and both sentences
were rewritten there to say so. The bullet *A session opens the pull request
and stops* read:

> It does not merge, deploy or widen a token's reach without the owner's word in that session.

The bullet *A pull request leaves draft when its code is ready* ended:

> Leaving draft removes the last lock GitHub enforces against an `--admin` merge of a green pull request, so after it the guard is the owner's word to merge and the permission layer.

## `CLAUDE.md`, its opening paragraph

Read 2026-12-02 against Claude Code's memory documentation,
<https://code.claude.com/docs/en/memory>, in the change that rewrites the
paragraph (#45). Claude Code reads `AGENTS.md` by itself, by default only
while no `CLAUDE.md`, `.claude/CLAUDE.md` or `CLAUDE.local.md` other than the
user's own `~/.claude/CLAUDE.md` sits in the working directory or above it.
The sentence was rewritten to say so, and that the import stays because one
such file anywhere on a session's path would otherwise turn the rules off. It
read:

> This file exists because Claude Code loads `CLAUDE.md` automatically and does not load `AGENTS.md` - so without it, the rules that govern this repo would sit in a file nothing reads.

## `AGENTS.md`, its opening paragraph

Read 2026-11-25 against `main` at `99e0fda`, in the change that adds the
shared section `## Tests merged to main` to `AGENTS.md` (#35). The sentence
listing what the file covers was rewritten to name that section. It read:

> It covers the verification method, the change workflow, the repo conventions, the ASCII rule, living documents and records, the owner's workstation and the state of the tree.

## `AGENTS.md`, *Change workflow*, the title bullet and the closing-verb bullet

Read 2026-11-24 against `main` at `5425a3d` and this repository's merge
settings, read with `gh api repos/catincloud-labs/crosslink`:
`allow_merge_commit` is false, `squash_merge_commit_title` is `PR_TITLE` and
`squash_merge_commit_message` is `PR_BODY`. Every pull request merges as a
squash, whose subject is the title with `(#N)` appended and whose message
continues with the pull request body, so no merge commit carries a title.
Each sentence was rewritten to say the title becomes the squash commit's
subject; that the title holds no trailer, and that a close you mean goes in
the body, stands. They read:

> A PR title becomes the merge commit history cites as `#N`; the full sentence belongs in the body.

and

> The `closing keywords` job also reads the pull request title, and refuses a closing verb before a number there even when the close is meant: the title becomes the merge commit's message and holds no trailer, so a close you mean goes in the body, with its `Autoclose:` trailer.

## `CONTRIBUTING.md`, *Workflow*, *The auto-close trap*

Read 2026-11-24 against the same commit and settings, for the same reason.
The sentence was rewritten to say the title becomes the squash commit's
subject. It read:

> The title becomes the merge commit's message and holds no trailer, so a close you mean goes in the PR body, with its `Autoclose:` trailer.

## `AGENTS.md`, *Repo conventions*, the hook-enable bullet

Read 2026-11-22 against `main` at `40567cf`. The bullet told every clone to
run the command, and on a clone that already sets `core.hooksPath` the
command replaces that hooks directory with no warning, so the sentence was
rewritten to keep an existing hooks path, after
`catincloud-labs/dagster-dex#172`. It read:

> Enable the hook per clone - it does not install itself: `git config core.hooksPath .githooks`.

## `docs/design/reduction-side.md`, *The dbt format (`dbt.py`)*, its line citations

Read 2026-11-21 against `src/crosslink/dbt.py` at the change that holds
`src` to class A. That change moves `_route`'s read of a schema file into a
helper at the end of the module, so every line below `_route` moved up ten.
Six passages moved, and in each only a line citation changed. They read:

> so it is stripped first (`_JINJA_COMMENT`, l.88, applied at l.411 and l.428).

and

> over the *kept* models' files only (l.145-159, `_readers_by_table` l.423-431),

and

> `_normalized_model_paths` (l.445-518) is the one reading of `model-paths`,

and

> `_route` (l.321-376) sorts files under the model paths into the parsers' channels

and

> `_models_from_sql` (l.378-421) makes one model per SQL file

and

> under the model path (`_layer_of`, l.434-442) - and on a **duplicate stem keeps the first in path order with a note** (l.405-410),

## `docs/design/reduction-side.md`, *The parsers (`declarations.py`)*, its line citations

Read 2026-11-21 against `src/crosslink/declarations.py` at the same change.
It moves the table walk of `parse_source_declarations` into
`_declare_tables`, and the two walks of `parse_semantics` into
`_read_semantic_models` and `_read_metrics`, which share `_converge`. Four
passages moved. In the first three only a line citation changed; the
fourth also said the duplicate rule is carried in `parse_semantics`, which
now states it and leaves carrying it to `_converge`. They read:

> - `parse_source_declarations` (l.195-291): keyed by the reading model. Two models declaring the same table **converge on one source with two readers** (l.207-211, l.263-276) -

and

> A file that parsed but declared no table is the failure worth naming (l.278-285):

and

> because the triple holds `str | None` and sorting it is a `TypeError` on valid input (l.287-291).

and

> - `parse_semantics` (l.294-367): semantic models and metrics, each carrying a `definition_sha` over a sorted re-dump of its entry (l.333, l.356). The duplicate rule is carried here (l.299-304):

## `docs/design/reduction-side.md`, *The seam, and the contract that checks it*, its line citations

Read 2026-11-21 against `src/crosslink/conformance.py` at the same change.
It gives the tier-2 contract its own `make_project`, narrowed to a tier-2
project, and a comment on its `changed_layers` call. Two passages moved,
and in each only a line citation changed. They read:

> | arm (tier 2, `FingerprintedProjectContract`, l.395-437) |

and

> (l.427-429: "the change most likely to be made by accident")

## `docs/design/reduction-side.md`, *What the fingerprint sees, and what it cannot*, its line citations

Read 2026-11-21 against `src/crosslink/wire.py` at the same change, which
adds an import above the function. One passage moved, and only its line
citation changed. It read:

> `snapshot_digest` (`wire.py` l.144-167)

## `AGENTS.md`, *Repo conventions*, the coding standard bullet

Read 2026-11-21 against `.github/workflows/checks.yml` at the same change,
whose `power of ten` job reads `src` at class A and the vendored copies at
class B. One sentence moved. The bullet opened:

> - **`src` is held to a coding standard, read by `scripts/check_power_of_ten.py`** in the `power of ten` job: cyclomatic ceiling 15, the type checker's default, no recursion, no `while True`, no `global`, no blind `except`.

## `docs/design/write-path.md`, *The producer as a process*, the diagram's answer

Read 2026-11-21 against `post` in `src/crosslink/produce.py` at the same
change, which refuses an answer longer than `MAX_ANSWER_BYTES` and ends the
run `unreachable`. One message moved. The diagram's last message read:

> C-->>P: status + answer - line `answered` (or `unreachable` if nothing answered in HTTP)

## `SECURITY.md`, *The surface, stated honestly*, the `crosslink.serve` bullet

Read 2026-11-20 against `src/crosslink/serve.py` at the change that keeps
the comparer's sequence ledgers in a file beside the baseline, so that a
restart no longer forgets them. Two sentences moved. The bullet's last two
sentences read:

> A restart forgets the sequence ledgers, so a replay against a restarted comparer is not caught; the docstring states that cost. The one file it keeps is the baseline, at the path it is given, written through a temporary file beside it.

## `docs/design/write-path.md`, *The comparer as a process*

Read 2026-11-20 against `src/crosslink/serve.py` at the same change. The
section's last paragraph ended:

> The ledgers are memory only - a restart forgets them, the cost `ration.frame`'s docstring states and `serve.py`'s own docstring prices - and that forgetting is also the by-hand clear for the epoch hazard: a store that loses its data restarts the producer's epoch below what the ledger accepted. One refusal moves state and is stated as such: a frame of a registered kind the comparer does not serve has passed every frame check, so its sequence is consumed.

The last sentence was already false at `main` before that change: a frame
that passes the frame checks consumes its sequence whatever the envelope and
the comparer then decide, so an envelope refusal and an `identity-mismatch`
moved the ledger too.

Read the same day against `Comparer.receive` in `src/crosslink/serve.py` at
the same change. The section's second paragraph read, in its second
sentence:

> Every request leaves exactly one JSON line on stdout, and the line carries `layer` as a field of its own beside `control` - so a `crc-mismatch` and a `digest-mismatch` differ in two fields and cannot land as one signal in the log, and `unknown-payload-kind`, the one control name all three layers use, is told apart by `layer` alone.

It was already false at `main` before that change: a baseline write that
failed raised out of the request before its line was written. That change
adds a ledger write that can fail the same way.

## `docs/design/write-path.md`, *The producer as a process*

Read 2026-11-20 against `src/crosslink/serve.py` at the same change. The
paragraph on the epoch read, in its third sentence:

> That holds while the store keeps its data: a store that loses it is the epoch hazard named above, and its clear is the comparer's restart.

## `docs/design/reduction-side.md`, *The dbt format (`dbt.py`)*, the walk paragraph's line range

Read 2026-11-15 against `src/crosslink/dbt.py` at the change that made
`_normalized_model_paths` say, in its note for an entry that collapses to
nothing, that dbt reads the entry as the project root and that this reader
does not route it. That change lengthened the note and the docstring, so
the function's line range moved from l.445-512 to l.445-518. One clause
moved. The walk paragraph's second clause read:

> `_normalized_model_paths` (l.445-512) is the one reading of `model-paths`, shared with the disk walk so the two cannot decide differently, dropping every `.` segment and every empty segment but a leading one (which makes the entry absolute) so `./models`, `models/` and `models/./staging` route as `models` and `models/staging` do, and dropping, each with a note, an absolute entry, one with a `..` segment, whether or not it would leave the root, and one that collapses to nothing;

## `docs/design/reduction-side.md`, *The dbt format (`dbt.py`)*, the walk paragraph

Read 2026-11-14 against `src/crosslink/dbt.py` at the change that made
`_normalized_model_paths` drop every `.` segment and empty segment of a
`model-paths` entry, where it had stripped only a leading `./` and trailing
slashes. That change lengthened the function, so its line range moved, and
the normalisation the walk paragraph named was no longer all of it. One
sentence moved. The walk paragraph's second clause read:

> `_normalized_model_paths` (l.445-506) is the one reading of `model-paths`, shared with the disk walk so the two cannot decide differently, normalising `./models` and `models/` and dropping, each with a note, an absolute entry and one with a `..` segment, whether or not it would leave the root;

An entry such as `models/./staging`, `models//staging` or
`models/staging/.` had been accepted, its files read from disk, and every
one of them dropped at routing with no note.

## `docs/design/reduction-side.md`, *The dbt format (`dbt.py`)*

Read 2026-11-14 against `src/crosslink/dbt.py` at the change that made
`_normalized_model_paths` drop a `model-paths` entry with a `..` segment
and made `from_directory` skip a file that resolves outside the project
root. That change added lines from `from_directory` on, so every line
range after l.245 moved; it also added the link containment the first
sentence did not state, and the `..` drop the walk sentence did not. Four
sentences moved. The section's first paragraph ended:

> It takes `{relative path: text}` (l.116-122, backslashes normalised to forward slashes so a tree built on Windows reads identically); `from_directory` (l.232-271) is the only thing that touches a disk, and an unreadable file becomes a walk note surfaced by `declarations()` rather than a raise (l.245-252).

The *References are extracted* bullet ended:

> A call inside a SQL comment still renders and *is* a dependency, so it matches; a Jinja comment `{# ... #}` never renders, so it is stripped first (`_JINJA_COMMENT`, l.88, applied at l.400 and l.417).

The *`read_by`* bullet read:

> **`read_by` is derived, never declared** - a model that reads a source says so in its own SQL, so attribution comes from `source()` extraction over the *kept* models' files only (l.145-159, `_readers_by_table` l.412-420), and the "read by models that do not exist" note the Dagster format needs has no dbt equivalent (l.36-42).

The walk paragraph read:

> The walk in pieces: `_project_header` (l.275-308) reads `dbt_project.yml` and falls back to the name `"unnamed"` and `("models",)` with a note on every failure shape (missing, unreadable, not a mapping, no name); `_normalized_model_paths` (l.434-486) is the one reading of `model-paths`, shared with the disk walk so the two cannot decide differently, normalising `./models` and `models/` and dropping absolute entries with a note; `_route` (l.310-365) sorts files under the model paths into the parsers' channels **by top-level key**, so one schema file carrying `models:` beside `sources:` feeds two parsers, and a file declaring none of the four vocabularies is noted; `_models_from_sql` (l.367-410) makes one model per SQL file - name from the stem, dependencies from `ref()`, layer from the first directory under the model path (`_layer_of`, l.423-431) - and on a **duplicate stem keeps the first in path order with a note** (l.394-399), the converge-and- note posture rather than the Dagster format's refusal, because dbt itself refuses duplicates at compile time and a read path cannot.

An entry such as `../outside`, or a link in the tree pointing outside
it, had made the disk walk read the files of a directory outside the
project root.

## `docs/design/write-path.md`, *What the oracle can say*

Read 2026-11-11 against `generate()` in `src/crosslink/generate.py` at
`e3255f0`. The last cell of the table's *wrong subject* row, the one under
*What `generate` does with it*, read:

> records the attempt with the error text; the search continues

`generate()` compares the stated delta's `(format, name)` with the tree's
before its loop starts and raises `ValueError` to its caller, so no proposal
is requested and no attempt is recorded. The page's own sequence diagram and
its *`Delta` is bound to a project* bullet already said so.

Read the same day against `TreeEdit.apply` in the same file at `e3255f0`.
The last cell of the *renamed subject* row, directly below, read:

> the same: the error text on the attempt; the search continues

*The same* pointed at the cell quoted above. `generate()` does record a
`ValueError` from `verify()` that way, but `TreeEdit.apply` builds its
result with the tree's own name, so no edit `generate()` judges renames the
project: the outcome is reached by a patch handed to `verify()` directly.

## `docs/design/write-path.md`, *The seam the path hangs off*

Read 2026-11-11 against the table directly above the sentence, in the same
file at `e3255f0`, whose last row reads `no` in both format columns:

> Both cells in the last row are empty **by design** (ADR-0001's consequences):

## `AGENTS.md`, *Repo conventions*

Read 2026-11-11 against `.github/workflows/` at `e3255f0`. The bullet on the
checks opened:

> - **The checks are two workflows, and each guard they run is a script in this tree.** The release path is two more, in the next bullet, so `.github/workflows/` holds four files. The suite and the Markdown lint are the two that are not: `pytest` and `markdownlint-cli2`, each named in the job that runs it. `.github/workflows/checks.yml` (count its jobs with

and closed:

> change nor a `name:` be added - the file says why). None of the four workflows calls an action from another repository of this organisation, and none reads a secret but the run's own token.

No claim in it was false of the tree. A sentence about the release path
stood between the lead and *the two that are not*, which left that phrase
pointing at the release workflows, and the sentence naming the two workflow
files had no verb.

## `README.md`, *Installing*

Read 2026-11-11 against <https://pypi.org/pypi/catincloud-crosslink/json>,
which answered 200 and listed one release, `0.1.0`, with a wheel and an
sdist. The sentence between the warning against the bare name and the
clone commands read:

> No release has been uploaded yet. Until one is, install from a clone:

## `README.md`, *Releases*

Read 2026-11-11 against three things. `git ls-remote --tags` on this
repository listed `refs/tags/v0.1.0`, peeling to `b9b7856`. The PyPI
answer is the one quoted in the entry above. `gh release view v0.1.0`
printed a release published that day. The section opened:

> No release has been cut: no `v*` tag exists, and nothing is on PyPI under this project's name. *Installing*, above, says what to do until one is.

## `CONTRIBUTING.md`, *What is deliberately not here yet*

Read 2026-11-11 against `git tag -l 'v*'` in a clone fetched that day,
which printed `v0.1.0`. The section, the file's last, read whole:

> A release. None has been cut: `git tag` prints nothing, and `README.md`, *Installing*, says what to do until one exists.

Its heading went with it: the section is now *Releases*.

## `CHANGELOG.md`, the lead

Read 2026-11-11 against the same tag and the same GitHub release. The lead
opened with the line below, quoted as far as the text that was replaced; the
sentence it breaks off in ran on unchanged:

> **No release has been cut, so this is not yet a release log.** It is the

The lead said the file was not yet a release log, and it is still not one:
no entry here describes a release.
