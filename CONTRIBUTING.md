# Contributing

This document is short by design - it describes how work is done here, and
stops where the tooling stops.

## Getting set up

```bash
git clone https://github.com/catincloud-labs/crosslink.git
cd crosslink
```

Commits from this repository should author as **you**. If the global git
identity on this machine is not the one you want on this work, set it
per-clone rather than changing your global config, which other repositories
depend on:

```bash
git config --local user.name  "Your Name"
git config --local user.email "you@example.com"
```

## Running the tests

```bash
uv run --frozen --python 3.12 --extra test --extra service pytest -q
```

`--extra test` uses the `test` extra declared in `pyproject.toml` rather than
injecting pytest ad hoc, `--frozen` runs against the committed `uv.lock`
without re-resolving, and `--python 3.12` is the floor `pyproject.toml`
declares. CI (`.github/workflows/checks.yml`) runs this same command in its
`tests` job, so the local run is the same run - an unpinned environment
would make the two quietly diverge, which is why `--frozen` is not optional
here. A second job, `tests (3.13)`, runs it with `--python 3.13`.

`--extra service` pins `catincloud-ration`, the distribution the public
`catincloud-labs/ration` uploads to PyPI, to one exact version
(`pyproject.toml` names it, and says why). It imports as `ration`.
Resolving it needs no credential.
Without the extra, `tests/test_serve.py` and `tests/test_produce.py` fail
to collect. That is a red and
not a skip, on purpose: a suite that cannot import the codec the comparer
runs has not exercised the comparer.

`tests/test_dbt_spelling.py` fetches dbt's published schemas and test
definitions at the revisions `registries/dbt-spelling.yml` pins, from GitHub
and PyPI with no credential, and checks each against its recorded sha256.
`tests/test_dbt_spelling_writes.py` validates what the builders of
`crosslink.conformance` write against the two pinned schemas, with
`jsonschema`, which the `test` extra carries. Without the network the cases
that read a pinned file fail, naming the fetch they could not make, and none
is skipped: a comparison that compared nothing would read green.

## Workflow

1. **Branch off `main`.** One logical change per branch, even when several
   small fixes surface in the same session. Do not stack branches without a
   real dependency between them - a stacked branch makes a red check ambiguous
   about which change caused it.
2. **Conventional commit subjects** (`feat:`, `fix:`, `docs:`, `chore:`, ...),
   with a body explaining why, not just what.
3. **Open a PR as a draft,** with `gh pr create --draft`. The template asks how
   the change was verified; answer it with the command and its output rather
   than a summary of the output.
4. Never commit directly to `main`.
5. **A change that adds, moves or copies a registry** follows `AGENTS.md`,
   *Registries*, and quotes what `python scripts/registry_census.py` prints.

### The auto-close trap

The closing-verb rule, for commit messages, PR bodies and the PR title, is in
`AGENTS.md`, *Change workflow*. GitHub's reference parser does not read the
surrounding sentence, which is why a close you mean is stated as data, in the
`Autoclose:` trailer, rather than inferred from prose.

## Filing something

Two issue templates exist:

- **Change or chore** - proposed work.
- **Defect or finding** - something is wrong, or a check does not do what it
  claims.

The second asks what would tell you if the thing silently stopped working.
That question is the point of the template; if the honest answer is
"nothing", that is the most important line in the report. The first asks the
same of a change before it is made: how we would know it worked.

A security problem is not filed as an issue: [`SECURITY.md`](SECURITY.md)
says where to report it, privately.

## Releases

A release is the owner's to cut, and no pull request cuts one. `README.md`,
*Releases*, says what a release is and how to check one, and
`git tag -l 'v*'` lists the tags that exist.
