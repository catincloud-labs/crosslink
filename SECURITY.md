# Security policy

## Reporting a vulnerability

**Use GitHub's private vulnerability reporting**, from the *Security* tab of
this repository, or directly at
[Report a vulnerability](https://github.com/catincloud-labs/crosslink/security/advisories/new).
That opens a private advisory only the maintainer can see. Please do not open
a public issue for a security problem: an issue is world-readable the moment
it is filed, and it cannot be made private afterwards.

There is deliberately **no email address here.** A published address is
permanent and gets harvested; private reporting gives the same channel without
one.

## What to expect

This is maintained by one person. I aim to acknowledge a report within **a
week**, and I would rather say that plainly than publish a response time I
cannot hold to. If a report is valid I will work with you on a fix and credit
you in the advisory unless you would prefer otherwise.

There is no support commitment beyond that, and no long-term support branch.
The README says what this package offers and what it does not.

## The surface, stated honestly

The most useful thing this file can do is tell you where to look rather than
assert that it is safe.

- **The library parses YAML you supply** (declaration, semantic and source
  documents, and for a dbt project the `.sql` and YAML files under each
  directory its `dbt_project.yml` names in `model-paths`) with
  `yaml.safe_load`. The package root imports neither `crosslink.serve` nor
  `crosslink.produce`, nor the frame codec they use.
- **`crosslink.serve` binds a socket and decodes bytes another node sent.**
  That is the network-facing surface. A request is judged in a stated order,
  frame before envelope before comparison, and its module docstring gives
  that order. Each value its lines carry in `event`, `objective`, `layer`,
  `control` and `kind` is in the table under *What the comparer and the
  producer write* in `README.md`, except a frame control, which
  `ration.frame` states. The address it binds is `DEFAULT_BIND` unless the
  deployment passes another, and a body larger than `MAX_BODY_BYTES` is
  refused; both are in `src/crosslink/serve.py`. A request that has not
  arrived whole within `_Handler.timeout` of its connection being taken, its
  first line, headers and body together, is given up on, however steadily it
  arrives. Each connection has a thread, and at most `_Handler.max_connections`
  are handled at once: one more is refused as `too-many-connections`, with no
  thread, and logged. Both limits are in the same file, and no flag moves
  them. They limit what the comparer spends and do not share it out: whoever
  can reach the address can hold every place, and others are refused
  meanwhile. After a refusal decided from
  the request's head, it reads and throws away what the client still sends,
  bounded in bytes by `drain_bytes` and in time by `drain_seconds`, both there
  too, so such a request can hold a thread for that time. A refused connection
  is drained within the same two bounds, with no thread. It has **no TLS and no
  authentication**: the frame gives integrity, ordering and versioning, and
  securing the network it crosses is the deployment's. The sender segment of
  the path is addressing, never a credential. The sequence ledgers survive a
  restart, so a replay against a restarted comparer is refused as it would be
  against a running one; removing the ledger file while the process is
  stopped is what clears them, and the docstring says when that is the
  remedy. It keeps two files: the baseline, at the path it is given, and the
  sequence ledgers beside it, at that path with `.ledger` appended, each
  written through a temporary file beside it.
- **`crosslink.produce` imports the modules you name** with `--load` and
  `--carve`, so whoever controls its command line controls an import. It
  reads the store's DSN from the `RATION_DSN` environment variable per run
  and writes it nowhere. Unless it is run with `--dry-run`, each run connects
  to that store, publishes one pointer to it as the writer `--publisher`
  names, and, unless that publication is superseded, sends one `POST` to the
  address given as `--post`, which must be an http(s) URL. It follows no
  redirect, so an answer cannot have it send a request anywhere else. It
  reads an answer's body up to `MAX_ANSWER_BYTES`, in
  `src/crosslink/produce.py`, on a success and on a refusal alike, a redirect
  being one, and refuses a longer one with the rest left unread. For one
  answer, `http.client` reads at most twice that, and one byte more to know
  that there is more. Every byte it reads counts: status lines,
  `100 Continue` answers, headers, chunk sizes and their extensions, trailers
  and body. Over https these are the bytes inside TLS. The producer
  gives up on an answer that is not whole `POST_TIMEOUT_SECONDS`, there too,
  after the request was sent. A proxy's answer to a `CONNECT` is held to the
  same two limits by itself. Resolving the name in `--post` has no time limit
  of the producer's own.
- **`crosslink.deliver` runs `git` as a subprocess,** under whatever identity
  the environment already carries: it clones the repository you name into an
  ephemeral directory, commits there, and pushes one new branch to it, refusing
  a branch that already exists. No parameter in
  that module accepts a credential: the forge half of a pull request is a
  callable you supply. Its other mode writes files into a directory you name,
  and refuses one that is not empty.

If you find any of the above to be untrue, that is itself worth reporting.
