# Copyright 2026 David Anaya
# SPDX-License-Identifier: Apache-2.0
"""The producer as a process: a graph reduced, published, framed and posted to the shipped comparer.

`test_serve.py` proved the comparer against frames the test built by hand.
This file closes the loop: the producer
builds the frame, the store mints its epoch, and the real `crosslink.serve`
answers it over localhost -- a baseline, then a no-drift at the next epoch,
then a drift naming the layer. Around that, the arms the module docstring
states: the tree's carve is applied, the three declaration directories are
read by stem, a dry run opens nothing even where a store is configured, a
refused publication frames nothing and a store that is gone raises, a
comparer that answers anything is an answer and a listener that answers
nothing, or not in HTTP, is `unreachable`, a redirect is the answer and is not
followed, an answer cut off in its body or that cannot be read is a string and
not an exception, an answer too long or too slow in all is one too, and the
request names no software.

The graph is this module's own attributes, loaded by `--load test_produce:...`
exactly as a deployment loads the tree it reduces, so the import path the
producer takes is the real one. The store is `ration.memory.MemoryStore`, the
frame codec and the publish protocol are the real ones from the `[service]`
extra.
"""

from __future__ import annotations

import contextlib
import http.client
import io
import json
import socket
import struct
import sys
import threading
import time
import urllib.error
import urllib.request
from email.message import Message
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest
from ration import frame as framing
from ration import publish
from ration.contract import Record, Unreachable
from ration.memory import MemoryStore
from test_project import _Definition, _Key
from test_serve import a_comparer, lines

from crosslink import decode_envelope, produce
from crosslink.conformance import a_single_key_declaration, a_source_declaration
from crosslink.produce import (
    EVENT_ANSWERED,
    EVENT_REDUCED,
    EVENT_SUPERSEDED,
    EVENT_UNREACHABLE,
    MAX_ANSWER_BYTES,
    USER_AGENT,
    _bounded_answer,
    main,
    post,
    read_declarations,
    resolve,
)
from crosslink.serve import LAYER_COMPARER, UNKNOWN_SENDER, make_server
from crosslink.service import BASELINE, DRIFT, NO_DRIFT

SENDER = "catalyst"
TOPIC = "catalyst-fingerprint"
PUBLISHER = "test-publisher"
DSN = {"RATION_DSN": "postgresql://unused-the-store-is-injected"}

RAW, STAGED, FACT, TENANT = _Key("raw_events"), _Key("stg_events"), _Key("fct_events"), _Key("fct_tenant")

# Four definitions, one of them another project's: one Gold model carries
# `metadata["dbt_project"]`, which is what `carve` below reads.
GRAPH = [
    _Definition([RAW], metadata={RAW: {"layer": "Bronze"}}),
    _Definition([STAGED], deps={STAGED: {RAW}}, metadata={STAGED: {"layer": "Silver"}}),
    _Definition([FACT], deps={FACT: {STAGED}}, metadata={FACT: {"layer": "Gold"}}),
    _Definition(
        [TENANT], deps={TENANT: {STAGED}},
        metadata={TENANT: {"layer": "Gold", "dbt_project": "tenant"}},
    ),
]

# The same graph after a Gold model gained an edge.
DRIFTED = [
    *GRAPH[:2],
    _Definition([FACT], deps={FACT: {STAGED, RAW}}, metadata={FACT: {"layer": "Gold"}}),
    GRAPH[3],
]

NOT_CALLABLE = 3


def carve(definitions):
    """The tree's carve in miniature: drop every definition marked as another project's."""

    return [
        d for d in definitions
        if not any("dbt_project" in (m or {}) for m in d.metadata_by_key.values())
    ]


def argv_for(url: str, *extra: str, load: str = "test_produce:GRAPH", carved: bool = True) -> list[str]:
    argv = ["--load", load, "--name", "catalyst", "--publish-topic", TOPIC,
            "--publisher", PUBLISHER, "--post", url]
    if carved:
        argv += ["--carve", "test_produce:carve"]
    return argv + list(extra)


def run(argv: list[str], store=None, environ=DSN):
    """One invocation: its exit status, its one line, and the DSNs it opened a store for."""

    out, opened = io.StringIO(), []

    def open_store(dsn):
        opened.append(dsn)
        return store

    code = main(argv, environ=environ, open_store=open_store, out=out)
    assert out.getvalue().count("\n") == 1, "a run is exactly one line"
    return code, json.loads(out.getvalue()), opened


def a_closed_port() -> int:
    """A port nothing listens on: bound once, then released."""

    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        return probe.getsockname()[1]


class _Recorder(BaseHTTPRequestHandler):
    """Records what arrived and answers like a comparer's baseline."""

    seen: list

    def do_POST(self) -> None:
        body = self.rfile.read(int(self.headers["Content-Length"]))
        self.seen.append((dict(self.headers), body))
        answer = json.dumps({"kind": BASELINE}).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(answer)))
        self.end_headers()
        self.wfile.write(answer)

    def log_message(self, fmt, *args) -> None:
        pass


@pytest.fixture
def comparer(tmp_path):
    """The shipped comparer on a kernel-chosen port, and its log."""

    held, out = a_comparer(tmp_path)
    server = make_server(("127.0.0.1", 0), held)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        yield f"http://127.0.0.1:{server.server_port}", out
    finally:
        server.shutdown()
        server.server_close()


@pytest.fixture
def recorder():
    seen: list = []

    class Handler(_Recorder):
        pass

    Handler.seen = seen
    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        yield f"http://127.0.0.1:{server.server_port}/{SENDER}", seen
    finally:
        server.shutdown()
        server.server_close()


# What a wrong port answers with: a banner, not a status line.
BANNER = b"SSH-2.0-" + b"x" * 1000 + b"\r\n"


@pytest.fixture
def not_http():
    """A listener that reads a whole request, answers in something other than HTTP, and closes cleanly.

    The whole request is read first so the close is a FIN rather than a reset:
    a reset is an `OSError`, which the producer already caught, and would pass
    this test for the wrong reason.
    """

    listener = socket.socket()
    listener.bind(("127.0.0.1", 0))
    listener.listen(1)

    def answer() -> None:
        conn, _ = listener.accept()
        with conn:
            conn.settimeout(10)
            received = b""
            while b"\r\n\r\n" not in received:
                chunk = conn.recv(65536)
                if not chunk:
                    return
                received += chunk
            head, _, body = received.partition(b"\r\n\r\n")
            length = next(
                int(line.split(b":", 1)[1]) for line in head.split(b"\r\n")
                if line.lower().startswith(b"content-length:")
            )
            while len(body) < length:
                chunk = conn.recv(65536)
                if not chunk:
                    return
                body += chunk
            conn.sendall(BANNER)
            conn.shutdown(socket.SHUT_WR)
            while conn.recv(65536):
                pass

    thread = threading.Thread(target=answer, daemon=True)
    thread.start()
    try:
        yield f"http://127.0.0.1:{listener.getsockname()[1]}/{SENDER}"
    finally:
        listener.close()
        thread.join(timeout=10)


class TestAgainstTheComparer:
    """The loop, closed: producer, store, frame, comparer."""

    def test_a_baseline_then_no_drift_then_drift_naming_the_layer(self, comparer):
        base, log = comparer
        url, store = f"{base}/{SENDER}", MemoryStore()

        code, first, _ = run(argv_for(url), store)
        assert (code, first["event"], first["status"]) == (0, EVENT_ANSWERED, 200)
        assert first["answer"]["kind"] == BASELINE

        code, second, _ = run(argv_for(url), store)
        assert (code, second["answer"]["kind"]) == (0, NO_DRIFT)

        code, third, _ = run(argv_for(url, load="test_produce:DRIFTED"), store)
        assert code == 0, "drift is the comparer's news, not a producer failure"
        assert third["answer"]["kind"] == DRIFT
        assert third["answer"]["changed_layers"] == ["gold"]

        # Each run's epoch is the generation its publication returned, and the
        # comparer ledgered exactly those, each at count zero.
        assert [first["epoch"], second["epoch"], third["epoch"]] == [1, 2, 3]
        verdicts = lines(log)
        assert [(r["epoch"], r["count"]) for r in verdicts] == [(1, 0), (2, 0), (3, 0)]
        assert [r["event"] for r in verdicts] == ["verdict"] * 3

    def test_the_pointer_names_the_payload_digest_and_the_publisher(self, comparer):
        base, _ = comparer
        store = MemoryStore()
        _, line, opened = run(argv_for(f"{base}/{SENDER}"), store)

        standing = publish.current(store, TOPIC)
        assert (standing.artefact, standing.publisher) == (line["payload_digest"], PUBLISHER)
        assert standing.generation == line["epoch"]
        assert opened == [DSN["RATION_DSN"]]

    def test_the_epoch_continues_from_whatever_the_topic_stands_at(self, comparer):
        """A store is not fresh on a deployment's first run; the epoch is its generation, whatever that is."""

        base, log = comparer
        store = MemoryStore()
        for generation in range(4):
            publish.publish(store, TOPIC, f"earlier-{generation}", PUBLISHER, generation=generation)

        _, line, _ = run(argv_for(f"{base}/{SENDER}"), store)
        assert line["epoch"] == 5
        assert lines(log)[0]["epoch"] == 5

    def test_a_refusal_is_an_answer_and_exits_nonzero(self, comparer):
        base, _ = comparer
        code, line, _ = run(argv_for(f"{base}/stranger"), MemoryStore())

        assert (code, line["event"], line["status"]) == (1, EVENT_ANSWERED, 404)
        assert (line["answer"]["layer"], line["answer"]["control"]) == (LAYER_COMPARER, UNKNOWN_SENDER)


class TestWhatCrosses:
    def test_the_frame_is_the_envelope_at_the_start_of_the_publication_epoch(self, recorder):
        url, seen = recorder
        _, line, _ = run(argv_for(url), MemoryStore())

        (_, body), = seen
        frame = framing.decode(body, framing.SequenceLedger())
        assert isinstance(frame, framing.Frame)
        assert frame.kind == framing.FINGERPRINT
        assert frame.sequence == framing.Sequence.start(line["epoch"])
        envelope = decode_envelope(frame.body)
        assert envelope.payload_digest == line["payload_digest"]
        assert len(frame.body) == line["envelope_size"]
        assert (envelope.project_format, envelope.project_name) == ("dagster", "catalyst")

    def test_the_request_names_no_software(self, recorder):
        url, seen = recorder
        run(argv_for(url), MemoryStore())

        (headers, _), = seen
        assert headers["User-Agent"] == USER_AGENT
        assert headers["Content-Type"] == "application/octet-stream"
        assert not any("crosslink" in v.lower() or "python" in v.lower() for v in headers.values())

    def test_the_line_carries_no_model_name(self, recorder):
        url, _ = recorder
        out = io.StringIO()
        main(argv_for(url), environ=DSN, open_store=lambda _: MemoryStore(), out=out)

        assert "fct_events" not in out.getvalue()
        assert "raw_events" not in out.getvalue()
        assert "crosslink" not in out.getvalue()


class TestTheReduction:
    def test_a_dry_run_reduces_and_opens_nothing(self):
        code, line, opened = run(
            argv_for(f"http://127.0.0.1:{a_closed_port()}/{SENDER}", "--dry-run"), environ={}
        )
        assert (code, line["event"], opened) == (0, EVENT_REDUCED, [])
        assert line["models"] == 3
        assert line["layers"] == ["bronze", "gold", "silver"]
        assert "epoch" not in line and "topic" not in line

    def test_a_dry_run_opens_nothing_where_a_store_is_configured(self, recorder):
        """A deployed producer's environment carries `RATION_DSN`, so that is where a dry run is tried."""

        url, seen = recorder
        store = MemoryStore()
        code, line, opened = run(argv_for(url, "--dry-run"), store, environ=DSN)

        assert (code, line["event"], opened, seen) == (0, EVENT_REDUCED, [], [])
        assert publish.current(store, TOPIC) is None

    def test_without_the_carve_the_marked_model_is_reduced_too(self):
        """The carve decides what is reduced: three models with it, four without."""

        url = f"http://127.0.0.1:{a_closed_port()}/{SENDER}"
        _, carved, _ = run(argv_for(url, "--dry-run"), environ={})
        _, uncarved, _ = run(argv_for(url, "--dry-run", carved=False), environ={})

        assert (carved["models"], uncarved["models"]) == (3, 4)
        assert carved["payload_digest"] != uncarved["payload_digest"]

    def test_the_three_directories_are_read_by_stem_and_only_yml(self, tmp_path):
        url = f"http://127.0.0.1:{a_closed_port()}/{SENDER}"
        declared, sources = tmp_path / "declared", tmp_path / "sources"
        declared.mkdir()
        sources.mkdir()
        _, bare, _ = run(argv_for(url, "--dry-run"), environ={})

        # A source is keyed by the model that reads it, which is the filename stem.
        (sources / "fct_events.yml").write_text(a_source_declaration(), encoding="utf-8")
        (sources / "ignored.yaml").write_text("not: read\n", encoding="utf-8")
        _, with_sources, _ = run(
            argv_for(url, "--dry-run", "--sources", str(sources)), environ={}
        )
        assert bare["layers"] == ["bronze", "gold", "silver"]
        assert with_sources["layers"] == ["bronze", "gold", "silver", "sources"]
        # The key is the stem. Nothing on the wire
        # tells a stem from a filename -- a reader the graph does not build is a
        # note, and notes are outside the digest -- so the contract is held here.
        assert read_declarations(sources) == {"fct_events": a_source_declaration()}
        assert read_declarations(None) == {}

        # A declared key moves the snapshot digest and no layer.
        (declared / "fct_events.yml").write_text(
            a_single_key_declaration("fct_events", "event_id"), encoding="utf-8"
        )
        _, with_keys, _ = run(
            argv_for(url, "--dry-run", "--sources", str(sources), "--declared", str(declared)),
            environ={},
        )
        assert with_keys["layers"] == with_sources["layers"]
        assert with_keys["payload_digest"] != with_sources["payload_digest"]

    def test_a_carve_that_is_not_callable_raises(self):
        argv = argv_for("http://127.0.0.1:1/x", "--dry-run", carved=False)
        with pytest.raises(TypeError, match="not a callable"):
            run(argv + ["--carve", "test_produce:NOT_CALLABLE"], environ={})

    def test_resolve_imports_by_path(self):
        assert resolve("test_produce:GRAPH") is GRAPH
        with pytest.raises(ValueError, match="MODULE:NAME"):
            resolve("test_produce.GRAPH")


class TestWhenNothingIsFramed:
    def test_a_publisher_raced_past_is_superseded_and_nothing_is_posted(self, recorder):
        url, seen = recorder

        class Raced(MemoryStore):
            """A second writer lands between this run's reading and its advance."""

            raced = False

            def compare_and_set(self, key, expected_version, record, *, ttl=None):
                if not self.raced:
                    self.raced = True
                    super().compare_and_set(key, expected_version, Record(b"other", "someone-else"))
                return super().compare_and_set(key, expected_version, record, ttl=ttl)

        store = Raced()
        code, line, _ = run(argv_for(url), store)

        assert (code, line["event"], line["read_generation"]) == (1, EVENT_SUPERSEDED, 0)
        assert "epoch" not in line
        assert seen == []
        assert publish.current(store, TOPIC).publisher == "someone-else"

    def test_a_comparer_that_answers_nothing_is_unreachable(self):
        """The publication stands anyway: the pointer is a fact about the
        producer's output, and tomorrow's run is a fresh epoch."""

        store = MemoryStore()
        code, line, _ = run(argv_for(f"http://127.0.0.1:{a_closed_port()}/{SENDER}"), store)

        assert (code, line["event"], line["epoch"]) == (1, EVENT_UNREACHABLE, 1)
        assert line["detail"]
        assert publish.current(store, TOPIC).generation == 1

    def test_a_listener_that_does_not_speak_http_is_unreachable(self, not_http):
        """Something answered, but not the comparer: still the run's one line, not a traceback."""

        store = MemoryStore()
        code, line, _ = run(argv_for(not_http), store)

        assert (code, line["event"], line["epoch"]) == (1, EVENT_UNREACHABLE, 1)
        assert line["detail"].startswith("BadStatusLine")
        assert len(line["detail"]) < len(BANNER), "the listener's text is bounded"
        assert publish.current(store, TOPIC).generation == 1

    def test_a_store_that_is_gone_raises_and_nothing_is_framed(self, recorder):
        """`Unreachable` propagates, as `publish.py` propagates it: no line, no request."""

        url, seen = recorder

        class Gone(MemoryStore):
            def read(self, key):
                raise Unreachable("the store is gone")

        out = io.StringIO()
        with pytest.raises(Unreachable):
            main(argv_for(url), environ=DSN, open_store=lambda _: Gone(), out=out)
        assert (out.getvalue(), seen) == ("", [])


class TestTheCommandLine:
    def test_no_store_refuses_before_the_graph_is_imported(self):
        with pytest.raises(SystemExit) as caught:
            main(argv_for("http://127.0.0.1:1/x", load="no_such_module:anything"),
                 environ={"RATION_DSN": "   "}, open_store=pytest.fail)
        assert caught.value.code == 2

    def test_a_named_directory_that_does_not_exist_is_refused(self, tmp_path):
        with pytest.raises(SystemExit) as caught:
            main(argv_for("http://127.0.0.1:1/x", "--sources", str(tmp_path / "missing")),
                 environ=DSN, open_store=pytest.fail)
        assert caught.value.code == 2

    @pytest.mark.parametrize("flag, value", [
        ("--load", "no_colon"), ("--load", "a:b:c"), ("--carve", "a.b"),
        ("--post", "file:///etc/hosts"), ("--post", "127.0.0.1:8100/x"),
        ("--post", "http://127.0.0.1:81oo/x"), ("--post", "http://127.0.0.1:99999/x"),
        ("--post", "http://127.0.0.1:0/x"),
        ("--name", " "), ("--publisher", ""), ("--publish-topic", ""),
    ])
    def test_a_malformed_argument_is_refused(self, flag, value):
        flags = {"--load": "test_produce:GRAPH", "--name": "catalyst", "--publish-topic": TOPIC,
                 "--publisher": PUBLISHER, "--post": "http://127.0.0.1:1/x", flag: value}
        argv = [part for pair in flags.items() for part in pair]
        with pytest.raises(SystemExit) as caught:
            main(argv, environ=DSN, open_store=pytest.fail)
        assert caught.value.code == 2


class Supply:
    """An answer of ``size`` bytes that counts how many of them were read."""

    def __init__(self, size: int) -> None:
        self.size = size
        self.handed = 0

    def read(self, amt: int = -1, /) -> bytes:
        # A read with no bound, or a negative one, takes the rest, as a
        # stream's does: that is the read the rule refuses.
        left = self.size - self.handed
        given = left if amt < 0 else max(0, min(amt, left))
        self.handed += given
        return b"x" * given

    def readline(self, limit: int = -1, /) -> bytes:
        return self.read(limit)

    def close(self) -> None:
        pass


class SuppliedResponse(Supply):
    """What the opener returns on a success, with a counted ``Supply`` as its body."""

    def __init__(self, status: int, size: int) -> None:
        super().__init__(size)
        self.status = status

    def __enter__(self) -> SuppliedResponse:
        return self

    def __exit__(self, *exc: object) -> None:
        pass


def reads_the_whole_answer(status: int, answer) -> tuple[int, object] | str:
    """A reader that breaks the rule the class below reads: it refuses an
    answer past the maximum, but only after it has buffered all of it."""

    raw = answer.read(1 << 40)
    if len(raw) > MAX_ANSWER_BYTES:
        return f"an answer with status {status} runs past the maximum"
    return status, raw


def refuses_unread_past_the_maximum(reader) -> None:
    """``reader`` refuses an answer three maximums long, having read one byte past one."""

    supply = Supply(3 * MAX_ANSWER_BYTES)
    assert isinstance(reader(200, supply), str)
    assert supply.handed <= MAX_ANSWER_BYTES + 1, f"read {supply.handed} bytes of the answer"


def answering(status: int, body: bytes):
    """A listener on a kernel-chosen port that answers every ``POST`` with ``status`` and ``body``."""

    class Handler(BaseHTTPRequestHandler):
        def do_POST(self) -> None:
            self.rfile.read(int(self.headers["Content-Length"]))
            self.send_response(status)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            try:
                self.wfile.write(body)
            except OSError:
                # The producer closes once it has read one byte past its
                # maximum, so the rest of a long answer may meet a closed socket.
                pass

        def log_message(self, fmt, *args) -> None:
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    server.daemon_threads = True
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server


class TestTheAnswerIsBounded:
    """The producer reads the comparer's answer against a stated maximum,
    ``MAX_ANSWER_BYTES``, on a success and on a refusal alike, and refuses an
    answer past it after reading one byte more.

    This class is the coding standard's rule 3 reader for the producer's read
    of the answer, declared in `power-of-ten.json`:

    Measures: scripts/check_power_of_ten.py, rule 3

    The violator is `reads_the_whole_answer`: a reader whose refusal is right
    and comes too late, after the whole answer. The reading refuses it, so a
    check that only looked for the refusal would not pass for this one.
    """

    def test_the_maximum_is_the_frame_maximum(self):
        assert MAX_ANSWER_BYTES == framing.MAX_BODY_LENGTH

    def test_the_read_refuses_with_one_byte_past_the_maximum_read(self):
        refuses_unread_past_the_maximum(_bounded_answer)

    @pytest.mark.parametrize("status", [200, 413], ids=["a-success", "a-refusal"])
    def test_post_reads_one_byte_past_the_maximum_on_either_branch(self, status, monkeypatch):
        """The two reads `post` itself makes, counted: the response on a
        success, and the `HTTPError` urllib raises for a refusal. A `post`
        that read either answer whole would hand out all three maximums."""

        supply = SuppliedResponse(status, 3 * MAX_ANSWER_BYTES)

        def opened(opener, request, *args, **kwargs):
            if status == 200:
                return supply
            raise urllib.error.HTTPError(request.full_url, status, "refused", Message(), supply)

        monkeypatch.setattr(urllib.request.OpenerDirector, "open", opened)
        answer = post(f"http://127.0.0.1:1/{SENDER}", b"frame")
        assert isinstance(answer, str)
        assert supply.handed <= MAX_ANSWER_BYTES + 1, f"read {supply.handed} bytes of the answer"

    def test_a_reader_that_buffers_the_whole_answer_is_refused_by_this_reading(self):
        with pytest.raises(AssertionError, match="read 3145728 bytes"):
            refuses_unread_past_the_maximum(reads_the_whole_answer)

    def test_an_answer_at_the_maximum_is_read_whole(self):
        supply = Supply(MAX_ANSWER_BYTES)
        status, answer = _bounded_answer(200, supply)
        assert (status, len(answer)) == (200, MAX_ANSWER_BYTES)

    @pytest.mark.parametrize("status", [200, 413], ids=["a-success", "a-refusal"])
    def test_an_answer_past_the_maximum_is_refused_on_either_branch(self, status):
        """200 is read through the response, 413 through the `HTTPError`
        urllib raises for it: the two reads `post` makes."""

        server = answering(status, b"x" * (2 * MAX_ANSWER_BYTES))
        try:
            answer = post(f"http://127.0.0.1:{server.server_port}/{SENDER}", b"frame")
        finally:
            server.shutdown()
            server.server_close()
        assert answer == (
            f"an answer with status {status} runs past the maximum of "
            f"{MAX_ANSWER_BYTES} bytes; refused, and the rest left unread"
        )

    def test_a_run_whose_answer_is_past_the_maximum_ends_unreachable(self):
        server = answering(200, b"x" * (2 * MAX_ANSWER_BYTES))
        try:
            code, line, _ = run(
                argv_for(f"http://127.0.0.1:{server.server_port}/{SENDER}"), MemoryStore()
            )
        finally:
            server.shutdown()
            server.server_close()
        assert (code, line["event"]) == (1, EVENT_UNREACHABLE)
        assert str(MAX_ANSWER_BYTES) in line["detail"]


# How the listener below ends an answer it has sent part of.
RESETS, CLOSES, GOES_SILENT = "resets", "closes", "goes silent"

# The rest of an answer after its status line, 14 bytes into its body.
PART_OF_A_LENGTH = b"Content-Length: 1000\r\n\r\n" + b"x" * 14
ONE_CHUNK_AND_NO_LAST = b"Transfer-Encoding: chunked\r\n\r\ne\r\n" + b"x" * 14 + b"\r\n"


@pytest.fixture
def cut_off(monkeypatch):
    """``post`` answered with a whole head and part of a body, and then cut off.

    The listener ends the answer only once ``urllib`` has the head. On
    Linux what arrived before a reset stays readable, so the listener's own
    order would do. Windows throws it away, and a head lost that way fails
    inside the opener, where `post` always caught it: the wait keeps the
    failure in the body on both, whichever side is faster.
    """

    head_read, posted = threading.Event(), threading.Event()
    unpatched = urllib.request.OpenerDirector.open

    def opened(opener, request, *args, **kwargs):
        try:
            return unpatched(opener, request, *args, **kwargs)
        finally:
            head_read.set()

    monkeypatch.setattr(urllib.request.OpenerDirector, "open", opened)
    listener = socket.create_server(("127.0.0.1", 0))
    listener.settimeout(10)

    def answer(status: int, rest: bytes, ending: str) -> None:
        conn, _ = listener.accept()
        with conn:
            conn.settimeout(10)
            received = b""
            while not received.endswith(b"frame"):
                chunk = conn.recv(65536)
                if not chunk:
                    return
                received += chunk
            conn.sendall(b"HTTP/1.1 %d Status\r\n" % status + rest)
            head_read.wait(10)
            if ending == GOES_SILENT:
                posted.wait(10)
            if ending == RESETS:
                # A linger of zero seconds: the close is a reset, not a FIN.
                linger = struct.pack("hh" if sys.platform == "win32" else "ii", 1, 0)
                conn.setsockopt(socket.SOL_SOCKET, socket.SO_LINGER, linger)

    def post_to_it(status: int, rest: bytes, ending: str, timeout: float = 10) -> tuple[int, object] | str:
        thread = threading.Thread(target=answer, args=(status, rest, ending), daemon=True)
        thread.start()
        url = f"http://127.0.0.1:{listener.getsockname()[1]}/{SENDER}"
        try:
            return post(url, b"frame", timeout=timeout)
        finally:
            posted.set()
            thread.join(timeout=10)

    try:
        yield post_to_it
    finally:
        listener.close()


class TestAnAnswerCutOffInItsBody:
    """`post` returns a string for it, on a refusal as on a success (#91, #94).

    A read of the body fails in two kinds: the socket's own `OSError`, for a
    reset or a silence, and `http.client`'s `HTTPException`, for a chunked
    body that ends before its last chunk. A body that ends before its
    `Content-Length` fails no read of `http.client`'s, so `post` raises the
    same `HTTPException` for it.
    """

    def test_a_reset_in_a_refusal_names_the_status_and_the_reset(self, cut_off):
        answer = cut_off(404, PART_OF_A_LENGTH, RESETS)
        assert isinstance(answer, str)
        assert answer.startswith("an answer with status 404 could not be read whole: [")
        assert "Errno" in answer or "WinError" in answer

    def test_a_reset_in_a_success_is_the_reset_alone(self, cut_off):
        answer = cut_off(200, PART_OF_A_LENGTH, RESETS)
        assert isinstance(answer, str)
        assert answer.startswith(("[Errno", "[WinError"))

    def test_a_silence_in_a_refusal_names_the_status_and_the_timeout(self, cut_off):
        assert cut_off(404, PART_OF_A_LENGTH, GOES_SILENT, timeout=1) == (
            "an answer with status 404 could not be read whole: timed out"
        )

    def test_chunks_that_end_early_in_a_refusal_name_the_status_and_the_failure(self, cut_off):
        assert cut_off(404, ONE_CHUNK_AND_NO_LAST, CLOSES) == (
            "an answer with status 404 could not be read whole: "
            "IncompleteRead: IncompleteRead(14 bytes read)"
        )

    def test_chunks_that_end_early_in_a_success_are_the_failure_alone(self, cut_off):
        assert cut_off(200, ONE_CHUNK_AND_NO_LAST, CLOSES) == "IncompleteRead: IncompleteRead(14 bytes read)"

    def test_a_success_short_of_its_length_is_no_answer(self, cut_off):
        """Found as an `answered` run that exits 0, at `e91d595` (#94)."""

        assert cut_off(200, PART_OF_A_LENGTH, CLOSES) == (
            "IncompleteRead: IncompleteRead(14 bytes read, 986 more expected)"
        )

    def test_a_refusal_short_of_its_length_names_the_status_and_what_is_missing(self, cut_off):
        assert cut_off(404, PART_OF_A_LENGTH, CLOSES) == (
            "an answer with status 404 could not be read whole: "
            "IncompleteRead: IncompleteRead(14 bytes read, 986 more expected)"
        )


# Deeper than `json` reads or writes on any interpreter this package runs on.
TOO_DEEP = 200_000


class TestAnAnswerThatCannotBeRead:
    """One line, and not a traceback, for each way the reading raises that is
    neither the socket's error nor `http.client`'s (found at `e91d595`, #94)."""

    def test_a_chunk_size_that_is_no_size_is_a_string(self, cut_off):
        assert isinstance(cut_off(200, b"Transfer-Encoding: chunked\r\n\r\n-5\r\n", CLOSES), str)

    def test_json_nested_too_deep_to_read_is_a_string(self, cut_off):
        rest = b"Content-Length: %d\r\n\r\n" % TOO_DEEP + b"[" * TOO_DEEP
        answer = cut_off(200, rest, CLOSES)
        assert isinstance(answer, str)
        assert answer.startswith("RecursionError: ")

    def test_a_refusal_whose_chunk_size_is_no_size_names_the_status(self, cut_off):
        answer = cut_off(404, b"Transfer-Encoding: chunked\r\n\r\n-5\r\n", CLOSES)
        assert isinstance(answer, str)
        assert answer.startswith("an answer with status 404 could not be read whole: ")

    def test_a_refusal_nested_too_deep_names_the_status(self, cut_off):
        rest = b"Content-Length: %d\r\n\r\n" % TOO_DEEP + b"[" * TOO_DEEP
        answer = cut_off(404, rest, CLOSES)
        assert isinstance(answer, str)
        assert answer.startswith("an answer with status 404 could not be read whole: RecursionError: ")

    def test_json_nested_too_deep_to_write_ends_the_run_unreachable(self, monkeypatch):
        """`json` reads an answer one level deeper than it writes the line around it."""

        nested: list = []
        for _ in range(TOO_DEEP):
            nested = [nested]
        monkeypatch.setattr(produce, "post", lambda url, frame: (200, nested))
        code, line, _ = run(argv_for(f"http://127.0.0.1:1/{SENDER}"), MemoryStore())
        assert (code, line["event"], line["epoch"]) == (1, EVENT_UNREACHABLE, 1)
        assert line["detail"].startswith("an answer with status 200 could not be written: RecursionError: ")


@pytest.fixture
def redirecting():
    """A listener that redirects a request for ``/SENDER``, answers any other
    with a whole 200, and records the method and the path of both."""

    seen: list = []

    class Handler(BaseHTTPRequestHandler):
        status, location, body = 0, "", b"moved"

        def do_POST(self) -> None:
            self.rfile.read(int(self.headers.get("Content-Length", "0")))
            seen.append((self.command, self.path))
            redirects = self.path == f"/{SENDER}"
            body = self.body if redirects else b"{}"
            self.send_response(self.status if redirects else 200)
            if redirects:
                self.send_header("Location", self.location)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        do_GET = do_POST

        def log_message(self, fmt, *args) -> None:
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    server.daemon_threads = True
    threading.Thread(target=server.serve_forever, daemon=True).start()

    def redirect(status: int, location: str) -> str:
        Handler.status, Handler.location = status, location
        return f"http://127.0.0.1:{server.server_port}/{SENDER}"

    try:
        yield redirect, seen
    finally:
        server.shutdown()
        server.server_close()


class TestARedirectIsTheAnswer:
    """`post` follows none: each comes back as itself, and nothing is sent to
    the address it names (found at `e91d595`, #94).

    `urllib` follows the first three for a `POST` by itself. It refuses the
    other two, but only once it has parsed the `Location`, so theirs is one
    that does not parse.
    """

    @pytest.mark.parametrize("status, location", [
        (301, "/second"), (302, "/second"), (303, "/second"), (307, "http://["), (308, "http://["),
    ], ids=["301", "302", "303", "307", "308"])
    def test_a_redirect_comes_back_with_its_own_status_and_body(self, redirecting, status, location):
        redirect, seen = redirecting
        assert post(redirect(status, location), b"frame") == (status, "moved")
        assert seen == [("POST", f"/{SENDER}")]


# The most of one answer the producer takes from the connection, every byte of
# it counted: twice the body's maximum, as `post`'s docstring says.
RECEIVED_MAX = 2 * MAX_ANSWER_BYTES
RUNS_PAST = (
    f"the answer runs past the maximum of {RECEIVED_MAX} bytes in all, "
    f"headers and chunk framing counted; refused, and the rest left unread"
)

WHOLE = b"HTTP/1.1 200 OK\r\nContent-Length: 2\r\n\r\n{}"
CHUNKED = b"HTTP/1.1 200 OK\r\nTransfer-Encoding: chunked\r\n\r\n"
FILLER = b"X-Filler: " + b"a" * 60000 + b"\r\n"


class SuppliedSocket:
    """A connection that hands over ``sent``, at most ``most`` bytes a receive.

    It counts what it handed over. Its clock moves ``pace`` seconds after each
    receive, so a reader's time is counted without waiting for any, and
    ``latest`` is the latest that any receive was allowed to end.
    """

    def __init__(self, sent: bytes, most: int = 1 << 40, pace: float = 0.0, timeout: float = 1.0) -> None:
        self.sent, self.most, self.pace, self.timeout = sent, most, pace, timeout
        self.handed, self.clock, self.latest = 0, 0.0, 0.0

    def gettimeout(self) -> float:
        return self.timeout

    def settimeout(self, timeout: float) -> None:
        if timeout < 0:
            raise ValueError("Timeout value out of range")
        self.timeout = timeout

    def makefile(self, mode: str) -> io.BufferedReader:
        return io.BufferedReader(SuppliedReceives(self))


class SuppliedReceives(io.RawIOBase):
    """The raw end of a ``SuppliedSocket``, as ``socket.SocketIO`` is a socket's."""

    def __init__(self, supply: SuppliedSocket) -> None:
        super().__init__()
        self.supply = supply

    def readable(self) -> bool:
        return True

    def readinto(self, buffer) -> int:
        supply = self.supply
        supply.latest = max(supply.latest, supply.clock + supply.timeout)
        part = supply.sent[supply.handed:supply.handed + min(len(buffer), supply.most)]
        buffer[:len(part)] = part
        supply.handed += len(part)
        supply.clock += supply.pace
        return len(part)


class ReadsWithoutLimits(http.client.HTTPResponse):
    """A reader that breaks the rules the class below reads: ``http.client``'s
    own, which counts nothing and holds each wait, and no more, to the timeout."""


def stops_at_the_maximum(response_class) -> None:
    """``response_class`` takes no more than one byte past the maximum from the
    connection, for a chunk whose size reads as no bound at all."""

    supply = SuppliedSocket(CHUNKED + b"-1\r\n" + b"x" * (2 * RECEIVED_MAX))
    response = response_class(supply)
    response.begin()
    with contextlib.suppress(OSError, http.client.HTTPException):
        response.read(MAX_ANSWER_BYTES + 1)
    assert supply.handed <= RECEIVED_MAX + 1, f"took {supply.handed} bytes from the connection"


def stops_at_the_deadline(response_class, monkeypatch) -> None:
    """``response_class`` gives up on an answer once the socket's timeout has
    passed over all of it, where no receive waited at all."""

    supply = SuppliedSocket(WHOLE, most=1, pace=0.4)
    monkeypatch.setattr(time, "monotonic", lambda: supply.clock)
    response = response_class(supply)
    with contextlib.suppress(TimeoutError):
        response.begin()
    assert supply.clock <= 1.0 + supply.pace, f"still reading after {supply.clock:.1f} seconds"
    assert supply.latest <= 1.0 + 1e-6, f"a receive was given until {supply.latest:.1f} seconds"


@pytest.fixture
def streaming():
    """``post`` answered with ``first``, then ``repeated`` until twice the
    maximum has been sent, then ``last``: whole and well formed, but for its length."""

    listener = socket.create_server(("127.0.0.1", 0))
    listener.settimeout(10)

    def answer(first: bytes, repeated: bytes, last: bytes) -> None:
        conn, _ = listener.accept()
        with conn, contextlib.suppress(OSError):
            conn.settimeout(10)
            received = b""
            # A `CONNECT` ends with its headers, and a `POST` with its body.
            while not received.endswith(b"frame") and not received.startswith(b"CONNECT"):
                received += conn.recv(65536)
            conn.sendall(first)
            for _ in range(2 * RECEIVED_MAX // len(repeated) if repeated else 0):
                conn.sendall(repeated)
            conn.sendall(last)

    @contextlib.contextmanager
    def answered_with(first: bytes, repeated: bytes, last: bytes):
        thread = threading.Thread(target=answer, args=(first, repeated, last), daemon=True)
        thread.start()
        try:
            yield f"127.0.0.1:{listener.getsockname()[1]}"
        finally:
            thread.join(timeout=10)

    try:
        yield answered_with
    finally:
        listener.close()


class TestTheWholeAnswerIsLimited:
    """Every byte the producer takes from the connection counts toward one
    maximum, whatever `http.client` reads it as, and one deadline holds over
    the whole answer and not over each wait.

    This class is the coding standard's rule 3 reader for what the producer
    receives of an answer, declared in `power-of-ten.json`:

    Measures: scripts/check_power_of_ten.py, rule 3

    The violator is `ReadsWithoutLimits`, which is `http.client`'s own reader:
    both readings refuse it.
    """

    @pytest.mark.parametrize("first, repeated, last", [
        (b"", b"HTTP/1.1 100 Continue\r\n" + FILLER + b"\r\n", WHOLE),
        (b"HTTP/1.1 200 OK\r\n", FILLER, b"Content-Length: 2\r\n\r\n{}"),
        (CHUNKED, b"1;" + b"a" * 60000 + b"\r\n \r\n", b"2\r\n{}\r\n0\r\n\r\n"),
        (CHUNKED + b"2\r\n{}\r\n0\r\n", FILLER, b"\r\n"),
        (CHUNKED + b"-1\r\n", b"x" * 60000, b""),
    ], ids=["continues", "headers", "chunk-extensions", "trailers", "a-chunk-size-of-minus-one"])
    def test_an_answer_past_the_maximum_in_all_is_refused(self, streaming, first, repeated, last):
        with streaming(first, repeated, last) as address:
            assert post(f"http://{address}/{SENDER}", b"frame", timeout=10) == RUNS_PAST

    def test_a_proxys_answer_to_a_connect_is_held_to_it_too(self, streaming, monkeypatch):
        monkeypatch.delenv("no_proxy", raising=False)
        monkeypatch.delenv("NO_PROXY", raising=False)
        with streaming(b"HTTP/1.1 200 OK\r\n", FILLER, b"\r\n") as address:
            monkeypatch.setenv("https_proxy", f"http://{address}")
            answer = post(f"https://comparer.test/{SENDER}", b"frame", timeout=10)
        assert answer == f"<urlopen error {RUNS_PAST}>"

    def test_a_body_at_its_maximum_in_chunks_of_six_bytes_is_read_whole(self, streaming):
        chunks, rest = divmod(MAX_ANSWER_BYTES, 6)
        body = b"6\r\nxxxxxx\r\n" * chunks + b"%x\r\n" % rest + b"x" * rest + b"\r\n0\r\n\r\n"
        with streaming(CHUNKED, b"", body) as address:
            answer = post(f"http://{address}/{SENDER}", b"frame", timeout=10)
        assert answer == (200, "x" * MAX_ANSWER_BYTES)

    def test_an_answer_that_never_stops_arriving_ends_at_the_timeout(self):
        """The listener sends a byte every 0.05 s and ends the answer only once
        `post` has returned, so no wait is long and nothing but the deadline
        can end the reading. A `post` with none is let go after 10 s, with a
        whole answer."""

        posted = threading.Event()
        listener = socket.create_server(("127.0.0.1", 0))
        listener.settimeout(10)

        def answer() -> None:
            conn, _ = listener.accept()
            with conn, contextlib.suppress(OSError):
                conn.settimeout(10)
                received = b""
                while not received.endswith(b"frame"):
                    received += conn.recv(65536)
                conn.sendall(b"HTTP/1.1 200 OK\r\nX-Filler: ")
                for _ in range(200):
                    conn.sendall(b"a")
                    if posted.wait(0.05):
                        return
                conn.sendall(b"\r\nContent-Length: 2\r\n\r\n{}")

        thread = threading.Thread(target=answer, daemon=True)
        thread.start()
        try:
            url = f"http://127.0.0.1:{listener.getsockname()[1]}/{SENDER}"
            assert post(url, b"frame", timeout=0.5) == "timed out"
        finally:
            posted.set()
            thread.join(timeout=10)
            listener.close()

    def test_the_reader_stops_at_the_maximum(self):
        stops_at_the_maximum(produce._LimitedResponse)

    def test_the_reader_stops_at_a_deadline_that_passes_between_two_receives(self, monkeypatch):
        stops_at_the_deadline(produce._LimitedResponse, monkeypatch)

    def test_a_reader_with_no_maximum_is_refused_by_this_reading(self):
        with pytest.raises(AssertionError, match=r"took \d+ bytes from the connection"):
            stops_at_the_maximum(ReadsWithoutLimits)

    def test_a_reader_with_no_deadline_is_refused_by_this_reading(self, monkeypatch):
        with pytest.raises(AssertionError, match="still reading after"):
            stops_at_the_deadline(ReadsWithoutLimits, monkeypatch)

    def test_a_read_answer_leaves_the_connection_its_whole_timeout(self, monkeypatch):
        """A proxy's answer to a `CONNECT` is followed on the same socket by a
        handshake, a request and the comparer's answer, each with a timeout of its own."""

        supply = SuppliedSocket(WHOLE, most=20, pace=0.4)
        monkeypatch.setattr(time, "monotonic", lambda: supply.clock)
        produce._LimitedResponse(supply).begin()
        assert supply.timeout == 1.0


class TestEdgeCasesOfTheWholeAnswersLimits:
    """Run on the branch and not merged."""

    @pytest.mark.parametrize("status", [404, 302])
    def test_a_refusal_and_a_redirect_past_the_maximum_name_their_status(self, streaming, status):
        head = b"HTTP/1.1 %d Status\r\nLocation: /second\r\nTransfer-Encoding: chunked\r\n\r\n" % status
        with streaming(head + b"2\r\n{}\r\n0\r\n", FILLER, b"\r\n") as address:
            answer = post(f"http://{address}/{SENDER}", b"frame", timeout=10)
        assert answer == f"an answer with status {status} could not be read whole: {RUNS_PAST}"

    @pytest.mark.parametrize("extra, taken", [(0, True), (1, False)], ids=["at", "one-past"])
    def test_the_maximum_in_all_is_inclusive(self, streaming, extra, taken):
        tail = b"\r\nContent-Length: 2\r\n\r\n{}"
        # Header lines of 60,000 bytes, then one that fills what is left.
        head = b"HTTP/1.1 200 OK\r\n" + FILLER * 34
        filler = b"X-Rest: "
        rest = filler + b"a" * (RECEIVED_MAX + extra - len(head) - len(filler) - len(tail))
        assert len(rest) < 65536
        with streaming(head + rest + tail, b"", b"") as address:
            answer = post(f"http://{address}/{SENDER}", b"frame", timeout=10)
        assert answer == ((200, {}) if taken else RUNS_PAST)

    def test_a_body_at_its_maximum_by_length_is_read_whole(self, streaming):
        head = b"HTTP/1.1 200 OK\r\nContent-Length: %d\r\n\r\n" % MAX_ANSWER_BYTES
        with streaming(head, b"", b"x" * MAX_ANSWER_BYTES) as address:
            answer = post(f"http://{address}/{SENDER}", b"frame", timeout=10)
        assert answer == (200, "x" * MAX_ANSWER_BYTES)

    def test_a_body_at_its_maximum_in_chunks_of_five_bytes_is_refused(self, streaming):
        body = b"5\r\nxxxxx\r\n" * (MAX_ANSWER_BYTES // 5) + b"1\r\nx\r\n0\r\n\r\n"
        with streaming(CHUNKED, b"", body) as address:
            assert post(f"http://{address}/{SENDER}", b"frame", timeout=10) == RUNS_PAST

    def test_no_timeout_is_no_deadline_and_the_maximum_holds(self, streaming):
        with streaming(WHOLE, b"", b"") as address:
            assert post(f"http://{address}/{SENDER}", b"frame", timeout=None) == (200, {})
        with streaming(CHUNKED + b"-1\r\n", b"x" * 60000, b"") as address:
            assert post(f"http://{address}/{SENDER}", b"frame", timeout=None) == RUNS_PAST

    def test_a_run_past_the_maximum_in_all_ends_unreachable(self, streaming, monkeypatch):
        monkeypatch.setattr(framing, "encode", lambda *args: b"frame")
        with streaming(CHUNKED + b"-1\r\n", b"x" * 60000, b"") as address:
            code, line, _ = run(argv_for(f"http://{address}/{SENDER}"), MemoryStore())
        assert (code, line["event"], line["detail"]) == (1, EVENT_UNREACHABLE, RUNS_PAST)
