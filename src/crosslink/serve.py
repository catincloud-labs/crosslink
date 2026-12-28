# Copyright 2026 David Anaya
# SPDX-License-Identifier: Apache-2.0
"""The comparer as a process: a long-lived entry point that answers framed fingerprints.

:mod:`crosslink.service` decides what a service *does* with two envelopes and
holds no state; this module is the process around it. It binds an address,
holds the standing objective, and judges one ``POST`` at a time. Nothing in
the library imports it: the package root stays YAML-only, and the frame codec
this module needs arrives through the ``[service]`` extra (``pyproject.toml``
says what that extra pins, and why).

## The order, and why the order is the contract

A request is judged layer by layer, three layers in a fixed order, and each
layer's refusal is its own:

1. **The frame** (``ration.frame``): decoded against the sender's ledger
   before anything looks at the body. A frame refusal --
   ``truncated``, ``crc-mismatch``, ``sequence-replayed`` and the rest --
   answers 400, and the body is never parsed. The ledger is per sender, named
   by the single segment of the ``POST`` path, and the caller chooses the
   senders: a segment naming no configured sender is refused as
   ``unknown-sender`` without decoding the frame, so a stranger cannot
   allocate ledgers by inventing names.
2. **The envelope** (:mod:`crosslink.wire`; ADR-0004): the frame's body,
   decoded only once the frame passed. ``malformed-envelope``,
   ``digest-mismatch`` and the rest answer 422.
3. **The comparer** (:func:`crosslink.service.observe`): the envelope against
   the standing objective. ``identity-mismatch`` answers 422; a verdict
   answers 200.

**Every refusal and every verdict is one JSON line on stdout, and the line
carries ``layer`` as a field of its own.** The failure this is for is a
``crc-mismatch`` and a ``digest-mismatch`` landing as one signal in the log
record. Here they differ in two fields, ``layer`` and ``control``; and
``unknown-payload-kind`` -- the one control name the frame, the envelope and
this module all use -- is told apart by ``layer`` alone, never inferred from
the control. The body is never logged: a refusal's ``detail`` is the codec's
own prose, which carries header numbers only.

A sender's sequence is consumed once its frame passes every frame check,
whatever the envelope and the comparer then decide, because that is the
frame's own rule: an envelope refusal, an ``identity-mismatch`` and a frame of
a kind the registry names but this comparer does not serve (an ``explore-*``
kind) each leave the ledger moved, and the sender's next frame is the
following count. A refusal at the frame layer, or one decided before the
frame is read, leaves the ledger exactly as it was. No refusal touches the
baseline.

## A refusal decided from the head, and the body behind it

Three refusals are decided from the request's head alone: ``unknown-sender``
for a path that is not one segment, ``length-required``, and
``body-too-large``. Each is logged and answered before a byte of the body is
read. The client may still be sending that body, and a body that reaches a
closed socket draws a reset, on which Windows discards the answer the client
had received and not yet read. So after one of these the shell half-closes the
connection, reads what the client still sends, throws it away, and only then
closes: the remedy RFC 9112, section 9.6, gives. The stdlib server half-closes
too, but closes in the same breath, with no read between.

The drain ends at the first of four things: the client closes; the declared
length has been read; ``_Handler.drain_bytes`` have been read;
``_Handler.drain_seconds`` have passed since the answer. The last is one
deadline over the whole drain and not a wait per read, so a client that
trickles bytes holds its thread no longer than one that sends none. A head that
announces no body is not waited for. One that announces a body of no readable
length, by a ``Content-Length`` that is not a number or by any
``Transfer-Encoding``, is drained within the same two bounds. A client still
sending when a bound is reached can lose its answer, as any client could with
no drain.

The three are this module's own. The stdlib handler makes refusals of its own
from a head, for a method other than ``POST`` or a request it cannot parse;
those are neither logged nor followed by a drain, and a client whose body
arrives after one can lose the answer.

## How long a connection is held, and how many are at once

A connection has a thread of its own from when it is accepted, and three things
limit what that costs.

**A request is read whole within one deadline.** From when its thread takes the
connection to the last byte of its body, a request has ``_Handler.timeout`` in
all, and not at each wait: its first line, its headers and its body alike. One
that is not whole by then is given up on. Its connection is closed with nothing
answered and no line written, as a silent one's is.

**What comes after the reading ends too, and by other means.** A request waits
for the ones ahead of it, which are fewer than the limit below, and is then
judged. How long that takes is set by the size of a frame, by the disk and by
whatever reads this process's lines, never by the client. Each of the two
writes of an answer, its head and its body, has ``_Handler.timeout``, and the
drain above has bounds of its own.

**A client that has left is not a fault.** One that resets its connection while
its request is read, or that has gone when its answer is written, ends its
thread there and prints nothing. Only an error of that connection's own is
passed over so. Any other, such as a state file or a line that cannot be
written, has the stdlib server print its traceback to stderr, unless it is a
``TimeoutError``: the stdlib handler takes one raised anywhere in a request for
the connection's own, and closes the connection with nothing printed.

**At most** ``_Handler.max_connections`` **are handled at once.** One more is
refused where it is accepted: ``too-many-connections``, logged like any other
refusal and answered 503, before a byte of it is read and with no thread. It
does not wait its turn. A connection gives its place back once it is closed,
however it ended. A producer that is refused so has the 503 as its answer, and
its next run is a fresh epoch.

A refused client may still be sending its request, so its connection is
half-closed and drained too, or a reset could cost it the answer. The accepting
loop does that, and never waits for a client; the refusal's line takes its turn
with the requests being judged. Each time the loop goes round, about twice a
second when nothing else is happening, it throws away what has arrived and
closes each connection that its client has closed or that has met
``_Handler.drain_bytes`` or ``_Handler.drain_seconds``. At most
``_Handler.max_connections`` are left draining, and one more closes the first of
them. A client whose connection is closed before it has sent its request can
lose the answer.

## The baseline is bytes, and it is on disk

What the comparer holds as its standing objective is the envelope it last
**accepted**, kept as the exact bytes that arrived and written to
``baseline_path`` before the verdict is answered -- so a restart resumes the
objective it held rather than starting from nothing, and the first ``POST``
after a restart is a ``no-drift``, not a ``baseline``. A refused request
never touches it. The write is a temp file
beside the target and ``os.replace``, so a crash mid-write leaves the old
baseline whole rather than half of a new one. A baseline file that does not
decode refuses to *start* rather than being ignored: the comparer's own state
is its own data, and a wrong one raises (the encode posture), because a
silent re-baseline is the failure persisting the file exists to prevent. Delete
the file by hand to mean a fresh baseline; a baseline path whose directory
does not exist, or is one this process cannot write in, refuses to start for
the same reason, at start and not at the first verdict. The second is probed
with the write a verdict makes -- a temp file created beside the target and
removed -- not inferred from permission bits. Without the probe, a
root-owned directory under an unprivileged process starts, prints
``listening``, and fails only at the first accepted envelope, after the
sender has already spent a publication on it.

## The sequence ledgers are on disk beside it

Each sender's ledger -- the last sequence accepted from it -- lives in a
single file next to the baseline, named by :func:`ledger_path` (the
baseline's file name with ``.ledger`` appended), so a restart resumes the
sequences it held. Without the file, the frame's own rule that the first
frame a fresh ledger sees is trusted for ordering would let a frame replayed
to a restarted comparer through: the cost ``ration.frame``'s docstring
states and leaves to its consumer, which here is this module.

The file gets the baseline's care. It is written through a temp file beside
it and ``os.replace``, before the answer, whenever a frame passes the frame
checks. A request's frame is decoded against a copy of its sender's ledger,
and the copy's move is kept in memory only once it is on disk, so a write
that fails leaves memory and disk agreeing. A write that fails, of either
file, raises out of the request: no line is written and nothing is answered,
and the stdlib server drops the connection, so the sender sees no answer,
and prints the traceback to stderr, but for a ``TimeoutError``'s, as said
above. The ledger is written before the
baseline, so an envelope in the baseline always has its sequence in the
ledger: a crash between the two writes leaves a consumed sequence whose
envelope was never kept, and the sender's next frame is accepted. A ledger
file that does not decode refuses to start, as a baseline does and for the
same reason: a silent reset is the replay the file exists to refuse. Its
directory is the baseline's, so the start probe above covers both files. An
entry for a sender this process was not started with is carried forward
unchanged, so dropping a ``--sender`` for a while clears nothing.

## The epoch hazard, and what clears it

The producer's epoch is a store generation, so when a store's data is lost
its epoch begins again below what this ledger accepted. Its frames are then
refused ``sequence-replayed`` (``sequence-duplicate`` for the one frame whose
generation lands exactly on the ledgered sequence) until the rebuilt store's
generation passes the ledgered epoch, which at one generation per run takes
as many runs as the old store had made. That run of refusals is the evidence
that the store lost its data, and a restart does not clear it: a deploy tool
that recreates this process has judged nothing, and the refusals go on. The
remedy is removing the ledger file while the comparer is stopped, after
confirming which producer is live; at the next start each sender's first
frame is trusted for ordering again. The file is read at start only, and a
running comparer writes back what it holds at its next consumed frame from
any sender, so a removal under a running process is undone by that frame.
Removing the file clears every sender's ledger.

## Deliberately absent

TLS, authentication and retries: the frame is integrity, ordering and
versioning, and securing the network it crosses is the deployment's. Any
minted identity:
the sender segment is addressing -- which ledger -- and never a credential, the
objection the envelope's own docstring raises. A baseline per project: v1 has
one producer and one project, and a second project is refused
``identity-mismatch``, which is the reopen signal. A signal handler: a
SIGTERM ends the process, and every accepted baseline and every consumed
sequence is already on disk. A
health route: with a caller as infrequent as one producer, the process being
up is the liveness.
Each is a later change, not an oversight.
"""

from __future__ import annotations

import argparse
import io
import json
import os
import re
import socket
import sys
import tempfile
import threading
import time
from collections import deque
from collections.abc import Buffer, Callable, Iterable, Mapping
from contextlib import suppress
from dataclasses import asdict, dataclass
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import IO, Any

from ration import frame as framing

from .service import DriftVerdict, observe
from .wire import Envelope, WireRefusal, decode_envelope

__all__ = [
    "BODY_TOO_LARGE",
    "Comparer",
    "DEFAULT_BIND",
    "EVENT_LISTENING",
    "EVENT_REFUSED",
    "EVENT_VERDICT",
    "LAYER_COMPARER",
    "LAYER_ENVELOPE",
    "LAYER_FRAME",
    "LEDGER_SUFFIX",
    "LENGTH_REQUIRED",
    "MAX_BODY_BYTES",
    "OBJECTIVE_HELD",
    "OBJECTIVE_NONE",
    "Outcome",
    "TOO_MANY_CONNECTIONS",
    "UNKNOWN_SENDER",
    "ledger_path",
    "main",
    "make_server",
    "serve",
]

# The three layers a request is judged in, in this order. A field of every log
# line and every refusal body, never inferred from the control.
LAYER_FRAME = "frame"
LAYER_ENVELOPE = "envelope"
LAYER_COMPARER = "comparer"

# The controls this module adds to the closed sets it composes. Each is the
# comparer's own: neither the frame nor the envelope is consulted for it.
# Each is decided before a byte of the body is read, but for `unknown-sender`
# on a path that is one segment and names no configured sender, and
# `too-many-connections` before a byte of the request is.
UNKNOWN_SENDER = "unknown-sender"
LENGTH_REQUIRED = "length-required"
BODY_TOO_LARGE = "body-too-large"
TOO_MANY_CONNECTIONS = "too-many-connections"

# The `event` of each line this module writes: a refusal, a verdict, and the
# first line, which says what the process holds.
EVENT_REFUSED = "refused"
EVENT_VERDICT = "verdict"
EVENT_LISTENING = "listening"

# The `listening` line's `objective`: a standing objective read back from the
# baseline file, or none, in which case the first accepted envelope is a
# baseline.
OBJECTIVE_HELD = "held"
OBJECTIVE_NONE = "none"

# The largest frame a receiver must accept: a header and a body of the frame's
# stated maximum, `ration.frame.MAX_BODY_LENGTH`. The request body is one whole
# frame, so the ceiling is the frame's, and a request declaring more is refused
# `body-too-large` before a byte of it is read. A fingerprint envelope carries
# layer names, model names and digests, never data, so this sits far above any
# envelope this package builds.
MAX_BODY_BYTES = framing.HEADER_SIZE + framing.MAX_BODY_LENGTH

# Loopback unless told otherwise: a deployment passes the address to bind,
# and a caller that passes none gets this.
DEFAULT_BIND = "127.0.0.1:8100"

# A sender name: lowercase, digits and hyphens, bounded, so the ledger key and
# the log line are bounded too. The path is exactly one such segment.
_SENDER = re.compile(r"[a-z0-9][a-z0-9-]{0,62}")
_PATH = re.compile(r"/([a-z0-9][a-z0-9-]{0,62})")
_DIGITS = re.compile(r"[0-9]{1,18}")

# The most one read of the drain asks for, so what it throws away is never
# held whole.
_DRAIN_CHUNK = 65536

# The ledger file is the baseline's file name with this appended, in the
# baseline's directory, so one directory holds the comparer's whole state.
LEDGER_SUFFIX = ".ledger"

# What the names above hold by construction, checked when the module loads.
# An explicit `raise`, never `assert`, which `python -O` strips. Each check
# has a planted wrong fact in `tests/test_load_time_checks.py`.
if len({LAYER_FRAME, LAYER_ENVELOPE, LAYER_COMPARER}) != 3:
    raise RuntimeError("serve: two layers are one string, so a line cannot say which layer refused")
if len({UNKNOWN_SENDER, LENGTH_REQUIRED, BODY_TOO_LARGE, TOO_MANY_CONNECTIONS} - framing.CONTROLS) != 4:
    raise RuntimeError("serve: the comparer's own controls are not four strings apart from the frame's")
if len({EVENT_REFUSED, EVENT_VERDICT, EVENT_LISTENING}) != 3:
    raise RuntimeError("serve: two events are one string, so a line cannot say what it records")
if len({OBJECTIVE_HELD, OBJECTIVE_NONE}) != 2:
    raise RuntimeError("serve: the two objectives are one string, so the first line cannot say whether one is held")
if MAX_BODY_BYTES < framing.HEADER_SIZE + framing.MAX_BODY_LENGTH:
    raise RuntimeError("serve: the ceiling refuses a frame whose body is within the frame's maximum")
if _DIGITS.fullmatch(str(MAX_BODY_BYTES)) is None:
    raise RuntimeError("serve: a request declaring the ceiling's own length would be refused as unreadable")

# The ledger file's first field. A file naming any other format does not
# decode, so a later layout is refused by this one rather than misread.
_LEDGER_FORMAT = "crosslink-ledger/1"
_LEDGER_KEYS = frozenset({"format", "senders"})
_SEQUENCE_KEYS = frozenset({"epoch", "count"})


def ledger_path(baseline_path: Path) -> Path:
    """Where the sequence ledgers are kept for the baseline at ``baseline_path``: beside it."""
    return baseline_path.with_name(baseline_path.name + LEDGER_SUFFIX)


@dataclass(frozen=True)
class Outcome:
    """What one request came to: the status answered, the body answered, the line logged."""

    status: int
    response: dict[str, object]
    record: dict[str, object]


def _one_line(text: str) -> str:
    return " ".join(text.split())


def _refused(
    status: int, layer: str, control: str, reason: str, base: dict[str, object]
) -> Outcome:
    response: dict[str, object] = {"layer": layer, "control": control, "reason": reason}
    record: dict[str, object] = {
        **base,
        "event": EVENT_REFUSED,
        "layer": layer,
        "control": control,
        "detail": _one_line(reason),
    }
    return Outcome(status, response, record)


def _answered(verdict: DriftVerdict, base: dict[str, object]) -> Outcome:
    body: dict[str, object] = asdict(verdict)
    return Outcome(200, body, {**base, "event": EVENT_VERDICT, **body})


def _probe_writable(path: Path) -> None:
    # The first step of `_write_atomically`, taken once at start and undone.
    # The check is the operation a verdict would fail at, so whatever refuses
    # that -- ownership, a read-only mount, a full disk -- refuses here too;
    # `os.access` answers for the real uid rather than the effective one, and
    # cannot see a full disk.
    try:
        fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=path.name + ".", suffix=".tmp")
    except OSError as error:
        raise ValueError(
            f"the baseline directory {path.parent} cannot be written by this "
            f"process ({error.strerror}); a comparer that cannot persist its "
            f"baseline and its ledger refuses to start rather than at its first verdict"
        ) from error
    os.close(fd)
    os.unlink(tmp)


def _check_directory(path: Path) -> None:
    # One directory holds the baseline and the ledger, so one check covers both.
    if not path.parent.is_dir():
        raise ValueError(
            f"the baseline directory {path.parent} does not exist; a comparer "
            f"that cannot persist its baseline and its ledger refuses to start "
            f"rather than at its first verdict"
        )
    _probe_writable(path)


class _Undecodable(ValueError):
    """A ledger file's bytes are not a ledger; the reason is what was wrong."""


def _unique_keys(pairs: list[tuple[str, object]]) -> dict[str, object]:
    keys = [key for key, _ in pairs]
    if len(set(keys)) != len(keys):
        raise _Undecodable("an object names one key twice")
    return dict(pairs)


def _sequence_from(name: str, value: object) -> framing.Sequence:
    if not isinstance(value, dict) or set(value) != _SEQUENCE_KEYS:
        raise _Undecodable(f"sender {name!r} is not an object of exactly epoch and count")
    try:
        return framing.Sequence(value["epoch"], value["count"])
    except (TypeError, ValueError) as error:
        raise _Undecodable(f"sender {name!r}: {error}") from error


def _decode_ledger(data: bytes) -> dict[str, framing.Sequence]:
    try:
        document = json.loads(data.decode("utf-8"), object_pairs_hook=_unique_keys)
    except _Undecodable:
        raise
    except (ValueError, RecursionError) as error:
        # ValueError covers a bad encoding, bad JSON, and a number past the
        # interpreter's digit limit; RecursionError a nesting past its depth.
        raise _Undecodable(f"not JSON: {error}") from error
    if not isinstance(document, dict) or set(document) != _LEDGER_KEYS:
        raise _Undecodable("not an object of exactly format and senders")
    if document["format"] != _LEDGER_FORMAT:
        raise _Undecodable(f"format {document['format']!r} is not {_LEDGER_FORMAT!r}")
    senders = document["senders"]
    if not isinstance(senders, dict):
        raise _Undecodable("senders is not an object")
    held: dict[str, framing.Sequence] = {}
    for name, value in senders.items():
        if not _SENDER.fullmatch(name):
            raise _Undecodable(f"sender name {name!r} is not one a path can address")
        held[name] = _sequence_from(name, value)
    return held


def _encode_ledger(held: Mapping[str, framing.Sequence]) -> bytes:
    senders = {
        name: {"epoch": sequence.epoch, "count": sequence.count}
        for name, sequence in held.items()
    }
    document = {"format": _LEDGER_FORMAT, "senders": senders}
    return (json.dumps(document, sort_keys=True, separators=(",", ":")) + "\n").encode("ascii")


def _load_ledger(path: Path) -> dict[str, framing.Sequence]:
    if not path.exists():
        return {}
    try:
        return _decode_ledger(path.read_bytes())
    except _Undecodable as error:
        raise ValueError(
            f"the ledger at {path} does not decode ({error}); delete it to mean "
            f"fresh ledgers, which trust each sender's next frame for ordering"
        ) from error


def _ledger_at(sequence: framing.Sequence | None) -> framing.SequenceLedger:
    ledger = framing.SequenceLedger()
    if sequence is not None:
        ledger.advance(sequence)
    return ledger


def _load_baseline(path: Path) -> Envelope | None:
    if not path.exists():
        return None
    decoded = decode_envelope(path.read_bytes())
    if isinstance(decoded, WireRefusal):
        raise ValueError(
            f"the baseline at {path} does not decode ({decoded.control}: "
            f"{decoded.reason}); delete it to mean a fresh baseline"
        )
    return decoded


def _write_atomically(path: Path, data: bytes) -> None:
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=path.name + ".", suffix=".tmp")
    try:
        with os.fdopen(fd, "wb") as handle:
            handle.write(data)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(tmp, path)
    finally:
        if os.path.exists(tmp):
            os.unlink(tmp)


class Comparer:
    """The state the process holds, and the decision it takes per request.

    Separate from the HTTP shell so that the decision is testable without a
    socket and the shell holds nothing: :meth:`receive` is the whole of it,
    and :meth:`decline` is how the shell reports a request it refused before
    reading a body, so that every request it answers leaves exactly one line.
    A request whose ledger or baseline write fails raises out of
    :meth:`receive` and leaves no line.

    One lock serialises requests. A ledger judges and then advances, and a
    baseline is read and then replaced; two requests from one sender
    interleaving those steps would be the reader-records-first violator the
    frame's own suite refuses.

    ``senders`` names the senders this process answers. Each one's ledger is
    read from :func:`ledger_path` beside ``baseline_path``, and a sender the
    file does not name starts fresh.
    """

    def __init__(
        self,
        senders: Iterable[str],
        baseline_path: Path,
        out: IO[str] | None = None,
    ) -> None:
        if isinstance(senders, str):
            raise TypeError("senders is a collection of names, not one name")
        if isinstance(senders, Mapping):
            # A mapping of names to ledgers would iterate as its names, and the
            # ledgers in it would be dropped without a word.
            raise TypeError(
                "senders is a collection of names; each sender's ledger is read "
                "from the file beside the baseline, not passed in"
            )
        names = frozenset(senders)
        for name in names:
            if not _SENDER.fullmatch(name):
                raise ValueError(f"sender name {name!r} is not one a path can address")
        self._senders = names
        self._baseline_path = baseline_path
        self._ledger_path = ledger_path(baseline_path)
        self._out: IO[str] = out if out is not None else sys.stdout
        self._lock = threading.Lock()
        _check_directory(baseline_path)
        self._previous = _load_baseline(baseline_path)
        # Every entry the file holds, a sender not configured here included:
        # what is written back is this, so nothing on disk is dropped.
        self._held = _load_ledger(self._ledger_path)

    @property
    def previous(self) -> Envelope | None:
        """The standing objective, or ``None`` before the first accepted envelope."""
        return self._previous

    @property
    def senders(self) -> tuple[str, ...]:
        return tuple(sorted(self._senders))

    @property
    def ledger_path(self) -> Path:
        """The file the sequence ledgers are kept in, beside the baseline."""
        return self._ledger_path

    @property
    def ledger(self) -> dict[str, framing.Sequence]:
        """The last sequence consumed from each configured sender that has one."""
        with self._lock:
            return {name: self._held[name] for name in self._senders if name in self._held}

    def receive(self, sender: str, body: bytes) -> Outcome:
        """Judge one request's body for one sender: frame, then envelope, then compare."""
        with self._lock:
            outcome = self._judge(sender, body)
            self._emit(outcome.record)
        return outcome

    def decline(
        self, sender: str | None, status: int, control: str, reason: str, size: int
    ) -> Outcome:
        """A refusal the shell decided before reading a body, logged like any other."""
        base: dict[str, object] = {"sender": sender, "size": size}
        outcome = _refused(status, LAYER_COMPARER, control, reason, base)
        with self._lock:
            self._emit(outcome.record)
        return outcome

    def note(self, event: str, **fields: object) -> None:
        """One line that is neither a verdict nor a refusal: the process saying what it did."""
        with self._lock:
            self._emit({"event": event, **fields})

    def _judge(self, sender: str, body: bytes) -> Outcome:
        base: dict[str, object] = {"sender": sender, "size": len(body)}
        if sender not in self._senders:
            return _refused(
                404, LAYER_COMPARER, UNKNOWN_SENDER,
                "the path names no configured sender", base,
            )
        # Decoded against a copy: the copy's move is kept only once it is on disk.
        frame = framing.decode(body, _ledger_at(self._held.get(sender)))
        if isinstance(frame, framing.FrameRefusal):
            return _refused(400, LAYER_FRAME, frame.control, frame.reason, base)
        self._consume(sender, frame.sequence)
        base.update(epoch=frame.sequence.epoch, count=frame.sequence.count)
        if frame.kind != framing.FINGERPRINT:
            return _refused(
                422, LAYER_COMPARER, framing.UNKNOWN_PAYLOAD_KIND,
                f"payload kind {frame.kind_name!r} is not a kind this comparer serves",
                base,
            )
        envelope = decode_envelope(frame.body)
        if isinstance(envelope, WireRefusal):
            return _refused(422, LAYER_ENVELOPE, envelope.control, envelope.reason, base)
        verdict = observe(self._previous, envelope)
        if isinstance(verdict, WireRefusal):
            return _refused(422, LAYER_COMPARER, verdict.control, verdict.reason, base)
        _write_atomically(self._baseline_path, frame.body)
        self._previous = envelope
        return _answered(verdict, base)

    def _consume(self, sender: str, sequence: framing.Sequence) -> None:
        # Written before the baseline and before anything is answered; held in
        # memory only once the write returned, so a failed write moves nothing.
        held = {**self._held, sender: sequence}
        _write_atomically(self._ledger_path, _encode_ledger(held))
        self._held = held

    def _emit(self, record: dict[str, object]) -> None:
        self._out.write(json.dumps(record, sort_keys=True) + "\n")
        self._out.flush()


class _ClientLeft(ConnectionError):
    """The client reset its connection, or closed it before it was written to.

    A type of its own because the same built-in errors can be the comparer's:
    a ``BrokenPipeError`` is also what writing a line raises once nothing reads
    this process's output.
    """


class _Receiver(io.RawIOBase):
    """What ``http.server`` reads one request through, against one deadline.

    It stands between the socket and the buffer that every read of the
    request goes through, so the deadline holds whatever is being read. The
    drain moves ``deadline`` to its own.
    """

    def __init__(self, connection: socket.socket, raw: io.RawIOBase, timeout: float) -> None:
        super().__init__()
        self._connection = connection
        self._raw = raw
        self._timeout = timeout
        self.deadline = time.monotonic() + timeout

    def readable(self) -> bool:
        return True

    def readinto(self, buffer: Buffer, /) -> int | None:
        wait = self.deadline - time.monotonic()
        if wait <= 0:
            raise TimeoutError("timed out")
        self._connection.settimeout(wait)
        try:
            return self._raw.readinto(buffer)
        except ConnectionError as error:
            raise _ClientLeft from error
        finally:
            # An answer's writes have the whole timeout, not what is left.
            self._connection.settimeout(self._timeout)

    def close(self) -> None:
        try:
            self._raw.close()
        finally:
            super().close()


class _Sender(io.BufferedIOBase):
    """What every answer is written through, the stdlib handler's own refusals included."""

    def __init__(self, connection: socket.socket) -> None:
        super().__init__()
        self._connection = connection

    def writable(self) -> bool:
        return True

    def write(self, data: Buffer, /) -> int:
        try:
            self._connection.sendall(data)
        except ConnectionError as error:
            raise _ClientLeft from error
        return memoryview(data).nbytes


class _Handler(BaseHTTPRequestHandler):
    """The HTTP shell: read one ``POST``, hand its body to the comparer, answer JSON.

    ``make_server`` subclasses this per server and sets the two class
    attributes, so two servers in one process never share a comparer.
    """

    comparer: Comparer
    max_body: int

    # What the response header says about this process: not the interpreter
    # version, and not a product name.
    server_version = "comparer/1"
    sys_version = ""
    # How long a whole request may take to arrive, counted from when its thread
    # takes the connection, and how long each write of the answer may take. It
    # is how long the producer gives the whole answer, `POST_TIMEOUT_SECONDS` in
    # `crosslink.produce`, and the two must match: a stall on the connection is
    # then given up at both ends within that time.
    # `tests/test_copies.py` holds the two equal (#56, ruling 8.2).
    timeout = 30
    # How many connections are handled at once, each with a thread, and how many
    # refused ones may be draining besides. A producer opens one a run and the
    # comparer judges one at a time, so this is far more than its senders need.
    # It is few enough to bound the worst case, every place held by a request
    # whole but for its last byte, at about that many bodies of `MAX_BODY_BYTES`.
    max_connections = 64
    # What bounds the drain after a refusal decided from the head (the module
    # docstring says when it ends). In bytes, the largest body a producer can
    # send: its frame is whole within the ceiling, so this bound never costs a
    # producer its answer. In seconds, far under `timeout`, for which a client
    # that connects and sends nothing holds a thread already.
    drain_bytes: int = MAX_BODY_BYTES
    drain_seconds = 2.0

    def setup(self) -> None:
        super().setup()
        self._receiver = _Receiver(self.connection, self.rfile.detach(), self.timeout)
        self.rfile = io.BufferedReader(self._receiver)
        self.wfile = _Sender(self.connection)

    def handle(self) -> None:
        with suppress(_ClientLeft):
            super().handle()

    def do_POST(self) -> None:
        match = _PATH.fullmatch(self.path)
        if match is None:
            self._decline(None, 404, UNKNOWN_SENDER, "the path is not /<sender>", 0)
            return
        sender = match.group(1)
        declared = self.headers.get("Content-Length")
        if declared is None or _DIGITS.fullmatch(declared) is None:
            self._decline(
                sender, 411, LENGTH_REQUIRED, "Content-Length is missing or not a number", 0
            )
            return
        length = int(declared)
        if length > self.max_body:
            self._decline(
                sender, 413, BODY_TOO_LARGE,
                f"Content-Length {length} is above the ceiling of {self.max_body}", length,
            )
            return
        self._answer(self.comparer.receive(sender, self.rfile.read(length)))

    def _decline(
        self, sender: str | None, status: int, control: str, reason: str, size: int
    ) -> None:
        """Log and answer a refusal decided from the head, then drain the body behind it."""
        self._answer(self.comparer.decline(sender, status, control, reason, size))
        self._drain()

    def _announced(self) -> int:
        """The most bytes of body to drain, by what the head says follows it; 0 for no body."""
        declared = self.headers.get("Content-Length", "0")
        if "Transfer-Encoding" in self.headers or _DIGITS.fullmatch(declared) is None:
            return self.drain_bytes
        return min(int(declared), self.drain_bytes)

    def _drain(self) -> None:
        """Half-close, then read and throw away what the client still sends, within both bounds."""
        left = self._announced()
        self._receiver.deadline = time.monotonic() + self.drain_seconds
        # An `OSError` here is the client's reset, or the deadline. The answer is
        # already sent, so either ends the drain, and neither is a fault for the
        # stdlib server to print a traceback of.
        with suppress(OSError):
            self.connection.shutdown(socket.SHUT_WR)
            while left > 0:
                thrown_away = len(self.rfile.read1(min(left, _DRAIN_CHUNK)))
                left = left - thrown_away if thrown_away else 0

    def _answer(self, outcome: Outcome) -> None:
        body = json.dumps(outcome.response, sort_keys=True).encode("utf-8")
        self.send_response(outcome.status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, fmt: str, *args: object) -> None:
        # The structured line the comparer writes is the log; the access line
        # the stdlib would print beside it is a second, unstructured record of
        # the same request, and one record per request is the point.
        pass


@dataclass
class _Draining:
    """A refused connection, half-closed, and what is left of the two bounds on its drain."""

    connection: socket.socket
    left: int
    deadline: float

    def ended(self) -> bool:
        """Throw away what has arrived, without waiting; whether the drain is at an end."""
        try:
            while self.left > 0 and time.monotonic() < self.deadline:
                thrown_away = len(self.connection.recv(min(self.left, _DRAIN_CHUNK)))
                self.left = self.left - thrown_away if thrown_away else 0
        except BlockingIOError:
            return False
        except OSError:
            return True
        return True


class _Server(ThreadingHTTPServer):
    """A thread to a connection, for at most ``max_connections`` of the handler's at once.

    One more is refused in the loop that accepts connections, which never waits
    for a client (the module docstring says how).
    """

    daemon_threads = True

    def __init__(self, bind: tuple[str, int], handler: type[_Handler]) -> None:
        # Before the bind, since a bind that fails calls `server_close`.
        self._handler = handler
        self._places = threading.BoundedSemaphore(handler.max_connections)
        self._draining: deque[_Draining] = deque()
        super().__init__(bind, handler)

    def process_request(self, request: Any, client_address: Any) -> None:
        if not self._places.acquire(blocking=False):
            self._refuse(request)
            return
        started = False
        try:
            super().process_request(request, client_address)
            started = True
        finally:
            # With no thread, nothing else would give the place back.
            if not started:
                self._places.release()

    def process_request_thread(self, request: Any, client_address: Any) -> None:
        try:
            super().process_request_thread(request, client_address)
        finally:
            self._places.release()

    def _refuse(self, connection: socket.socket) -> None:
        """Log and answer one connection past the limit, and leave it draining."""
        most = self._handler.max_connections
        outcome = self._handler.comparer.decline(
            None, 503, TOO_MANY_CONNECTIONS, f"{most} connections are being handled, which is the most at once", 0
        )
        body = json.dumps(outcome.response, sort_keys=True).encode("utf-8")
        head = (
            f"HTTP/1.0 {outcome.status} Service Unavailable\r\n"
            f"Content-Type: application/json\r\nContent-Length: {len(body)}\r\n\r\n"
        )
        # Nothing was sent on this connection before, so the kernel takes the
        # whole answer at once. An `OSError` is a client that has left already,
        # and the drain finds that out.
        with suppress(OSError):
            connection.setblocking(False)
            connection.send(head.encode("ascii") + body)
            connection.shutdown(socket.SHUT_WR)
        if len(self._draining) == most:
            self._draining.popleft().connection.close()
        deadline = time.monotonic() + self._handler.drain_seconds
        self._draining.append(_Draining(connection, self._handler.drain_bytes, deadline))

    def service_actions(self) -> None:
        """Called by the stdlib's loop each time it goes round: one turn for each drain."""
        super().service_actions()
        for _ in range(len(self._draining)):
            draining = self._draining.popleft()
            if draining.ended():
                draining.connection.close()
            else:
                self._draining.append(draining)

    def server_close(self) -> None:
        super().server_close()
        while self._draining:
            self._draining.popleft().connection.close()


def make_server(
    bind: tuple[str, int], comparer: Comparer, max_body: int = MAX_BODY_BYTES
) -> ThreadingHTTPServer:
    """A server bound to ``bind`` and answering for ``comparer``; not yet serving."""

    class Handler(_Handler):
        pass

    Handler.comparer = comparer
    Handler.max_body = max_body
    return _Server(bind, Handler)


def serve(
    bind: tuple[str, int],
    senders: Iterable[str],
    baseline_path: Path,
    out: IO[str] | None = None,
) -> None:
    """Hold the standing objective at ``baseline_path`` and answer ``senders`` on ``bind``, forever.

    One ledger per sender, read from the file beside the baseline (the module
    docstring says what clears it). The first line written says what the
    process holds, so a restart's ``objective: held`` is the observable that
    it did not re-baseline, and its ``ledgered`` the one that it did not
    forget a sender's sequence.
    """

    comparer = Comparer(senders, baseline_path, out)
    server = make_server(bind, comparer)
    # The host is what was asked for and the port is what was got: a bind on
    # port 0 is answered with the port the kernel chose.
    comparer.note(
        EVENT_LISTENING,
        bind=f"{bind[0]}:{server.server_port}",
        senders=list(comparer.senders),
        baseline=str(baseline_path),
        objective=OBJECTIVE_HELD if comparer.previous is not None else OBJECTIVE_NONE,
        ledger=str(comparer.ledger_path),
        ledgered=sorted(comparer.ledger),
    )
    server.serve_forever()


def _parse_bind(text: str, parser: argparse.ArgumentParser) -> tuple[str, int]:
    host, _, port = text.rpartition(":")
    if not host or _DIGITS.fullmatch(port) is None or int(port) > 65535:
        parser.error(f"--bind wants HOST:PORT, not {text!r}")
    return host, int(port)


def main(
    argv: list[str] | None = None,
    run: Callable[[tuple[str, int], list[str], Path], None] = serve,
) -> int:
    """``python -m crosslink.serve --sender NAME --baseline FILE [--bind HOST:PORT]``."""

    parser = argparse.ArgumentParser(
        prog="python -m crosslink.serve",
        description="The comparer: answer framed fingerprint envelopes with drift verdicts.",
    )
    parser.add_argument(
        "--bind", default=DEFAULT_BIND, metavar="HOST:PORT",
        help=f"the address to listen on (default {DEFAULT_BIND})",
    )
    parser.add_argument(
        "--sender", action="append", required=True, metavar="NAME",
        help="a sender this comparer keeps a ledger for; repeat for several",
    )
    parser.add_argument(
        "--baseline", required=True, type=Path, metavar="FILE",
        help=(
            "where the accepted envelope's bytes are kept across restarts; the "
            f"sequence ledgers are kept beside it, in FILE{LEDGER_SUFFIX}"
        ),
    )
    args = parser.parse_args(argv)
    run(_parse_bind(args.bind, parser), list(args.sender), args.baseline)
    return 0


# What `__all__` holds by construction, checked when the module loads: every
# name it exports is defined here. An explicit `raise`, never `assert`, which
# `python -O` strips; its plant is in `tests/test_load_time_checks.py`.
if [name for name in __all__ if name not in globals()]:
    raise RuntimeError("serve: a name in __all__ is not defined in the module")


if __name__ == "__main__":
    raise SystemExit(main())
