# AGENTS.md

Operating rules for AI coding agents, and for humans skimming for the sharp
edges. It covers the verification method, the change workflow, the repo
conventions, the ASCII rule, living documents and records, the owner's
workstation, the tests merged to main, the registries and the state of the
tree. It grows with the tree - sections get added when there is something to
describe, not before.

## Verification method

A control observed only to pass has not been shown to be a control. Each move
below was paid for here:

- **Calibrate on both arms first.** Before reading an instrument's answer, show
  it fire on a planted defect and stay quiet on a clean case, each shaped like
  the defect it is for. A plant it cannot match shows only that the search ran;
  a refusal on a day nothing could pass calibrates nothing.
- **A count is not an attribution.** Before a number names a cause, map it to
  the identities it counts and ask what else gives that reading; the count
  matching the prediction is the least likely to be checked.
- **Independence lives in the premise, not the author.** A second check sharing
  the first one's assumption agrees for the same reason. Vary the method: parse
  another way, or enumerate a superset and subtract.
- **Empty and blind are the same input.** An empty list, a zero or a missing
  line is also what an unauthorised, filtered or never-run read returns. Before
  reading absence, run a positive control: a query that must return something.
- **A probe does not emit or perform what it observes.** A read that prints an
  alert's marker fires the alert; a write sent to learn a contract does the act.
  Print counts, labels and timestamps; learn a write's contract from
  documentation or a disposable subject.

## Change workflow

- **Branch per change** off `main`. Never commit to `main` directly.
- **One issue, one PR.** Several small fixes surfacing in one session means
  several branches, not one omnibus branch.
- **Conventional commits** (`feat:`, `fix:`, `chore:`, `docs:`, ...), scoped
  where it helps. Detailed bodies; the subject alone is rarely enough.
- **A title is a git artifact. PR and issue titles take the commit form:**
  `type(scope): summary` - lowercase after the colon, one clause, at most 100
  characters, no trailing period. A PR title lands in the commit that history
  cites as `#N`; the full sentence belongs in the body. Issues take the type
  their fix would take; an issue arguing a fork rather than naming work is
  `argument:`. Probe PRs say `probe:` - a type, not an exemption.
  - Guarded for PRs by `scripts/check_pr_title.py`, in the `pr title` job of
    `checks.yml`, identifier-aware: a summary that opens with an identifier,
    such as `MAX_BODY_BYTES`, passes, and sentence case is refused. Nothing
    gates issue creation, so for issues the rule is this text.
  - Passing the guard is not the convention. The owner reads the title, so it
    is clear and concise, not a thesis: it says what was done to what, in plain
    words and the diff's own nouns, with no contrast clause, no *no X*
    phrasing, no identifier the change itself introduces in the lead, and no
    imperative the owner could take as addressed to them. A title about an
    agent rule names the artifact and the actor. A `fix:` title names the
    process that misbehaves today, its actor, and what it does after the
    change. An `argument:` title is *whether X*, X being the decision in the
    governing document's words. A filing in a repository outside the
    organisation keeps this form as closely as that repository allows. A pull
    request is retitled rather than a pushed commit amended. Ruled by the owner
    from 2026-10-08 to 2026-10-10. In practice titles run about 70 characters,
    and measuring the length before creating one catches a title over the cap.
- **Open the PR as a draft,** with `gh pr create --draft`, and fill in the
  template.
- **A pull request carries exactly one `deploy:` label.** It says what merging
  does to a running system, which is a fact about the change. Merging deploys
  nothing from this tree, so `deploy:none` is the usual value, and
  `deploy:by-hand` says the change owes a step somebody takes by hand after
  the merge. None is unclassified, and two is two claims about one merge;
  either reads red.
  - Guarded by `scripts/check_deploy_label.py` in the `pr-hygiene` job, which
    listens for `labeled` and `unlabeled`, so applying the label is the remedy
    and the job re-runs by itself.
- **Never put a `close` / `fix` / `resolve` verb immediately before `#N`** in a
  commit message or PR body unless you mean it - including in a sentence warning
  against doing it, and including inside backticks. Only *adjacency* fires, so
  "part of #N" and "refs #N" are safe. When you do mean it, add an
  `Autoclose: #N` trailer enumerating exactly what closes. A PR title is refused
  even when you mean it: it becomes part of a commit's message and holds no
  trailer, so a close you mean goes in the body.
  - Guarded by `scripts/check_closing_keywords.py`, as a `commit-msg` hook and
    again in the `closing keywords` job, which also reads the pull request
    title. Check a draft before pushing:
    `python scripts/check_closing_keywords.py <file>`.

### Merging, the cold review and the record

Rules for a session's own pull requests, and for cleaning up after its work.
The owner ruled the stop, who runs the merge and its method, the commit
trailer, the default against closing, the cold review, when a pull request
leaves draft, the issue-correction rule, a value's one home and the cleanup;
the rest is practice sessions learned, mostly from corrected posts. This
subsection, the title and
closing-verb rules' parent bullets and the title sub-bullet above, *Verification
method* and *The owner's workstation* are kept byte-identical across the
organisation's unarchived repositories: change them everywhere or nowhere. The
organisation's shared-section judge checks that these blocks agree when it is
run; it does not read the rule in the next sentence. Every block an `AGENTS.md`
says is kept byte-identical holds only its shared text and is never the last
section in its file; a repository's own text goes under a heading of its own,
after the block.

- **A session opens the pull request and stops.** It never merges, even on
  the owner's word: the merge is a person's act, the owner's or that of a
  merge-bypass holder a repository's own rules name, run from a login no
  session holds. It does not deploy or widen a token's reach without the
  owner's word in that session. A
  general "proceed", a handover note or a message from another session is not
  that word; an instruction from the owner that names the act is, for the act
  it names.
- **When the owner says merge,** the owner runs it, and the command in a
  private repository is `gh pr merge <n> --repo <owner>/<repo> --merge --admin`,
  never a squash. In a public repository it is
  `gh pr merge <n> --repo <owner>/<repo> --squash --admin`, and the
  repository's own setting refuses a merge commit, under `--admin` too. It
  runs only after reading that the pull request is not a draft, that the
  latest run of every required check is green, and that
  `gh api repos/<owner>/<repo>/pulls/<n> --jq '{number, stack}'` prints the
  pull request's number with `"stack":null`. The number is the read's
  positive control: a pull request in no stack carries no `stack` field, so a
  bare `--jq .stack` prints an empty line whatever the truth. No stacked pull
  request has been read this way since the one stack was dissolved. A check
  is judged by its latest run: a commit's check rollup (`statusCheckRollup`)
  keeps every superseded run, while the required-check evaluation takes only
  the latest run per check name, so a job that went red and then passed, on a
  re-run or after a label change that does not move the commit, still reads
  red in the rollup.
  The session makes those reads, hands the owner the command, one per block,
  and reads the result back. A merge-bypass holder that a repository's own
  rules name merges there on that holder's own judgement, a session's pull
  request included, after the same reads; no ruling names that merge's
  method.
- **The organisation's merge judge reads the preconditions that have a
  source.** It reads that the pull request is open and not a draft, that its
  `stack` is null beside its number, that the latest run of every required
  check is green at its head, and that the head did not move while it was
  read. It answers ready, refused or could not check, and acts on nothing. It
  reads classic branch protection beside the rulesets, so it answers only
  under a login that can read branch protection, which no session holds;
  under the sessions' App it answers could not check, by design, and a
  session reads the same preconditions by hand, each required check named by
  `rules/branches/<base>`. On every run it prints what it does not read, each
  of which stays with the person who merges and the session: the owner's
  word naming the act, or a bypass holder's own judgement, the one cold
  review and its dispositions, the merge method, what the merge closes, and
  how the branch met `main`. A ready verdict is not the owner's word.
- **A commit a session makes carries no `Co-Authored-By` trailer, and
  nothing in its place.** Its author, the sessions' App, says who made it,
  and the App's own page on GitHub says what it does. Where a tool adds the
  trailer by default, the tool's setting is changed rather than the trailer
  removed by hand: on the owner's workstation, Claude Code's
  `attribution.commit`, which the workstation's installer writes.
- **A squash lands the pull request's title and body on `main`, and not its
  branch commits.** In a public repository, which squashes, the body's evidence
  is in `main`'s history, and a branch commit that a body, a review, a comment
  or an edge-case record names is named with its pull ref beside it,
  `pull/<n>/head`, and is re-read after `git fetch origin pull/<n>/head`, since
  a clone of `main` does not hold it.
- **A merge closes nothing by default.** The owner's rule is that a pull
  request does not close an issue without a clear reason. The body carries
  `Autoclose: none`, and the issue is closed by hand once the reading its
  done-when names exists. When there is a reason, such as the merge itself
  being the done-when, the closing verb and the `Autoclose: #N` trailer go
  together.
- **One cold review per pull request, before it leaves draft or merges.**
  Where the pull requests of a round or a sweep, a pin sweep included, carry
  one change across repositories, one review over all of them is each one's
  review. A review starts once the latest run of every required check is green
  at each head it covers, or its brief says which check is red and why the
  review starts anyway. The reviewer shares none of the author's context and
  is not an automated review command: it gets the pull request number, the
  issue or ruling it builds against, this file's binding sections and the
  commands to run, and runs them against the head and against `main`. Its
  findings are posted as a comment on the pull request, or for a round or a
  sweep on the issue that carries it, which each pull request links where its
  visibility allows. That comment names the effort the review was briefed at,
  medium by default, and the effort the reviewer reports, where that differs.
  Each finding is closed as taken, with the fixing commit, or declined, with
  the reason, against the review's own checks re-run at the new head, in that
  comment or in a dispositions comment after it. A second review happens only
  when the owner asks for one.
- **A pull request leaves draft when its code is ready, not when its slot
  comes.** It opens as a draft, so its cold review comes before it leaves.
  Ready means its one cold review is dispositioned, the latest run of every
  required check is green at its head, and nothing its body lists as owed
  before it leaves draft is open. The session that built it takes it out of
  draft once that holds, and says so on the pull request. `draft` means the
  code is not ready; the merge's slot lives on its day card and its row on the
  [estate board](https://github.com/orgs/catincloud-labs/projects/1), never in
  the draft flag. Leaving draft removes the last lock GitHub enforces against
  a bypass merge of a green pull request, the owner's or a named holder's. A
  session cannot merge in either state: GitHub refuses the merge to the
  sessions' App.
- **A reference to another repository's issue is qualified:** `owner/repo#N`
  or a full link. A bare `#N` links this repository's number, in a comment as
  in a body.
- **A value has one home, and everything else points to it.** A date, a
  window, a SHA or a count that one issue, record or document owns is written
  there. An issue's or pull request's body, and a Trigger on the
  [estate board](https://github.com/orgs/catincloud-labs/projects/1), point to
  it instead of copying it: *see #N for the date*, or the rule that derives
  the value (*the day after the window #N sets ends*), with only the context
  that goes beyond who, what, when, where and why. A Trigger keeps the time
  form and the Trigger date the board's README requires; the rest of its text
  points. A dated reading of the world or of a commit, such as a measurement,
  a hash, a command's output, or a return's merge commit and its `mergedAt`,
  is evidence of its day and stays; a dated reading of a value another record
  owns is a copy. A copy is replaced by a pointer, never re-dated. Copies
  already standing are not swept for: one is replaced when a change touches
  its sentence, and the rest stand until their items close and leave the
  board.
- **A claim a session posted on an issue, wrong when it was posted, is
  corrected by a follow-up comment** that cites the comment it corrects, not by
  editing it. A draft pull request's body is edited freely, with no note;
  once it has left draft, its body may be corrected in place,
  with a visible dated note saying what changed.
- **A ruling given in a session becomes a record once it is a comment on the
  issue it decides,** carrying the owner's words and posted before the pull
  request that cites it.
- **Read the thread before posting to it.** Re-fetch an issue's comments
  immediately before posting a proposal, a ruling or a question there, and read
  every one since your last read. Quote a comment you cite by its id, not a
  summary of it.
- **A return to another repository's issue carries the merge commit and its
  `mergedAt`.**
- **A branch with a pull request is brought up to `main` by merging `main`
  into it,** never by a rebase or a force-push: its body, its review and its
  comments cite its commits. In a public repository too: the squash takes the
  branch's tree, and its pull ref keeps the commits they cite.
- **A session cleans up what it made once the work that needed it has
  ended:** its pull request merged or closed, or, for work with no pull
  request, its record posted, not the issue's close. Where that session has
  ended, the session that started that session does this; what neither can
  reach is listed for the owner on the task's issue and never removed. In
  any clone, one outside the organisation included, these need no further
  word:
  - a worktree it made, once `git status --porcelain --ignored` shows only
    caches a tool rebuilds (virtual environments, test and lint caches, build
    output), `git stash list` shows no entry made on its branch, and its head
    is on `origin/main` or equals its merged pull request's head; any other
    ignored file is copied out first unless a durable copy holds it.
    Unlocked if locked, it goes by `git -C <clone> worktree remove <path>`,
    run from outside it, then `git -C <clone> worktree prune`;
  - then a local branch that no worktree has checked out, read with
    `git worktree list --porcelain`, whose tip is on `origin/main` or equals
    a merged or closed pull request's head, read with
    `git ls-remote origin refs/pull/<n>/head` since a squash leaves no tip on
    `main`, by `git update-ref -d refs/heads/<branch> <tip>`, which deletes
    it only at that tip;
  - a branch a merged pull request carried that the merge left on the
    organisation's remote, its tip equal to the pull request's head as
    `git ls-remote origin refs/heads/<branch>` reads it after the merge and
    again just before, since the push checks no tip, by
    `git push origin --delete <branch>`; never one the repository keeps for
    its own use;
  - its own scratch folder, and a staging folder it made once the hand-off's
    act is recorded done.
- **Everything else needs the owner's word:** any act on a remote outside the
  organisation; a remote branch of a pull request closed unmerged, which its
  deletion keeps from reopening, or of none; anything the session did not
  make or another session uses; and any `--force`. A clone outside the
  organisation does not load this file, so a brief for work there carries
  these bullets.
- **A worktree a session adds with `git worktree add` is locked while in
  use,** by `git worktree lock --reason <owner>/<repo>#<n>` naming its task,
  since nothing else marks it live: `git worktree remove`, even with one
  `--force`, refuses it. A session unlocks its own, or, once that session has
  ended, one whose reason names a task it started; any other lock stays and
  is listed for the owner.
- **Copy first, re-read, then remove by literal path.** What only the thing or
  the session holds, such as notes, drafts or a last message, is copied to a
  durable place before the removal or before the session ends. The state is
  re-read just before the removal, and the command names the path itself,
  never a variable or a wildcard. On any doubt or refusal, nothing is forced:
  the owner gets the exact command.

## Repo conventions

- **Line endings are LF everywhere,** enforced by `.gitattributes`. Do not let
  CRLF in.
- **No tool-specific configuration is tracked.** Governance lives in this
  file, which every tool reads. `.claude/` stays in `.gitignore` so
  machine-local state cannot arrive by accident; it is not a place to put
  anything shared.
- **Enable the hook per clone - it does not install itself - unless the
  clone already sets a hooks directory.** If `git config --get core.hooksPath`
  prints a value (it reads every scope, so a global setting counts), keep it:
  that hooks directory is expected to run `.githooks/commit-msg` itself, and
  if its `commit-msg` does not, add that call there. Otherwise run
  `git config core.hooksPath .githooks`. That command sets this clone's value
  with no warning, replacing a local one and overriding a global one, so on a
  clone that had a hooks directory it stops every other hook that directory
  ran here. The rule follows `catincloud-labs/dagster-dex#172`, and the header
  of `.githooks/commit-msg` points here.
  - `scripts/check_hook_mode.py`, in the `closing keywords` job, refuses a
    tracked `.githooks/commit-msg` whose index mode is not `100755`, the mode
    git on Linux and macOS needs to run it.
- **Markdown is linted** by the `markdown` job with
  `.github/markdownlint.json`, passed by path. Which rules are off is read
  in that file, and each is off deliberately. `MD041` (first line must be a
  top-level heading) is off because the GitHub templates under
  `.github/` correctly do not start with an H1 - the PR or issue title is the
  heading - and that is the shape GitHub expects, not a defect to fix. A
  `.markdownlint.json` at the root would not be read: the config is named on
  the command line.
- **The checks are two workflows, and each guard they run is a script in this
  tree.** The suite and the Markdown lint are the two that are not: `pytest`
  and `markdownlint-cli2`, each named in the job that runs it.
  - `.github/workflows/checks.yml`: count its jobs with
    `sed -n '/^jobs:/,$p' .github/workflows/checks.yml | grep -c '^  [a-z0-9-]*:$'`
    or read the file, never a number written here. The class carries digits
    because `tests-3-13` has them, and a class without digits misses that job.
  - `.github/workflows/pr-hygiene.yml`: the verification-section gate and the
    deploy-label guard, which is why it listens for `labeled`. Its rendered
    job name is its check context, the string a required check is matched
    by, so neither its job id may change nor a `name:` be added; the file
    says why. `gh api repos/catincloud-labs/crosslink/rules/branches/main`
    reads the contexts the rulesets require.
  - The release path is two more workflows, in the release bullet below, and
    the daily run against dbt's newest files is one more, in the bullet after
    this one. List `.github/workflows/` for its files, never a number written
    here. None of them calls an action from another repository of this
    organisation, and none reads a secret but the run's own token.
- **`.github/workflows/dbt-newest.yml` runs the dbt checks against dbt's
  newest files, daily and on dispatch, and never on a pull request** (#48,
  rulings 9.1, 9.2 and 10.2). It runs `tests/test_dbt_spelling.py` and
  `tests/test_dbt_spelling_writes.py` at the revisions `tests/dbt_spelling.py`
  resolves, reading the registry through its one loader (#56, ruling 5.2),
  and acts only on red. `scripts/file_upstream_red.py`, this tree's own,
  ported from `dagster-dex`'s, files one issue labelled `upstream:dbt` for the
  reds not already open, and fails closed; this is the one workflow granted
  `issues: write`. Its preamble names its forced reds, dispatched one at a
  time, each waited for (#48, ruling 9.2).
  - The `schedule state` job in `checks.yml` reads the workflow's `state` and
    its latest run on every pull request, through `scripts/schedule_state.py`,
    also this tree's own, and is red when the state is not `active` or no
    scheduled run has been created in two days; a dispatch never counts (#48,
    rulings 9.5 and 9.6). Whether it can stop a merge is the organisation's
    rulesets' to say, and the command
    `gh api repos/catincloud-labs/crosslink/rules/branches/main` reads them.
- **The release path is `.github/workflows/publish.yml`, and nothing uploads
  from a private repository.** That file's name and its upload jobs'
  environments, `pypi` and `testpypi`, are what the trusted publishers on PyPI
  and TestPyPI are registered against: rename the file or an environment and
  the index refuses the upload. `.github/workflows/release.yml` holds the tag
  checks and is called by it. Read the jobs from the two files, never from a
  list written here. `rehearse` and `publish` run only where the repository is
  public.
  - **A session never cuts or pushes a `v*` tag, and never creates an
    environment or a publisher:** those are the owner's.
  - `.github/allowed_signers` names the key a release tag is signed by, and a
    tag signed by a key it does not name does not verify.
  - The version is written twice, in `pyproject.toml` and as `__version__` in
    `src/crosslink/__init__.py`, and they move together: the `build` job
    refuses a wheel where they differ.
- **Every `check_*.py` under `scripts/` is a vendored copy,** with its
  self-test and its requirements file where it has them. Never edit one here.
  Each is the file this organisation's other public repositories carry under
  the same name (compare blob ids with `dagster-dex`'s `scripts/`), so a local
  edit is drift, and a defect in one is fixed at its source and vendored again.
  `scripts/adr_preconditions.py` is this tree's own: it reads `docs/adr/` and
  this tree's citations of those records, and nothing else.
- **The release scripts `.github/release/check-provenance.py`,
  `check-version.sh`, `read-back.sh` and `verify-tag.sh` are shared with
  catincloud-labs/ration,** byte-equal to the files of those names there. A
  change to one is made in both repositories, and the two are compared by
  blob id: `git rev-parse <commit>:<path>` in each clone
  ([ruling 8.4](https://github.com/catincloud-labs/crosslink/issues/56#issuecomment-7602225777)).
- **The suite imports `ration`,** from the release the public
  `catincloud-labs/ration` uploads to PyPI. `pyproject.toml`'s `service` extra
  pins the distribution `catincloud-ration`, which imports as `ration`, to one
  exact version (`pyproject.toml` says why an index requirement),
  `tests/test_serve.py` and `tests/test_produce.py` import it, and both `tests`
  jobs install the extra from the package index, with no credential. There is
  no skip: a suite that cannot import the codec the comparer runs is red.
- **`src` is held to a coding standard at its strictest class, class A, read
  by `scripts/check_power_of_ten.py`** in the `power of ten` job: cyclomatic
  ceiling 10, at most 40 statements a function, strict typing, no recursion,
  no `while True`, no `global` or `nonlocal`, no mutable default argument, no
  blind `except`, and no call or load by a name computed at run time.
  - The vendored `check_*.py` copies under `scripts/` are class B, named one
    by one in the job because the rest of that directory is this repository's
    own class C code: ceiling 15, 60 statements, the type checker's default. A
    copy that misses a class B ceiling is fixed at its source.
  - `scripts/check_power_of_ten.py` is the **one reader of suppressions**: a
    deviation is a `noqa` or a `type: ignore[code]` that names the rule with
    its reason on the same line, and one that is unused or gives no reason is
    red.
  - **Four of the five class A deviations the checker counts are the design;**
    the fifth is the blind `except` with which the calibration's outcome
    reader records what an arm raised. The four: `produce.resolve` imports the
    module `--load` and `--carve` name, which is the deployer's own tree;
    `conformance_calibration.observed_outcomes` calls a contract's `test_`
    methods by name, as pytest collects them; the tier-2 contract calls
    `changed_layers`, which the model's `Fingerprint` declares and the
    protocol does not; and the contract's one fixture is decorated by
    pytest, which the type checker reads this tree without.
  - **`power-of-ten.json` at the root declares what `src`'s own suite reads.**
    Rule 3 lists `src`'s reads of what another process sends: the comparer's
    receive, bounded at a whole frame at `ration`'s maximum and read by
    `tests/test_serve.py::TestTheReceiveIsBounded`; the whole of a request to
    the comparer, bounded in time by `timeout` in `src/crosslink/serve.py` and
    read by `tests/test_serve.py::TestTheWholeRequestHasOneDeadline`; the
    comparer's drain of what a client still sends after a refusal decided from
    its request's head, bounded in bytes and in time by `drain_bytes` and
    `drain_seconds` in `src/crosslink/serve.py` and read by
    `tests/test_serve.py::TestTheDrainIsBounded`; what the accepting loop
    throws away of a connection refused for being one too many, bounded by the
    same two and by `max_connections` in number, and read by
    `tests/test_serve.py::TestTheConnectionsAtOnceAreLimited`; the producer's
    read of the body of the comparer's answer, bounded at `MAX_ANSWER_BYTES`
    and read by `tests/test_produce.py::TestTheAnswerIsBounded`; and every
    byte `http.client` reads for an answer, bounded in number by
    `_MAX_RECEIVED_BYTES` in `src/crosslink/produce.py` and in time by the
    post's timeout, and read by
    `tests/test_produce.py::TestTheWholeAnswerIsLimited`. Each names a
    violator: for the receive and the answer's body, one that refuses too
    late, for the drain, one that reads until the client closes, for the
    accepting loop, one that waits for the client it refused, and for the
    whole request and the whole answer, the standard library's own readers.
    `deliver.py`'s `git` calls work on a clone this process made, so they are
    not on the list. Rule 5 names `tests/test_load_time_checks.py`, whose
    `PLANTS` table holds one wrong fact per load-time check in `src`, and
    which walks `src` so a check added with a message of its own and no plant
    reads red. A load-time check is an explicit `raise` at a module's top
    level, never an `assert`. The day `src` adds a read from another process,
    the declaration is false, and the same change lists the read and names its
    reader.
- **A false comment in a code or configuration file is rewritten, and its
  old text is cut.** This covers a comment or a docstring in any file that is
  not Markdown: `.py`, `.toml`, `.yml`, `.sh`, `.json` and the like. When one
  is found false, the change that finds it rewrites it to what is true at
  `main` and deletes the old text. The old text is not kept beside the new,
  under a marker or as a correction in place (*this used to say*), and it is
  not moved to `CHANGELOG.md` or any other history home: it stays in git
  history, and the pull request that rewrites it says in its body what was
  cut.
  - A `.md` file is a document, and a false sentence in one follows *Living
    documents and records* below instead.
  - A vendored `check_*.py` under `scripts/` is not edited here, so a false
    comment in one is cut at its source and vendored again.
  - A marker or an in-place correction in any other file that is not Markdown
    is rewritten by the next change that touches its sentence, by the same
    rule. This lists the markers written with the word `DEAD`, from anywhere
    in the checkout, and prints nothing when there are none:
    `git grep -n -w DEAD -- ':/' ':(top,exclude)*.md'`. A correction written
    in prose has no fixed form, and no command lists it.
- **This repository's records,** for *Living documents and records* below,
  are the accepted ADRs in `docs/adr/` (not `0000-template.md`) and the
  entries of its history homes: `CHANGELOG.md`, and any `*.history.md` that
  is tracked.

## This repository is ASCII

**No em-dash, no emoji, no character above U+007F, in a tracked file or in
its name.** Guarded by `tests/test_ascii_only.py`, which reads the working
copy of every file `git ls-files` reports, so it holds for files nobody has
written yet, once they are tracked.

Two reasons, and they fail differently:

- **Encoding.** An exception message, a log line and a command's output are
  read in terminals whose encoding nobody here controls. A character that a
  browser renders is not thereby one a console at cp1252 prints.
- **Register.** This tree is written to be read by strangers. Em-dashes and
  severity emoji are a recognisable machine-written signature, and a package
  asking to be read should not carry one.

Use `-` for an em-dash, or restructure: a colon, a comma or parentheses
usually say it better. Use `->` or `=>` for an arrow and `...` for an
ellipsis. A string that has to hold such a character, as a test of non-ASCII
input does, writes it as an escape.

The test skips a tracked path that matches one of four patterns, held in its
code. A published copy of this tree tracks no path they match, and the test's
docstring gives the command that shows it. It skips nothing by file type.

## Living documents and records

- **Every tracked document is a record or living.** A record is an accepted
  ADR, an entry in a history home, a dated snapshot, or a document whose own
  `Status:` says frozen. A history home's lead, which says what the file
  holds, is living; its entries are the record. Every other tracked document
  is living. A document here is a `.md` file; a comment or docstring in any
  other file is code, and a false one follows the rule in *Repo conventions*
  above: rewritten, its old text cut, nothing moved to a history home.
- **A living document states the present.** When a sentence in one is found
  dead, the change that finds it rewrites the sentence to what is true at
  `main`. In the same commit, the dead text moves to the document's history
  home as a blockquote, under a heading that names the document and the
  section it came from, with the date it was read and what it was read
  against. It moves verbatim, except that line breaks may be joined and
  leading indentation a blockquote cannot carry is dropped. A caution that
  goes false is a dead sentence like any other.
- **The history home is `CHANGELOG.md`,** unless a `<name>.history.md` is
  tracked beside the document, which is then its home.
- **A marker is written only in a record,** whose text is not rewritten. It
  opens its own line with `**DEAD YYYY-MM-DD.**`, the date it was read, then
  what it was read against and what killed the clause. It states the past
  only: the past tense for the world, the present only for what a named
  commit or test holds and what the marker quotes, and no forecast (*yet*,
  *until*, *next*). A clause takes at most one marker: a clause in an ADR
  that dies again is a superseding ADR's work, as a dead decision always is.
- **A living document carries no marker.** A sentence there is either true or
  rewritten, so a correction in place (*this used to say*) is the thing this
  section replaces.

## The owner's workstation

This repository is authored on the owner's Windows workstation, with Git Bash
and Windows PowerShell 5.1 side by side. Each trap below was read there on
2026-10-12 and has been paid for at least once; re-read one before relying on
it.

- **A command handed to the owner runs in either shell.** One command per block;
  paths as `C:/...`; no `&&`, `||`, `;` chains, `$VAR`, `$(...)`, heredocs,
  `2>/dev/null`, line continuations or placeholders: a missing value is printed
  by a command handed over first. A command needing Git Bash says so on the line
  above it or comes with its PowerShell twin. A Windows command with `/flag`
  arguments (`schtasks`, `reg`) is marked as PowerShell. A `gh` command names
  `--repo <owner>/<repo>`, and an `ssh` command reaches one host.
- **Never run `python -`,** which reads its program from standard input: here it
  can hang until killed, even on an empty heredoc or `</dev/null`, or end
  silently having done nothing, and a script fed to it is decoded as cp1252. A
  Claude Code hook on the workstation refuses its plain spellings, interpreter
  options before the `-` included (`python -I -`, `python -X utf8 -`), and
  misses others, such as `bash -c 'python -'` or a `-` on a continued line.
  Write a script, a commit message or a pull request body to a file and use it
  by path (`python <file>`, `git commit -F <file>`,
  `gh pr create --body-file <file>`). A heredoc through an agent's shell can
  halve backslashes, so text holding one goes through a file too.
- **Git Bash rewrites path-shaped arguments.** Set `MSYS_NO_PATHCONV=1` on the
  one command that passes a `rev:path`, a `/`-leading pattern or a `/flag`.
  Never export it: it breaks `/c/...` paths for the rest of the shell. A
  rewritten argument fails quietly and can give an empty answer that looks real.
- **Git Bash `grep` cannot see a carriage return,** so its CR count is wrong
  either way. Check line endings with `git ls-files --eol` or a byte count in
  Python, and have Python write LF explicitly: bytes, or `newline` set to a line
  feed.
- **`jq` is not installed** (read 2026-10-13: `jq --version` prints an error in
  either shell, where `python --version` prints a version; `command -v jq` is no
  check in PowerShell, which runs it as `Get-Command -Verb jq` and prints
  nothing whether or not the tool exists). `gh --jq` works, built into `gh`;
  filter with it, `grep` or Python.
- **Python's default encoding here is cp1252,** so Python that prints
  non-ASCII runs as `python -X utf8`. A PowerShell 5.1 `Get-Content` and
  `Set-Content` round trip turns LF into CRLF, and mangles UTF-8 once either
  side names an encoding: never round-trip a tracked file through it.
- **A secret is compared by hash, never by diff:** a masked diff can print the
  whole value. Fetch a secret to a file, never to the terminal.
- **An agent's permission layer may refuse an act** (a secret read, an `ssh`, a
  merge, a scheduled task). Do not retry it in another form: hand the owner the
  exact command, one per block, and read the result back.

## Tests merged to main

This section is kept byte-identical in every repository that carries it.

A test case stays merged on `main` only when it is one of four kinds. Every
other case is an edge case: it is run on its branch and recorded there, and it
is not merged. Whether a kind applies is read. Whether another kept case
already covers a case is decided by planted defects, never by reading. A
control's arms and a contract's stated refusals are counted by clause.

- **The kinds kept.** Every kind that applies is recorded; only the verdict
  decides keeping.
  - A **contract**: an interface something else calls, including data
    contracts and a case asserting that two tracked files agree. *Something
    else* is another repository, an outside tool or service the tree calls or
    parses, an operator's command, configuration another repository writes, or
    a tracked document that relies on it. An interface nothing calls is not a
    contract.
  - **Governance**: who may act, spend, approve or provision, and whether an
    act happens: a dry run, a confirmation or an acknowledgement that withholds
    a write, a spend or a provision.
  - **Provenance**: where something came from.
  - **Calibration**: a control's own arms, shown to fire on a planted defect
    and to stay quiet on a clean case.
- **A case that runs no code of the tree,** only a dependency's or an outside
  tool's own behaviour, is governed by this bullet and not by *something else*
  above. It is a contract only where one of these, other than the test, names
  or carries the reliance: the code that branches on the behaviour, the
  repository's contract document, or the repository's agent rules. One case is
  kept per relied-on behaviour. A case pinning a known defect stays while a
  tracked document other than the test states the measured shape.
- **A check of the test's own helper, fake, fixture or harness** stays only
  where the kept case it serves would pass vacuously without it, and it follows
  that case. A test comparing its own constants or fixtures is not a case
  asserting that two tracked files agree.
- **Counted by clause.** A clause is cut as the governing text cuts it: one
  condition the text states is one clause, such as one side of a range, one
  forbidden character class, one spelling an outside grammar honours. A case
  fires a clause when its input meets that clause's condition. Keep one firing
  case per clause, and one quiet case per place the rule is enforced. The
  place is where the code enforcing the rule lives; a second call site of that
  code is not a second place.
  - One case may fill several clauses' slots, or a place's one quiet case,
    when a planted deletion of each clause's branch turns it red. Where
    clauses share one branch, each clause still keeps a case that fires it.
  - A case exactly at a bound stays only when a named dependent relies on the
    bound being inclusive.
  - An empty-input case stays only for a control that must fire on an empty
    set. A case asserting that empty input passes by design is a quiet case.
  - A further case stays only when it reaches a different code path, a branch
    whose deletion, or another plant that counts under *Plants decide
    coverage*, no other kept case would notice, or when it holds a type a
    contracted schema in the tree declares.
  - Plants compare a clause's firing cases only within that clause: a clause
    keeps a case that fires it even when the plant that turns that case red
    also turns another clause's case red.
  - An arm recorded once against a planted defect, written down where it ran,
    needs no case on `main`.
- **Plants decide coverage.** Whether another kept case notices a case, and
  which cases for a clause or a place are equal, are decided by running
  plants, not by reading. This applies only to a case of a kind kept; a case
  of none is an edge case without plants. A clause's only firing case and a
  place's only quiet case raise neither question, and are sorted by reading.
  Where a clause has more than one firing case, or a place more than one
  quiet case, a reader without plant results marks each of them *plant-owed*
  and does not sort it. The rest of this bullet is applied only by a sort
  that holds plant results.
  - The plants are one deletion per branch of the code that enforces the
    clause, and a flip of the clause's own value where the clause is a value.
    A case reached only by a branch no plant covered stays.
  - A plant counts when it is a deletion, a flip of the clause's own value, or
    a defect the governing text or a record names: the clause's own named
    failure, such as an inclusive bound made exclusive, or a defect that
    reached `main`, cited where it was found. No other plant counts. A case
    that only a plant that does not count separates is undecidable, and it
    stays.
  - A plant that stops at its time cap is not noticed by any case: it cannot
    move a case, and the cases it touched stay.
  - A deterministic crash counts as noticed: a run of the kept cases that goes
    red by a crash has noticed the deletion.
- **A refusal a contract states** keeps one firing case per stated clause,
  when removing its enforcement changes what a caller sees. Stating the limit
  in a document is not enough. A stated status that no reachable path raises
  is an edge case until a path reaches it.
- **A caller includes a named reader of the output:** an alert rule, a runbook
  query, a readout, a sensor, or a document that relies on it. A CI check is
  a named reader only when it reads the output in the same pipeline, with no
  person in between; an output a person pastes into a document is read
  through the document, not by the check that reads the document. Where none
  is named, a reader is warranted by default only when the output is the only
  production evidence of a governance refusal, a provenance record or spend.
  *Spend* is money a call bills: a line reporting API points or quota is not,
  for that reason, production evidence of spend. The owner can override that
  default for a kind of output. Where a warranted reader is missing, the case
  is kept and the reader is owed; in a sweep, it is added in that repository's
  sweep pull request. Where none is warranted, the case is an edge case.
  This is judged once per kind of output, by event or field name, not per
  case.
- **A regression case** stays only when its defect reached `main`, meaning a
  commit on `main` held it, and the case protects one of the four kinds. It
  cites where the defect was found. A case labelled a regression that cites no
  commit is sorted like any other case. A regression label never removes a
  case that is a clause's firing case.
- **The unit** is the case as its runner reports it: a pytest node id with its
  parameter id, a terraform `run` block, a dbt test, or one `expect(` or
  `check(` call. The rule binds any file or `--self-test` mode whose job is to
  run cases against the tree, wherever it sits. *Not merged* means the tree. A
  check that asks one question for a person is a reading, not a test, and is
  removed once answered. A fixture follows its cases, and one that no kept
  case uses is removed in the same change.
- **Which case represents a group.** Plants decide which cases are equal.
  Among unequal cases for one clause, the one whose planted deletions cover
  the most of the clause's branches stays. Among equal ones, the author of the
  change chooses the one another document cites by name, otherwise the one in
  the defect's shape, otherwise the first in the file, and review checks the
  count, not that choice.
- **Where cases run.** Kept cases run in CI on every pull request. Edge cases
  run on the branch. A control's arm may instead be run once against a planted
  defect and recorded where it ran. Nothing is assigned to a continuous place
  yet.
- **An edge case is recorded** by committing it on the branch and removing it
  by a later commit before the merge. The pull request body names the commit
  that held it, the command, and the outcome at that commit, so anyone can
  re-run it with `git show <commit>:<path>`.
- **A kept case's plants are recorded** in the body of the pull request
  that adds or changes it: the commit the plants ran against, the
  command, and each plant with the kept cases that noticed it. A case
  that raised no coverage question, a clause's only firing case or a
  place's only quiet case, is marked so instead.
- **The words.** A *control* is a check shown to fire on a planted defect and to
  stay quiet on a clean case. A *guard* is a control that refuses.
  *Validation* is a check run against the running estate.
- **What checks this is review,** until ruled otherwise.

## Registries

How this repository keeps its registries: the lists, values and tables it
keeps by hand. Each rule below was ruled on #56 and links to its ruling,
which holds the reasoning; nothing here restates it. The builds that bring
the tree to these rules are #56's sub-issues, and each has landed. A ruling
given after them is built by a change that cites it.

The model is dagster-dex's section *Registries* at `2ba28ee`. Its rulings on
catincloud-labs/dagster-dex#249 count here where their reason holds for this
repository: whether a reason holds is proposed by a session and ruled by the
owner, decision by decision, and a ruling made on one of that epic's builds
is not precedent here. A departure from one is written beside the rule it
departs from, and a later change to dagster-dex's convention reaches this
repository only as a decision ruled here
([decision 1](https://github.com/catincloud-labs/crosslink/issues/56#issuecomment-7600581826)).

### What a registry is

Ruled by [rulings 2.1 and 2.2](https://github.com/catincloud-labs/crosslink/issues/56#issuecomment-7601490312),
which take dagster-dex's definition and what it leaves out. What the census
below prints is sorted by it (2.1).

- **A registry is a list, a value or a table, kept by hand, that states a fact
  about the package, its tree, or an interface it depends on.** That includes
  another tool's vocabulary copied here, and a single value a user sees or
  writes.
  - Facts stated in a file whose format a consumer sets, such as
    `pyproject.toml`, the workflows, `.github/allowed_signers` and
    `power-of-ten.json`, are registries.
  - A set of values a check requires the tree's files to use is a vocabulary
    of the tree, and a registry.
  - A name one file sets and another reads, such as an environment variable,
    is a registry held as copies.
  - `LICENSE` and the `license` field of `pyproject.toml` are two statements
    of one fact, a copy.
  - A table of planted defects or calibration arms is a registry where it
    claims to cover a set (2.2): `PLANTS` in `tests/test_load_time_checks.py`,
    `ARMS` in `.github/release/check-dist.py` and `ARMS` in
    `.github/strangers/arms.py`. Every other such table is calibration.
- **What does not count, and what governs it instead:** a check's own
  recognition rules and filing conventions, by that check's calibration;
  dataclass defaults and enum members, by the type check, the coding standard
  and semantic versioning; test inputs, fixtures and stand-ins, and the
  calibration tables 2.2 leaves out, by *Tests merged to main*; and dated
  measurements, each a reading of its day. The per-file
  `SPDX-License-Identifier` headers are not registries: each is its file's
  own declaration. The vendored files left out are the set *Repo conventions*
  names (2.1).
- **Whom the registries serve first:** end users, then contributors and
  maintainers. Among end users, in this order: someone deploying the producer
  and the comparer, then someone using the library in their own code, then
  someone implementing a format against the contract, then someone writing
  declaration files
  ([ruling 2.3](https://github.com/catincloud-labs/crosslink/issues/56#issuecomment-7601490312)).
  The order sets which candidates are taken first; whether a registry moves is
  decided by whether an end user meets it at all, not by rank.

### Where a registry lives: the form follows the reader

Ruled by [rulings 3.1 and 3.2](https://github.com/catincloud-labs/crosslink/issues/56#issuecomment-7601625352),
which take dagster-dex's rule.

- **A registry the package's own code reads stays a Python constant in
  `src/`.**
- **A registry an end user meets and the package's own code does not read,
  other than a table in the document that explains it or a document's own
  header, moves into a YAML file in `registries/`,** at the top of the tree,
  one file per subject. Tests may read it. `registries/dbt-spelling.yml`
  holds dbt's spelling, #48's (3.2).
- **A registry only contributors and maintainers meet stays as it is:** a
  Python constant beside the test or script that reads it, or a Markdown
  table.
- **Facts in a file whose format a consumer sets keep that format,** and
  nothing is moved out of such a file for its format's sake.
- **No registry file ships in the wheel or the sdist.**
- **A statement of a fact whose home is elsewhere, in prose or in a table, is
  a copy.** It takes no form of its own, and is held as *Copies* below says.
  - **A departure from dagster-dex,** whose ruling 2.10, as its section
    *Registries* at `2ba28ee` writes it, holds a docstring a reader meets
    apart from its constant a copy, even in the file that holds it, and a
    comment part of the home only on the home's own lines: here a
    docstring or comment under `src/`, `scripts/` or `.github/` that
    restates a registry's value is read by a person in the change that moves
    its subject, as a design page's prose is, and is not a copy a test holds
    ([ruling 8.9](https://github.com/catincloud-labs/crosslink/issues/56#issuecomment-7626992711)).

### How a registry reaches its readers

Ruled by [rulings 4.1 to 4.4](https://github.com/catincloud-labs/crosslink/issues/56#issuecomment-7601708310),
[ruling 4.5](https://github.com/catincloud-labs/crosslink/issues/56#issuecomment-7603041063)
and [ruling 4.7](https://github.com/catincloud-labs/crosslink/issues/56#issuecomment-7607061084).

- **By a link to its home, or by a table a test holds equal to its home. No
  table is generated** (4.1).
- A link from `README.md` to a file in `registries/` is an absolute link into
  this repository's `blob/main`, the README being the PyPI page too (4.1).
- The deployer's vocabulary is stated in a table in `README.md`, *What the
  comparer and the producer write*, after *Running the comparer* and
  *Running the producer*, held equal to the constants in `src/` both ways by
  `tests/test_deployer_vocabulary.py`: the wire's controls, the comparer's
  layers, its own refusals and its `event` and `objective` values, the
  verdicts and `identity-mismatch`, and the producer's events (4.2, 4.7,
  7.3). The finding kinds are left out, their first reader being the library
  user, whom `help()` reaches with the constants themselves (4.2). The test
  reads every public string constant of `serve`, `service`, `produce` and
  `wire`, and lists those it leaves untabled with their reasons, a registry
  whose home is that test (4.7).
- A test resolves every backticked path, every module or symbol a table's
  row names, and every link into this repository's tree, in `README.md` and
  `docs/design/*.md` (4.3). A link into the tree is a relative path or a
  `github.com/catincloud-labs/crosslink/blob/` or `tree/` URL, read as a path
  in the tree; a link to an issue or a comment is not resolved (4.5).
- A test reads each design document's header: the `Status`, `Describes` and
  `Reviewed` bullets come first and in that order, `Status` is `living`,
  `frozen` or `dead`, every path `Describes` names exists, and `Reviewed`
  opens with a date (4.4).
  - **A departure from dagster-dex,** whose check requires a commit in every
    page's `Reviewed`: here a commit in `Reviewed` is optional for a page that
    cites no code by line, and required of one that does (ruling 4.4, as
    [ruling 8.3](https://github.com/catincloud-labs/crosslink/issues/56#issuecomment-7602225777)
    narrowed it).

### A registry file's shape

Ruled by [rulings 5.1 and 5.2](https://github.com/catincloud-labs/crosslink/issues/56#issuecomment-7601841247),
which take dagster-dex's rule.

- **The test that loads a registry file checks its shape with plain
  assertions:** the fields each entry must carry, their types, and no field
  the reader does not know, so a misspelled field name is refused. The
  expected fields live in the test (5.1). For `registries/dbt-spelling.yml`
  that is `shape_errors` in `tests/test_dbt_spelling.py`.
- **The loader refuses a repeated key,** wherever it appears in a registry
  file, and every test or script that reads a registry file uses that loader
  (5.2). It is `load` in `tests/dbt_spelling.py`, and a registry file added
  later is read by it too.

### Compared with its source

Ruled by [rulings 6.1 to 6.4](https://github.com/catincloud-labs/crosslink/issues/56#issuecomment-7601935262)
and [ruling 6.5](https://github.com/catincloud-labs/crosslink/issues/56#issuecomment-7603041063).

- **Each hand-declared list is compared with its source by a test in a step
  that can read the source, in every direction in which a wrong entry would go
  unseen.** A direction in which the code fails closed counts as governed
  (6.1). Ruling 6.2 names the lists in the tree so compared.
- **Where no step can read the source, the registry says who reads it,
  against what, and when** (6.1).
  - The reads from another process that `power-of-ten.json` declares are
    read by a person in the change that adds one, as *Repo conventions* says:
    JSON holds no comment, so that sentence is where the registry says so.
  - The required check contexts, and the trusted publishers' registration of
    `publish.yml`'s name and its environments, are governed by failing
    closed.
  - Every key in `.github/allowed_signers` is compared, one way, with the
    signing keys GitHub lists for the account `.github/CODEOWNERS` names, by
    a step in `publish.yml`'s `build` job (6.3).
- **A table of planted defects or arms that claims a set is compared with
  it:** `PLANTS` with the load-time checks in `src`, both ways; `ARMS` in
  `.github/release/check-dist.py` with a table of that script's refusal
  causes, both ways, by its `--arms` self-check (6.5); and `ARMS` in
  `.github/strangers/arms.py` with the directories under
  `.github/strangers/`, in that script's own self-check (6.2).
- **In a table in a document, a row that names something a program can list
  is compared both ways by a test with what it names; a cell in prose is read
  by a person in the change that touches the row's subject.** Ruling 6.4 says
  which tables are which.
- dbt's spelling is compared under #48, not under this section (6.1).

### A field that classifies

Ruled by [rulings 7.1 to 7.3](https://github.com/catincloud-labs/crosslink/issues/56#issuecomment-7602047786),
which take dagster-dex's rule.

- **A field that classifies takes a fixed set of values that a test
  enforces.** The set's home is the check that enforces it; another statement
  of it is a copy. In a file in `registries/`, the set is held in that file's
  shape check (7.1). Ruling 7.2 names the homes of the vocabularies of the
  tree's files.
- **A vocabulary the package writes has its home in its constants in
  `src/`, and every place that writes a classifying field writes one of its
  set's constants, never a literal** (7.3). The load-time checks hold each
  set's values distinct. A literal written to such a field is review's to
  see.

### Copies

Ruled by [rulings 8.1 to 8.4](https://github.com/catincloud-labs/crosslink/issues/56#issuecomment-7602225777),
with [its correction](https://github.com/catincloud-labs/crosslink/issues/56#issuecomment-7602500750),
and [ruling 8.5](https://github.com/catincloud-labs/crosslink/issues/56#issuecomment-7603041063).

- **Each registry has one home, and each other statement of it is held equal
  to the home by a test, kept independent on purpose with a comment beside it
  saying why, or removed in favour of reading the home** (8.1). Ruling 8.2
  disposes of each copy read when it was ruled.
- **A value that moves, such as a version or a pin, is held by counting where
  it appears,** `uv.lock` among those places, not by a test that writes it
  down again. Each value so counted is also held to one version across its
  sites (8.1). A tool pin is counted once it is written in a second place
  (the correction).
- **A count written as a word in prose is reworded when a change touches its
  sentence,** to name the set without its size, and no change sweeps for
  them. Rewording a count that is still true moves nothing to
  `CHANGELOG.md`; a count found false is a dead sentence, and moves under
  *Living documents and records* (8.1).
- **A design document that cites code by line names, in its `Reviewed`
  bullet, the commit it was judged at, and its line ranges are read as true
  of that commit:** a dated reading, which is not a registry (8.3). A page
  whose ranges moved after its last review is re-read at one commit: a range
  that does not hold there is rewritten, its old text moving to
  `CHANGELOG.md`, and `Reviewed` gives the re-read's date, says it covered
  the line references, and names that commit (8.5).
- The release scripts shared with catincloud-labs/ration are named under
  *Repo conventions* (8.4). `.github/CODEOWNERS` and
  `.github/markdownlint.json` state this repository's own owner and lint
  style, the same as that repository's: they are not copies of it, and
  nothing holds them to it (8.4).

### The census

Ruled by [ruling 9.2](https://github.com/catincloud-labs/crosslink/issues/56#issuecomment-7602304541).

```bash
python scripts/registry_census.py
```

**The author of a change that adds, moves or copies a registry runs it and
quotes what it prints in the pull request,** and #56's closing comment quotes
it at the head. It prints candidates, each read a superset, and which of them
are registries is the author's reading, by *What a registry is* above. It
reads the files git tracks, writes nothing, and ends every run with what it
does not see. It keeps no list of where each registry lives, and nothing
fails on a registry it finds unplaced. The script is this repository's own,
started from dagster-dex's at `2ba28ee`, and its docstring says what it
changed; a later change to dagster-dex's reaches it only as a port ruled
here.

## State

The read side under `src/crosslink/` shares its origin with the public
`dagster-dex`, and nothing imports across the two;
`src/crosslink/PROVENANCE.md` says what is shared and how to see it. This
repository holds that code as its own source and not as a dependency:
`pyproject.toml` requires no `dagster-dex` distribution.

Tier 3 is declared and deliberately unimplemented.

`docs/design/` holds this repository's design documents. A document there
**describes and never decides**: every decision it touches cites the record
that made it. Its `Reviewed:` line reads as *when it was last judged*, never
as *current*, and a change that falsifies a claim in one edits the page in
the same pull request (`docs/design/README.md`). List the directory for what
exists.

CI runs the suite on every pull request and every push to `main`, from
`.github/workflows/checks.yml`.
