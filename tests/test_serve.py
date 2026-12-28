# Copyright 2026 David Anaya
# SPDX-License-Identifier: Apache-2.0
"""The comparer as a process: the traversal re-run through the shipped shell, and every seam it adds.

`test_service.py` proved the drift-watch shape with a harness-only HTTP shell.
This file proves the shipped one, `crosslink.serve`: the same envelope crosses
the same localhost hop, now inside a frame, and the verdict comes back naming
the layer. Around that, the arms `crosslink.serve`'s docstring states:
a corrupted frame answers `crc-mismatch` and a corrupted payload
`digest-mismatch` as two different log fields; a replayed frame is refused
before the envelope is looked at; the
baseline is bytes on disk, and a comparer rebuilt from them answers
`no-drift`, not `baseline`. The sequence ledgers are on disk beside it, so a
replay against a restarted comparer is refused, a frame above the ledgered
sequence is accepted, and removing the ledger file is what clears it - in
process, and once more through a real restart of `python -m crosslink.serve`.

Fixtures ride in from test_wire, test_delta and test_service. The frame codec
is the real one, from the `[service]` extra -- a stand-in would prove the
order of this module's own calls and nothing about the codec the process runs.
"""

from __future__ import annotations

import io
import json
import os
import queue
import re
import socket
import struct
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request
from contextlib import ExitStack, suppress
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest
from ration import frame as framing
from test_delta import a_snapshot
from test_service import a_drifted_snapshot
from test_wire import an_envelope

from crosslink import encode_envelope, serve
from crosslink.produce import post as produce_post
from crosslink.serve import (
    BODY_TOO_LARGE,
    LAYER_COMPARER,
    LAYER_ENVELOPE,
    LAYER_FRAME,
    LENGTH_REQUIRED,
    MAX_BODY_BYTES,
    UNKNOWN_SENDER,
    Comparer,
    _Handler,
    ledger_path,
    main,
    make_server,
)
from crosslink.service import BASELINE, DRIFT, IDENTITY_MISMATCH, NO_DRIFT
from crosslink.wire import DIGEST_MISMATCH, MALFORMED_ENVELOPE

SENDER = "catalyst"


def framed(body: bytes, epoch: int = 1, count: int = 0, kind: int = framing.FINGERPRINT) -> bytes:
    return framing.encode(kind, framing.Sequence(epoch, count), body)


def a_frame(snapshot=None, *, epoch: int = 1, count: int = 0) -> bytes:
    return framed(encode_envelope(an_envelope(snapshot)), epoch, count)


def flipped_last_byte(data: bytes) -> bytes:
    return data[:-1] + bytes([data[-1] ^ 0x01])


def with_wrong_digest(envelope_bytes: bytes) -> bytes:
    """The envelope re-encoded exactly as the codec would, with its digest replaced."""

    obj = json.loads(envelope_bytes)
    obj["payload_digest"] = "0" * len(obj["payload_digest"])
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()


def a_comparer(tmp_path: Path, senders=(SENDER,)) -> tuple[Comparer, io.StringIO]:
    out = io.StringIO()
    return Comparer(senders, tmp_path / "baseline.json", out), out


def lines(out: io.StringIO) -> list[dict]:
    return [json.loads(line) for line in out.getvalue().splitlines()]


def ledger_file(tmp_path: Path) -> Path:
    return tmp_path / "baseline.json.ledger"


def refusal(outcome) -> tuple:
    return outcome.status, outcome.response["layer"], outcome.response["control"]


def post(url: str, data: bytes) -> tuple[int, dict]:
    request = urllib.request.Request(url, data=data, method="POST")
    try:
        with urllib.request.urlopen(request, timeout=30) as response:
            return response.status, json.loads(response.read())
    except urllib.error.HTTPError as error:
        return error.code, json.loads(error.read())


class TestReceive:
    def test_the_first_envelope_is_a_baseline_and_the_next_names_the_layer(self, tmp_path):
        comparer, out = a_comparer(tmp_path)

        first = comparer.receive(SENDER, a_frame(epoch=1, count=0))
        assert (first.status, first.response["kind"]) == (200, BASELINE)

        second = comparer.receive(SENDER, a_frame(a_drifted_snapshot(), epoch=1, count=1))
        assert second.status == 200
        assert second.response["kind"] == DRIFT
        assert second.response["changed_layers"] == ("gold",)
        assert second.response["digest_changed"] is True

        records = lines(out)
        assert [r["event"] for r in records] == ["verdict", "verdict"]
        assert records[1]["kind"] == DRIFT
        assert (records[1]["epoch"], records[1]["count"]) == (1, 1)

    def test_an_unknown_sender_is_refused_before_the_frame_is_read(self, tmp_path):
        """The set of senders is the caller's; a stranger cannot allocate a
        ledger by inventing a name, and the frame is never decoded for one."""

        comparer, out = a_comparer(tmp_path)
        outcome = comparer.receive("stranger", b"\x00 not even a frame")
        assert outcome.status == 404
        assert outcome.response == {
            "layer": LAYER_COMPARER,
            "control": UNKNOWN_SENDER,
            "reason": "the path names no configured sender",
        }
        assert comparer.senders == (SENDER,)
        assert lines(out)[0]["control"] == UNKNOWN_SENDER

    def test_a_sender_name_a_path_cannot_address_is_refused_at_construction(self, tmp_path):
        with pytest.raises(ValueError, match="not one a path can address"):
            Comparer(["Not/A/Segment"], tmp_path / "b.json")

    def test_crc_and_digest_refusals_differ_in_layer_and_in_control(self, tmp_path):
        """The failure this guards against: a CRC failure and a digest
        mismatch landing as one signal in the log record. Two arms, two
        fields."""

        comparer, out = a_comparer(tmp_path)

        corrupted_frame = flipped_last_byte(a_frame(epoch=1, count=0))
        crc = comparer.receive(SENDER, corrupted_frame)
        assert crc.status == 400
        assert (crc.response["layer"], crc.response["control"]) == (LAYER_FRAME, framing.CRC_MISMATCH)

        corrupted_payload = framed(with_wrong_digest(encode_envelope(an_envelope())), 1, 0)
        digest = comparer.receive(SENDER, corrupted_payload)
        assert digest.status == 422
        assert (digest.response["layer"], digest.response["control"]) == (LAYER_ENVELOPE, DIGEST_MISMATCH)

        first, second = lines(out)
        assert (first["layer"], first["control"]) == (LAYER_FRAME, framing.CRC_MISMATCH)
        assert (second["layer"], second["control"]) == (LAYER_ENVELOPE, DIGEST_MISMATCH)
        assert first["layer"] != second["layer"]
        assert first["control"] != second["control"]
        assert comparer.previous is None

    def test_a_replayed_frame_is_refused_before_the_envelope_is_looked_at(self, tmp_path):
        """The order is the contract: a frame at a sequence the ledger has
        moved past carries garbage, and the refusal is the frame's, never
        `malformed-envelope`."""

        comparer, out = a_comparer(tmp_path)
        assert comparer.receive(SENDER, a_frame(epoch=2, count=0)).status == 200

        replayed = comparer.receive(SENDER, framed(b"\x00 not an envelope", epoch=1, count=0))
        assert replayed.status == 400
        assert replayed.response["layer"] == LAYER_FRAME
        assert replayed.response["control"] == framing.SEQUENCE_REPLAYED
        assert replayed.response["control"] != MALFORMED_ENVELOPE

        duplicate = comparer.receive(SENDER, a_frame(epoch=2, count=0))
        assert duplicate.response["control"] == framing.SEQUENCE_DUPLICATE
        assert [r["event"] for r in lines(out)] == ["verdict", "refused", "refused"]

    def test_a_refused_frame_does_not_consume_its_sequence(self, tmp_path):
        """A sender whose frame was corrupted in transit retries at the SAME
        sequence and is accepted; the ledger moved only on acceptance."""

        comparer, _ = a_comparer(tmp_path)
        assert comparer.receive(SENDER, a_frame(epoch=1, count=0)).status == 200
        assert comparer.receive(SENDER, flipped_last_byte(a_frame(epoch=1, count=1))).status == 400
        retried = comparer.receive(SENDER, a_frame(epoch=1, count=1))
        assert (retried.status, retried.response["kind"]) == (200, NO_DRIFT)

    def test_a_registered_kind_this_comparer_does_not_serve_is_refused_and_consumes_its_sequence(self, tmp_path):
        """The one refusal that moves state, as the module docstring states:
        the frame passed, so the frame's rule applies."""

        comparer, out = a_comparer(tmp_path)
        explore = comparer.receive(
            SENDER, framed(encode_envelope(an_envelope()), 1, 0, kind=framing.EXPLORE_QUERY)
        )
        assert explore.status == 422
        assert (explore.response["layer"], explore.response["control"]) == (
            LAYER_COMPARER, framing.UNKNOWN_PAYLOAD_KIND,
        )
        assert comparer.previous is None
        # Consumed: the same count again is now a duplicate, the next count is accepted.
        assert comparer.receive(SENDER, a_frame(epoch=1, count=0)).response["control"] == framing.SEQUENCE_DUPLICATE
        assert comparer.receive(SENDER, a_frame(epoch=1, count=1)).status == 200
        assert lines(out)[0]["layer"] == LAYER_COMPARER

    def test_a_different_project_is_refused_and_the_baseline_stands(self, tmp_path):
        comparer, _ = a_comparer(tmp_path)
        assert comparer.receive(SENDER, a_frame(epoch=1, count=0)).status == 200
        held = (tmp_path / "baseline.json").read_bytes()

        other = comparer.receive(SENDER, a_frame(a_snapshot(name="elsewhere"), epoch=1, count=1))
        assert other.status == 422
        assert (other.response["layer"], other.response["control"]) == (LAYER_COMPARER, IDENTITY_MISMATCH)
        assert (tmp_path / "baseline.json").read_bytes() == held
        assert comparer.previous.project_name != "elsewhere"

    def test_the_accepted_bytes_are_the_baseline_on_disk_and_survive_a_restart(self, tmp_path):
        """The restart observable, in-process: a comparer rebuilt from
        the file answers `no-drift`, never `baseline`."""

        comparer, _ = a_comparer(tmp_path)
        envelope_bytes = encode_envelope(an_envelope())
        assert comparer.receive(SENDER, framed(envelope_bytes, 1, 0)).response["kind"] == BASELINE
        assert (tmp_path / "baseline.json").read_bytes() == envelope_bytes
        assert not list(tmp_path.glob("*.tmp"))

        restarted, out = a_comparer(tmp_path)
        assert restarted.previous == an_envelope()
        after = restarted.receive(SENDER, framed(envelope_bytes, 7, 0))
        assert (after.status, after.response["kind"]) == (200, NO_DRIFT)
        assert lines(out)[0]["previous_emitted_at"] == an_envelope().emitted_at

    def test_a_baseline_that_does_not_decode_refuses_to_start(self, tmp_path):
        """A silent re-baseline is the failure persisting the file exists to
        prevent, so the comparer raises rather than starts."""

        (tmp_path / "baseline.json").write_bytes(b"\x00 not an envelope")
        with pytest.raises(ValueError, match="does not decode"):
            a_comparer(tmp_path)

    def test_a_baseline_directory_that_does_not_exist_refuses_to_start(self, tmp_path):
        with pytest.raises(ValueError, match="does not exist"):
            Comparer([SENDER], tmp_path / "missing" / "b.json")

    @pytest.mark.skipif(
        sys.platform == "win32" or os.geteuid() == 0,
        reason=(
            "a read-only directory does not refuse file creation here: Windows "
            "ignores the mode on a directory, and root bypasses it"
        ),
    )
    def test_a_baseline_directory_it_cannot_write_refuses_to_start(self, tmp_path):
        """Without this refusal a comparer under a directory it cannot
        write starts and prints `listening`, and its first verdict fails at
        the write, after its sender has published."""

        locked = tmp_path / "locked"
        locked.mkdir()
        locked.chmod(0o500)
        try:
            with pytest.raises(ValueError, match=re.escape(f"{locked} cannot be written")):
                Comparer([SENDER], locked / "b.json")
        finally:
            locked.chmod(0o700)
        assert list(locked.iterdir()) == []

    def test_the_start_probe_leaves_nothing_behind(self, tmp_path):
        a_comparer(tmp_path)
        assert list(tmp_path.iterdir()) == []

    def test_every_request_is_one_json_line_and_the_body_is_never_in_it(self, tmp_path):
        comparer, out = a_comparer(tmp_path)
        comparer.receive(SENDER, a_frame(epoch=1, count=0))
        comparer.receive(SENDER, flipped_last_byte(a_frame(epoch=1, count=1)))
        comparer.receive("stranger", a_frame())

        raw = out.getvalue()
        assert raw.count("\n") == 3
        records = lines(out)
        assert [r["event"] for r in records] == ["verdict", "refused", "refused"]
        assert all("sender" in r and "size" in r for r in records)
        # A model name from the envelope is the body's content; it stays out.
        assert "fact_orders" not in raw
        assert "payload_digest" not in raw


class TestTheLedgerOnDisk:
    """The sequence ledgers beside the baseline: issue 21's three behaviours, and the file's care.

    A restart is a comparer rebuilt from the same directory, as the baseline's
    own restart case above builds it; `TestARealRestart` repeats the first
    behaviour through the shipped entry point.
    """

    def test_the_ledger_is_written_beside_the_baseline_on_acceptance(self, tmp_path):
        comparer, _ = a_comparer(tmp_path)
        assert comparer.ledger_path == ledger_path(tmp_path / "baseline.json") == ledger_file(tmp_path)
        assert not ledger_file(tmp_path).exists()

        assert comparer.receive(SENDER, a_frame(epoch=1, count=0)).status == 200
        assert ledger_file(tmp_path).read_bytes() == (
            b'{"format":"crosslink-ledger/1","senders":{"catalyst":{"count":0,"epoch":1}}}\n'
        )
        assert comparer.ledger == {SENDER: framing.Sequence(1, 0)}
        assert not list(tmp_path.glob("*.tmp"))

    def test_after_a_restart_a_frame_at_or_below_the_ledgered_sequence_is_refused(self, tmp_path):
        """The replay a fresh ledger would have trusted. Below the ledgered
        sequence, in its epoch or an earlier one, is `sequence-replayed`;
        exactly at it is the codec's `sequence-duplicate`. Both are the frame
        layer's, and neither moves the ledger."""

        comparer, _ = a_comparer(tmp_path)
        assert comparer.receive(SENDER, a_frame(epoch=3, count=0)).status == 200
        assert comparer.receive(SENDER, a_frame(epoch=3, count=1)).status == 200

        restarted, out = a_comparer(tmp_path)
        assert restarted.ledger == {SENDER: framing.Sequence(3, 1)}
        held = ledger_file(tmp_path).read_bytes()
        for epoch, count in ((3, 0), (2, 0), (1, 7)):
            below = restarted.receive(SENDER, a_frame(epoch=epoch, count=count))
            assert refusal(below) == (400, LAYER_FRAME, framing.SEQUENCE_REPLAYED), (epoch, count)
        at = restarted.receive(SENDER, a_frame(epoch=3, count=1))
        assert refusal(at) == (400, LAYER_FRAME, framing.SEQUENCE_DUPLICATE)

        assert restarted.ledger == {SENDER: framing.Sequence(3, 1)}
        assert ledger_file(tmp_path).read_bytes() == held
        assert [r["event"] for r in lines(out)] == ["refused"] * 4

    def test_after_a_restart_a_frame_above_the_ledgered_sequence_is_accepted(self, tmp_path):
        comparer, _ = a_comparer(tmp_path)
        assert comparer.receive(SENDER, a_frame(epoch=3, count=0)).status == 200

        restarted, _ = a_comparer(tmp_path)
        following = restarted.receive(SENDER, a_frame(epoch=3, count=1))
        assert (following.status, following.response["kind"]) == (200, NO_DRIFT)

        again, _ = a_comparer(tmp_path)
        assert again.ledger == {SENDER: framing.Sequence(3, 1)}
        next_epoch = again.receive(SENDER, a_frame(epoch=4, count=0))
        assert (next_epoch.status, next_epoch.response["kind"]) == (200, NO_DRIFT)
        assert a_comparer(tmp_path)[0].ledger == {SENDER: framing.Sequence(4, 0)}

    def test_with_the_ledger_file_removed_the_first_frame_is_accepted(self, tmp_path):
        """The epoch hazard's remedy, both arms on one input: a store that
        lost its data frames below the ledger and is refused, a restart alone
        clears nothing, and the same frame after the file is removed is
        accepted against the baseline that stood."""

        comparer, _ = a_comparer(tmp_path)
        assert comparer.receive(SENDER, a_frame(epoch=5, count=0)).status == 200
        lost_store = a_frame(epoch=1, count=0)

        restarted, _ = a_comparer(tmp_path)
        assert refusal(restarted.receive(SENDER, lost_store)) == (400, LAYER_FRAME, framing.SEQUENCE_REPLAYED)
        again, _ = a_comparer(tmp_path)
        assert refusal(again.receive(SENDER, lost_store)) == (400, LAYER_FRAME, framing.SEQUENCE_REPLAYED)

        ledger_file(tmp_path).unlink()
        cleared, _ = a_comparer(tmp_path)
        assert cleared.ledger == {}
        assert cleared.previous == an_envelope()
        accepted = cleared.receive(SENDER, lost_store)
        assert (accepted.status, accepted.response["kind"]) == (200, NO_DRIFT)
        assert a_comparer(tmp_path)[0].ledger == {SENDER: framing.Sequence(1, 0)}

    @pytest.mark.parametrize(
        "data",
        [
            pytest.param(b"\x00 not json", id="not-json"),
            pytest.param(b"\xff\xfe{}", id="not-utf-8"),
            pytest.param(b"[" * 100_000, id="nested-past-the-depth-limit"),
            pytest.param(
                b'{"format":"crosslink-ledger/1","senders":{"catalyst":{"epoch":'
                + b"9" * 5000 + b',"count":0}}}',
                id="number-past-the-digit-limit",
            ),
            pytest.param(b"[]", id="not-an-object"),
            pytest.param(b'{"format":"crosslink-ledger/1"}', id="no-senders"),
            pytest.param(b'{"format":"crosslink-ledger/1","senders":{},"extra":1}', id="extra-key"),
            pytest.param(b'{"format":"crosslink-ledger/2","senders":{}}', id="other-format"),
            pytest.param(b'{"format":"crosslink-ledger/1","senders":[]}', id="senders-not-an-object"),
            pytest.param(
                b'{"format":"crosslink-ledger/1","senders":{"Not/A":{"epoch":1,"count":0}}}',
                id="sender-name",
            ),
            pytest.param(b'{"format":"crosslink-ledger/1","senders":{"catalyst":{"epoch":1}}}', id="no-count"),
            pytest.param(
                b'{"format":"crosslink-ledger/1","senders":{"catalyst":[1,0]}}', id="sequence-not-an-object"
            ),
            pytest.param(
                b'{"format":"crosslink-ledger/1","senders":{"catalyst":{"epoch":true,"count":0}}}',
                id="bool-epoch",
            ),
            pytest.param(
                b'{"format":"crosslink-ledger/1","senders":{"catalyst":{"epoch":"1","count":0}}}',
                id="string-epoch",
            ),
            pytest.param(
                b'{"format":"crosslink-ledger/1","senders":{"catalyst":{"epoch":1.0,"count":0}}}',
                id="float-epoch",
            ),
            pytest.param(
                b'{"format":"crosslink-ledger/1","senders":{"catalyst":{"epoch":4294967296,"count":0}}}',
                id="epoch-above-32-bits",
            ),
            pytest.param(
                b'{"format":"crosslink-ledger/1","senders":{"catalyst":{"epoch":1,"count":-1}}}',
                id="negative-count",
            ),
            pytest.param(
                b'{"format":"crosslink-ledger/1","senders":{"catalyst":{"epoch":9,"count":0},'
                b'"catalyst":{"epoch":1,"count":0}}}',
                id="sender-twice",
            ),
        ],
    )
    def test_a_ledger_that_does_not_decode_refuses_to_start(self, tmp_path, data):
        """A silent reset would trust a replay, so the comparer raises rather
        than starts, and the file is left as it was for a person to read."""

        ledger_file(tmp_path).write_bytes(data)
        with pytest.raises(ValueError, match=re.escape(f"the ledger at {ledger_file(tmp_path)} does not decode")):
            a_comparer(tmp_path)
        assert ledger_file(tmp_path).read_bytes() == data

    @pytest.mark.parametrize(
        "data",
        [
            pytest.param(
                b'{"format":"crosslink-ledger/1","senders":{"catalyst":{"count":2,"epoch":1}}}\n',
                id="as-written",
            ),
            pytest.param(
                b'{\n  "senders": {"catalyst": {"epoch": 1, "count": 2}},\n  "format": "crosslink-ledger/1"\n}',
                id="by-hand",
            ),
        ],
    )
    def test_a_ledger_that_decodes_starts_from_what_it_holds(self, tmp_path, data):
        """The other arm of the refusal above, written by hand rather than by
        the comparer, so the decoder is not only shown its own output."""

        ledger_file(tmp_path).write_bytes(data)
        comparer, _ = a_comparer(tmp_path)
        assert comparer.ledger == {SENDER: framing.Sequence(1, 2)}
        assert refusal(comparer.receive(SENDER, a_frame(epoch=1, count=2)))[2] == framing.SEQUENCE_DUPLICATE
        assert comparer.receive(SENDER, a_frame(epoch=1, count=3)).status == 200

    def test_a_ledger_write_that_fails_leaves_the_old_file_whole_and_nothing_moved(self, tmp_path, monkeypatch):
        """The atomic write, and the order: the ledger's replace is made to
        fail, so the old file stands whole, the baseline (written after it)
        is not touched, and memory has not moved -- the sender's retry at the
        same sequence is accepted once the disk takes writes again."""

        comparer, out = a_comparer(tmp_path)
        assert comparer.receive(SENDER, a_frame(epoch=1, count=0)).status == 200
        ledger_before = ledger_file(tmp_path).read_bytes()
        baseline_before = (tmp_path / "baseline.json").read_bytes()

        real_replace = os.replace

        def replace(src, dst):
            if Path(dst) == ledger_file(tmp_path):
                raise OSError(28, "No space left on device")
            real_replace(src, dst)

        monkeypatch.setattr(os, "replace", replace)
        with pytest.raises(OSError, match="No space left"):
            comparer.receive(SENDER, a_frame(a_drifted_snapshot(), epoch=1, count=1))
        assert ledger_file(tmp_path).read_bytes() == ledger_before
        assert (tmp_path / "baseline.json").read_bytes() == baseline_before
        assert not list(tmp_path.glob("*.tmp"))
        assert comparer.ledger == {SENDER: framing.Sequence(1, 0)}
        assert comparer.previous == an_envelope()

        monkeypatch.undo()
        retried = comparer.receive(SENDER, a_frame(a_drifted_snapshot(), epoch=1, count=1))
        assert (retried.status, retried.response["kind"]) == (200, DRIFT)
        assert a_comparer(tmp_path)[0].ledger == {SENDER: framing.Sequence(1, 1)}
        assert [r["event"] for r in lines(out)] == ["verdict", "verdict"]

    def test_a_refusal_before_or_at_the_frame_layer_writes_no_ledger(self, tmp_path):
        comparer, _ = a_comparer(tmp_path)
        assert comparer.receive(SENDER, flipped_last_byte(a_frame())).status == 400
        assert comparer.receive("stranger", a_frame()).status == 404
        assert not ledger_file(tmp_path).exists()

        assert comparer.receive(SENDER, a_frame(epoch=1, count=0)).status == 200
        held = ledger_file(tmp_path).read_bytes()
        assert refusal(comparer.receive(SENDER, a_frame(epoch=1, count=0)))[2] == framing.SEQUENCE_DUPLICATE
        assert comparer.receive(SENDER, a_frame(epoch=1, count=5)).status == 400
        assert ledger_file(tmp_path).read_bytes() == held

    def test_a_sequence_consumed_past_the_frame_layer_stays_consumed_after_a_restart(self, tmp_path):
        """The frame's rule, as the module docstring states it: once the
        frame passed, an envelope refusal, an `identity-mismatch` and an
        unserved kind each consume the sequence, and the file says so."""

        comparer, _ = a_comparer(tmp_path)
        tampered = framed(with_wrong_digest(encode_envelope(an_envelope())), 1, 0)
        assert refusal(comparer.receive(SENDER, tampered)) == (422, LAYER_ENVELOPE, DIGEST_MISMATCH)
        explore = framed(encode_envelope(an_envelope()), 1, 1, kind=framing.EXPLORE_QUERY)
        assert refusal(comparer.receive(SENDER, explore))[:2] == (422, LAYER_COMPARER)
        assert comparer.receive(SENDER, a_frame(epoch=1, count=2)).status == 200
        other = a_frame(a_snapshot(name="elsewhere"), epoch=1, count=3)
        assert refusal(comparer.receive(SENDER, other)) == (422, LAYER_COMPARER, IDENTITY_MISMATCH)

        restarted, _ = a_comparer(tmp_path)
        assert restarted.ledger == {SENDER: framing.Sequence(1, 3)}
        assert refusal(restarted.receive(SENDER, a_frame(epoch=1, count=3)))[2] == framing.SEQUENCE_DUPLICATE
        assert restarted.receive(SENDER, a_frame(epoch=1, count=4)).status == 200

    def test_an_entry_for_a_sender_not_configured_is_carried_forward(self, tmp_path):
        both, _ = a_comparer(tmp_path, senders=(SENDER, "other"))
        assert both.receive("other", a_frame(epoch=9, count=0)).status == 200

        one, _ = a_comparer(tmp_path)
        assert one.ledger == {}
        assert one.receive(SENDER, a_frame(epoch=1, count=0)).status == 200

        again, _ = a_comparer(tmp_path, senders=(SENDER, "other"))
        assert again.ledger == {SENDER: framing.Sequence(1, 0), "other": framing.Sequence(9, 0)}
        assert refusal(again.receive("other", a_frame(epoch=9, count=0)))[2] == framing.SEQUENCE_DUPLICATE

    @pytest.mark.parametrize("senders", ["catalyst", {SENDER: framing.SequenceLedger()}])
    def test_senders_are_names_and_never_one_string_or_a_map_of_ledgers(self, tmp_path, senders):
        with pytest.raises(TypeError, match="collection of names"):
            Comparer(senders, tmp_path / "baseline.json")


class TestARealRestart:
    """The first behaviour again, through `python -m crosslink.serve` stopped and started.

    The in-process cases rebuild a `Comparer`; this one proves that the
    shipped entry point builds it from the same files, and that its first
    line says what it held.
    """

    def _start(self, tmp_path: Path):
        process = subprocess.Popen(
            [sys.executable, "-m", "crosslink.serve", "--sender", SENDER,
             "--baseline", str(tmp_path / "baseline.json"), "--bind", "127.0.0.1:0"],
            stdout=subprocess.PIPE, text=True,
        )
        assert process.stdout is not None
        listening = json.loads(process.stdout.readline())
        assert listening["event"] == "listening"
        port = listening["bind"].rpartition(":")[2]
        return process, listening, f"http://127.0.0.1:{port}/{SENDER}"

    def _stop(self, process) -> None:
        process.terminate()
        process.wait(timeout=30)
        process.stdout.close()

    def test_a_replay_across_a_restart_of_the_process_is_refused(self, tmp_path):
        first, listening, url = self._start(tmp_path)
        try:
            assert (listening["objective"], listening["ledgered"]) == ("none", [])
            assert listening["ledger"] == str(ledger_file(tmp_path))
            status, body = post(url, a_frame(epoch=2, count=0))
            assert (status, body["kind"]) == (200, BASELINE)
        finally:
            self._stop(first)

        second, listening, url = self._start(tmp_path)
        try:
            assert (listening["objective"], listening["ledgered"]) == ("held", [SENDER])
            status, body = post(url, a_frame(epoch=1, count=0))
            assert (status, body["layer"], body["control"]) == (400, LAYER_FRAME, framing.SEQUENCE_REPLAYED)
            status, body = post(url, a_frame(epoch=2, count=0))
            assert (status, body["control"]) == (400, framing.SEQUENCE_DUPLICATE)
            status, body = post(url, a_frame(epoch=3, count=0))
            assert (status, body["kind"]) == (200, NO_DRIFT)
        finally:
            self._stop(second)


class TestOverTheWire:
    """The traversal ADR-0004's second box named, re-run through the shipped shell."""

    def _serving(self, tmp_path: Path, max_body: int | None = None):
        comparer, out = a_comparer(tmp_path)
        kwargs = {} if max_body is None else {"max_body": max_body}
        server = make_server(("127.0.0.1", 0), comparer, **kwargs)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        return server, comparer, out

    def _post(self, server, path: str, data: bytes, headers: dict | None = None):
        host, port = server.server_address[0], server.server_address[1]
        request = urllib.request.Request(
            f"http://{host}:{port}{path}", data=data, method="POST", headers=headers or {}
        )
        try:
            with urllib.request.urlopen(request) as response:
                return response.status, json.loads(response.read())
        except urllib.error.HTTPError as error:
            return error.code, json.loads(error.read())

    def test_a_framed_verdict_comes_back_over_the_wire_naming_the_layer(self, tmp_path):
        server, _, out = self._serving(tmp_path)
        try:
            status, first = self._post(server, f"/{SENDER}", a_frame(epoch=1, count=0))
            assert (status, first["kind"]) == (200, BASELINE)

            status, drifted = self._post(
                server, f"/{SENDER}", a_frame(a_drifted_snapshot(), epoch=1, count=1)
            )
            assert status == 200
            assert drifted["kind"] == DRIFT
            assert drifted["changed_layers"] == ["gold"]
            assert drifted["digest_changed"] is True
            print("verdict over the wire, framed:", json.dumps(drifted, sort_keys=True))
            assert [r["event"] for r in lines(out)] == ["verdict", "verdict"]
        finally:
            server.shutdown()
            server.server_close()

    def test_both_refusal_layers_are_first_class_over_the_wire(self, tmp_path):
        server, _, _ = self._serving(tmp_path)
        try:
            status, crc = self._post(server, f"/{SENDER}", flipped_last_byte(a_frame()))
            assert (status, crc["layer"], crc["control"]) == (400, LAYER_FRAME, framing.CRC_MISMATCH)

            tampered = framed(with_wrong_digest(encode_envelope(an_envelope())), 1, 0)
            status, digest = self._post(server, f"/{SENDER}", tampered)
            assert (status, digest["layer"], digest["control"]) == (422, LAYER_ENVELOPE, DIGEST_MISMATCH)
        finally:
            server.shutdown()
            server.server_close()

    def test_a_path_that_is_not_one_sender_segment_is_refused(self, tmp_path):
        server, _, out = self._serving(tmp_path)
        try:
            for path in ("/", f"/{SENDER}/extra", f"/{SENDER}?x=1", "/Catalyst"):
                status, body = self._post(server, path, b"")
                assert (status, body["control"]) == (404, UNKNOWN_SENDER), path
            assert all(r["sender"] is None for r in lines(out))
        finally:
            server.shutdown()
            server.server_close()

    def test_a_body_above_the_ceiling_is_refused_by_its_declared_length(self, tmp_path):
        server, comparer, out = self._serving(tmp_path, max_body=64)
        try:
            status, body = answer_to_a_declared_length(server, 100, timeout=10)
            assert (status, body["control"]) == (413, BODY_TOO_LARGE)
            record = lines(out)[0]
            assert (record["control"], record["size"]) == (BODY_TOO_LARGE, 100)
            assert comparer.previous is None
        finally:
            server.shutdown()
            server.server_close()

    def test_a_request_without_a_length_is_refused(self, tmp_path):
        server, _, _ = self._serving(tmp_path)
        try:
            host, port = server.server_address[0], server.server_address[1]
            request = urllib.request.Request(
                f"http://{host}:{port}/{SENDER}", method="POST",
                headers={"Content-Length": "not-a-number"},
            )
            with pytest.raises(urllib.error.HTTPError) as caught:
                urllib.request.urlopen(request)
            assert caught.value.code == 411
            assert json.loads(caught.value.read())["control"] == LENGTH_REQUIRED
        finally:
            server.shutdown()
            server.server_close()


class ReadsBeforeBounding(_Handler):
    """A receiver that breaks the rule the class below reads: it reads the body
    its request declares, and only then hands the request to the comparer's
    own bound. Its refusal comes, but only after it has waited for and
    buffered a body past the maximum."""

    def do_POST(self) -> None:
        self.rfile.read(int(self.headers.get("Content-Length", "0")))
        super().do_POST()


def serving_with(handler: type[_Handler], comparer: Comparer, max_body: int) -> ThreadingHTTPServer:
    """A server for ``comparer`` as ``make_server`` builds one, with ``handler`` as its shell."""

    class Handler(handler):
        pass

    Handler.comparer = comparer
    Handler.max_body = max_body
    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    server.daemon_threads = True
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server


def answer_to_a_declared_length(server: ThreadingHTTPServer, length: int, timeout: float) -> tuple[int, dict]:
    """Declare ``length`` body bytes, send none, and read what comes back within ``timeout``.

    No body follows the headers, so a receiver that reads before it bounds
    waits for bytes that never come, and this times out rather than answers.
    """

    host, port = server.server_address[0], server.server_address[1]
    head = (
        f"POST /{SENDER} HTTP/1.1\r\nHost: {host}\r\n"
        f"Content-Length: {length}\r\nConnection: close\r\n\r\n"
    ).encode("ascii")
    with socket.create_connection((host, port), timeout=timeout) as connection:
        connection.sendall(head)
        received = b""
        while chunk := connection.recv(65536):
            received += chunk
    status_line, _, rest = received.partition(b"\r\n")
    return int(status_line.split()[1]), json.loads(rest.partition(b"\r\n\r\n")[2])


class TestTheReceiveIsBounded:
    """The comparer's receive states a maximum, ration's frame maximum, and
    refuses past it before it reads a byte of the body.

    This class is the coding standard's rule 3 reader for the comparer's
    receive, declared in `power-of-ten.json`:

    Measures: scripts/check_power_of_ten.py, rule 3

    The violator is `ReadsBeforeBounding`: a receiver whose refusal is right
    and comes too late, after the body. The reading below refuses it, so a
    check that only looked for the 413 would not pass for this one.
    """

    def test_the_ceiling_is_one_whole_frame_at_the_frame_maximum(self, tmp_path):
        assert MAX_BODY_BYTES == framing.HEADER_SIZE + framing.MAX_BODY_LENGTH
        server = make_server(("127.0.0.1", 0), a_comparer(tmp_path)[0])
        try:
            assert server.RequestHandlerClass.max_body == MAX_BODY_BYTES
        finally:
            server.server_close()

    def test_a_length_past_the_maximum_is_refused_with_no_body_read(self, tmp_path):
        comparer, out = a_comparer(tmp_path)
        server = serving_with(_Handler, comparer, MAX_BODY_BYTES)
        try:
            status, body = answer_to_a_declared_length(server, MAX_BODY_BYTES + 1, timeout=10)
            assert (status, body["control"]) == (413, BODY_TOO_LARGE)
            assert lines(out)[0]["size"] == MAX_BODY_BYTES + 1
        finally:
            server.shutdown()
            server.server_close()

    def test_a_receiver_that_reads_before_it_bounds_is_refused_by_this_reading(self, tmp_path):
        comparer, _ = a_comparer(tmp_path)
        server = serving_with(ReadsBeforeBounding, comparer, MAX_BODY_BYTES)
        try:
            with pytest.raises(TimeoutError):
                answer_to_a_declared_length(server, MAX_BODY_BYTES + 1, timeout=2)
        finally:
            server.shutdown()
            server.server_close()

    def test_a_frame_at_the_maximum_passes_the_ceiling_to_the_frame_and_envelope(self, tmp_path):
        """The other arm: the largest frame a receiver must accept is not
        refused by its length. Its body is no envelope, so the envelope layer
        answers it, which is past both the ceiling and every frame check."""

        comparer, _ = a_comparer(tmp_path)
        server = make_server(("127.0.0.1", 0), comparer)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        try:
            frame = framed(bytes(framing.MAX_BODY_LENGTH))
            assert len(frame) == MAX_BODY_BYTES
            host, port = server.server_address[0], server.server_address[1]
            request = urllib.request.Request(
                f"http://{host}:{port}/{SENDER}", data=frame, method="POST"
            )
            with pytest.raises(urllib.error.HTTPError) as caught:
                urllib.request.urlopen(request, timeout=30)
            body = json.loads(caught.value.read())
            assert (caught.value.code, body["layer"], body["control"]) == (
                422, LAYER_ENVELOPE, MALFORMED_ENVELOPE,
            )
        finally:
            server.shutdown()
            server.server_close()


def drained_by(
    handler: type[_Handler], comparer: Comparer, *, drain_bytes: int, drain_seconds: float
) -> tuple[ThreadingHTTPServer, threading.Event]:
    """A server with a 64-byte ceiling whose drain has these bounds, and an event set
    once a request's handler has returned, which is when its thread is let go. A
    handler that raised never sets it: a drain that ends in a traceback is a fault."""

    let_go = threading.Event()

    class Bounded(handler):
        pass

    Bounded.drain_bytes = drain_bytes
    Bounded.drain_seconds = drain_seconds
    server = serving_with(Bounded, comparer, max_body=64)
    # In the request's own thread the stdlib server calls the first only when
    # the handler raised, and then the second, either way.
    handle_error, shutdown_request = server.handle_error, server.shutdown_request
    raised = threading.Event()

    def note_the_error(request, client_address) -> None:
        raised.set()
        handle_error(request, client_address)

    def note_the_end(request) -> None:
        if not raised.is_set():
            let_go.set()
        shutdown_request(request)

    server.handle_error, server.shutdown_request = note_the_error, note_the_end
    return server, let_go


def a_head(server: ThreadingHTTPServer, path: str, framing_line: str) -> bytes:
    return (
        f"POST {path} HTTP/1.1\r\nHost: {server.server_address[0]}\r\n{framing_line}Connection: close\r\n\r\n"
    ).encode("ascii")


class TestARefusalDecidedFromTheHeadOutlivesItsBody:
    """The answer to a refusal decided before the body, with the body sent after it.

    The client reads the answer to its end, and only then sends a body larger
    than the kernel's buffers at both ends hold. So nothing here is a race: the
    end of the answer is the server's half-close, and the body's last piece can
    be sent only if the server is still reading. Without the drain the server
    has closed and a send is reset, on Linux as on Windows. The body goes in
    pieces because Windows takes a single send of any size at once. That Windows
    also discards an answer not yet read is why the drain is there, and no Linux
    run can show it.
    """

    @pytest.mark.parametrize(
        ("path", "framing_line", "status", "control"),
        [
            pytest.param(
                f"/{SENDER}/extra", f"Content-Length: {MAX_BODY_BYTES}\r\n", 404, UNKNOWN_SENDER, id="path"
            ),
            pytest.param(
                f"/{SENDER}", f"Content-Length: {MAX_BODY_BYTES}\r\n", 413, BODY_TOO_LARGE, id="too-large"
            ),
            pytest.param(
                f"/{SENDER}", "Content-Length: not-a-number\r\n", 411, LENGTH_REQUIRED, id="unreadable-length"
            ),
            pytest.param(
                f"/{SENDER}", "Transfer-Encoding: chunked\r\n", 411, LENGTH_REQUIRED, id="no-length-but-a-body"
            ),
        ],
    )
    def test_the_answer_comes_first_and_the_body_after_it_is_read(
        self, tmp_path, path, framing_line, status, control
    ):
        comparer, out = a_comparer(tmp_path)
        server, _ = drained_by(_Handler, comparer, drain_bytes=MAX_BODY_BYTES, drain_seconds=30)
        try:
            with socket.socket() as client:
                client.settimeout(10)
                client.setsockopt(socket.SOL_SOCKET, socket.SO_SNDBUF, 16384)
                client.connect(server.server_address)
                client.sendall(a_head(server, path, framing_line))
                received = b""
                while chunk := client.recv(65536):
                    received += chunk
                for start in range(0, MAX_BODY_BYTES, 16384):
                    client.sendall(bytes(min(16384, MAX_BODY_BYTES - start)))
            head, _, body = received.partition(b"\r\n\r\n")
            assert (int(head.split()[1]), json.loads(body)["control"]) == (status, control)
            assert [record["control"] for record in lines(out)] == [control]
        finally:
            server.shutdown()
            server.server_close()


class DrainsWithoutABound(_Handler):
    """A receiver that breaks the rule the class below reads: after its refusal
    it reads until the client closes, so the client decides how much it reads
    and how long its thread is held."""

    def _drain(self) -> None:
        self.connection.shutdown(socket.SHUT_WR)
        while self.rfile.read1(65536):
            pass


class TestTheDrainIsBounded:
    """What the comparer reads after a refusal decided from the head states a
    maximum in bytes and one in time, and its thread is let go at either.

    This class is the coding standard's rule 3 reader for the comparer's
    drain, declared in `power-of-ten.json`:

    Measures: scripts/check_power_of_ten.py, rule 3

    The violator is `DrainsWithoutABound`. Every client here but the two that
    leave keeps its connection open, so only a bound can end the drain. In
    each case the bound not under test is far off, and the wait for the thread
    is much longer than the bound that is, so a slow machine does not turn one
    red.
    """

    WAIT = 10

    def _let_go(self, tmp_path, handler, framing_line, sent, *, drain_bytes, drain_seconds, wait) -> bool:
        """Is the thread let go within ``wait`` of a refusal whose client sends ``sent`` and stays?"""

        server, let_go = drained_by(
            handler, a_comparer(tmp_path)[0], drain_bytes=drain_bytes, drain_seconds=drain_seconds
        )
        try:
            with socket.create_connection(server.server_address, timeout=10) as client:
                client.sendall(a_head(server, f"/{SENDER}", framing_line) + sent)
                return let_go.wait(wait)
        finally:
            server.shutdown()
            server.server_close()

    def test_the_shipped_bounds_are_one_frame_and_less_than_a_silent_client_holds(self, tmp_path):
        server = make_server(("127.0.0.1", 0), a_comparer(tmp_path)[0])
        try:
            shell = server.RequestHandlerClass
            assert shell.drain_bytes == MAX_BODY_BYTES
            assert 0 < shell.drain_seconds < shell.timeout
        finally:
            server.server_close()

    @pytest.mark.parametrize(
        ("framing_line", "sent", "drain_bytes", "drain_seconds"),
        [
            pytest.param("Content-Length: 5000\r\n", bytes(1000), 1000, 30, id="at-its-bytes"),
            pytest.param("Content-Length: 1000\r\n", bytes(1000), 5000, 30, id="at-the-declared-length"),
            pytest.param("", b"", 5000, 30, id="at-once-with-no-body-announced"),
            pytest.param("Content-Length: 5000\r\n", b"", 5000, 0.2, id="at-its-time-with-nothing-sent"),
        ],
    )
    def test_the_drain_ends_with_the_client_still_there(
        self, tmp_path, framing_line, sent, drain_bytes, drain_seconds
    ):
        assert self._let_go(
            tmp_path, _Handler, framing_line, sent,
            drain_bytes=drain_bytes, drain_seconds=drain_seconds, wait=self.WAIT,
        )

    @pytest.mark.parametrize("resets", [False, True], ids=["closes", "resets"])
    def test_the_drain_ends_when_the_client_leaves(self, tmp_path, resets):
        """Neither way of leaving is a fault of the comparer's. The client
        leaves once it has read the answer to its end, so the server is in its
        drain by then and has nothing left to write."""

        server, let_go = drained_by(
            _Handler, a_comparer(tmp_path)[0], drain_bytes=MAX_BODY_BYTES, drain_seconds=30
        )
        try:
            with socket.create_connection(server.server_address, timeout=10) as client:
                client.sendall(a_head(server, f"/{SENDER}", "Content-Length: 5000\r\n"))
                while client.recv(65536):
                    pass
                if resets:
                    # A close with a linger of zero is a reset. The two fields
                    # are shorts on Windows and ints elsewhere.
                    linger = struct.pack("hh" if sys.platform == "win32" else "ii", 1, 0)
                    client.setsockopt(socket.SOL_SOCKET, socket.SO_LINGER, linger)
                    client.close()
                else:
                    client.shutdown(socket.SHUT_WR)
                assert let_go.wait(self.WAIT)
        finally:
            server.shutdown()
            server.server_close()

    def test_a_client_that_trickles_is_let_go_at_the_same_deadline(self, tmp_path):
        """A wait per read would start again at each byte, and never end."""

        server, let_go = drained_by(
            _Handler, a_comparer(tmp_path)[0], drain_bytes=MAX_BODY_BYTES, drain_seconds=0.5
        )
        try:
            with socket.create_connection(server.server_address, timeout=10) as client:
                client.sendall(a_head(server, f"/{SENDER}", f"Content-Length: {MAX_BODY_BYTES}\r\n"))
                give_up = time.monotonic() + self.WAIT
                while not let_go.wait(0.02) and time.monotonic() < give_up:
                    client.sendall(b"x")
                # Asked while the client is still there: its close ends a drain too.
                assert let_go.is_set()
        finally:
            server.shutdown()
            server.server_close()

    def test_a_receiver_that_drains_without_a_bound_is_refused_by_this_reading(self, tmp_path):
        assert not self._let_go(
            tmp_path, DrainsWithoutABound, "Content-Length: 5000\r\n", bytes(1000),
            drain_bytes=1000, drain_seconds=0.2, wait=2,
        )


class ReadsWithAWaitEach(_Handler):
    """A receiver that breaks the rule the class below reads: it reads a request
    through `http.server`'s own reader, whose timeout begins again at each wait,
    so a client that sends a byte inside each one decides how long it is held."""

    def setup(self) -> None:
        BaseHTTPRequestHandler.setup(self)


class TestTheWholeRequestHasOneDeadline:
    """A request is read whole within `timeout` of its connection being taken,
    or its connection is given up on, however steadily its bytes arrive.

    This class is the coding standard's rule 3 reader for the time the
    comparer gives a request, declared in `power-of-ten.json`:

    Measures: scripts/check_power_of_ten.py, rule 3

    The violator is `ReadsWithAWaitEach`. The client sends a byte each 0.02
    seconds and stops only once it has been given up on, or after far longer
    than the deadline, so which comes first is decided by order.
    """

    WAIT = 10

    def _given_up_on(self, tmp_path, handler, first: bytes, *, wait: float) -> bool:
        """Is a client that sends ``first`` and then a byte at a time let go within ``wait``?"""

        class Hurried(handler):
            timeout = 0.3

        server, let_go = drained_by(Hurried, a_comparer(tmp_path)[0], drain_bytes=0, drain_seconds=0)
        # Or the body below would be refused by its length, and never read.
        server.RequestHandlerClass.max_body = MAX_BODY_BYTES
        try:
            with socket.create_connection(server.server_address, timeout=10) as client:
                client.sendall(first)
                give_up = time.monotonic() + wait
                with suppress(OSError):
                    while not let_go.wait(0.02) and time.monotonic() < give_up:
                        client.sendall(b"1")
                # Asked while the client is still there: its close ends a read too.
                return let_go.is_set()
        finally:
            server.shutdown()
            server.server_close()

    @pytest.mark.parametrize(
        "first",
        [
            pytest.param(b"POST /", id="request-line"),
            pytest.param(f"POST /{SENDER} HTTP/1.1\r\nX: ".encode("ascii"), id="headers"),
            pytest.param(
                f"POST /{SENDER} HTTP/1.1\r\nContent-Length: {MAX_BODY_BYTES}\r\n\r\n".encode("ascii"), id="body"
            ),
        ],
    )
    def test_a_client_that_sends_inside_each_wait_is_given_up_on(self, tmp_path, first):
        assert self._given_up_on(tmp_path, _Handler, first, wait=self.WAIT)

    def test_a_receiver_that_gives_each_wait_the_timeout_is_refused_by_this_reading(self, tmp_path):
        assert not self._given_up_on(tmp_path, ReadsWithAWaitEach, b"POST /", wait=1)

    def test_a_deadline_that_has_passed_ends_the_read_with_bytes_waiting(self):
        """A deadline can pass between two receives, and a client that always
        has a byte ready never makes one wait."""

        ours, theirs = socket.socketpair()
        with ours, theirs:
            theirs.sendall(b"POST")
            receiver = serve._Receiver(ours, ours.makefile("rb", 0), timeout=30)
            assert receiver.read(1) == b"P"
            receiver.deadline = time.monotonic()
            with pytest.raises(TimeoutError):
                receiver.read(1)

    def test_the_answer_is_written_with_the_whole_timeout(self, tmp_path):
        """What is left of the request's time is not what the answer gets. The
        body comes a while after the head, so less than the whole is left."""

        seen = []

        class Watched(_Handler):
            def _answer(self, outcome) -> None:
                seen.append(self.connection.gettimeout())
                super()._answer(outcome)

        server = serving_with(Watched, a_comparer(tmp_path)[0], MAX_BODY_BYTES)
        try:
            with socket.create_connection(server.server_address, timeout=10) as client:
                client.sendall(a_head(server, f"/{SENDER}", "Content-Length: 1\r\n"))
                time.sleep(0.1)
                client.sendall(b"x")
                while client.recv(65536):
                    pass
            assert seen == [_Handler.timeout]
        finally:
            server.shutdown()
            server.server_close()


def waits_for_the_refused(server: ThreadingHTTPServer, connection: socket.socket) -> None:
    """A refusal that breaks the rule the class below reads: the loop that
    accepts connections reads the refused one until its client closes, so that
    client decides when the next one is accepted."""

    connection.settimeout(None)
    while connection.recv(65536):
        pass
    connection.close()


class HoldsConnections:
    """What the two classes below hold connections with. A connection holds its
    place by sending nothing, with the shipped `timeout` far off, and a place is
    known to be given back by its thread having returned."""

    WAIT = 10

    @pytest.fixture
    def limited(self, tmp_path, monkeypatch):
        """A function that starts what `make_server` builds with a limit of
        ``most``, and gives it with its lines and a queue of the threads that
        have returned."""

        started = []

        def start(most: int, *, drain_bytes: int = MAX_BODY_BYTES, drain_seconds: float = 30.0):
            monkeypatch.setattr(_Handler, "max_connections", most, raising=False)
            monkeypatch.setattr(_Handler, "drain_bytes", drain_bytes)
            monkeypatch.setattr(_Handler, "drain_seconds", drain_seconds)
            comparer, out = a_comparer(tmp_path)
            server = make_server(("127.0.0.1", 0), comparer)
            taken, returned = queue.Queue(), queue.Queue()
            handle = server.process_request_thread

            def process_request_thread(request, client_address) -> None:
                taken.put(client_address)
                handle(request, client_address)
                returned.put(client_address)

            server.process_request_thread = process_request_thread
            threading.Thread(target=server.serve_forever, args=(0.02,), daemon=True).start()
            started.append(server)
            return server, out, taken, returned

        yield start
        for server in started:
            server.shutdown()
            server.server_close()

    def _holding(self, stack: ExitStack, server, taken) -> socket.socket:
        """A connection that has its thread, and sends nothing."""

        client = stack.enter_context(socket.create_connection(server.server_address, timeout=self.WAIT))
        assert taken.get(timeout=self.WAIT) == client.getsockname()
        return client

    def _refused(self, stack: ExitStack, server, wait: float = WAIT) -> tuple[socket.socket, int, dict]:
        """One more connection, which sends nothing, and what it is answered."""

        client = stack.enter_context(socket.create_connection(server.server_address, timeout=wait))
        received = b""
        while chunk := client.recv(65536):
            received += chunk
        head, _, body = received.partition(b"\r\n\r\n")
        return client, int(head.split()[1]), json.loads(body)

    def _let_go(self, client: socket.socket) -> bool:
        """Has the comparer closed its end? A byte sent to a closed end draws a reset."""

        give_up = time.monotonic() + self.WAIT
        with suppress(OSError):
            while time.monotonic() < give_up:
                client.sendall(b"x")
                time.sleep(0.02)
        return time.monotonic() < give_up


class TestTheConnectionsAtOnceAreLimited(HoldsConnections):
    """At most `max_connections` connections are handled at once. One more is
    refused there and then, and what its client still sends is thrown away with
    no thread and no wait, within a maximum in bytes, in time and in number.

    This class is the coding standard's rule 3 reader for what a refused
    connection still sends, declared in `power-of-ten.json`:

    Measures: scripts/check_power_of_ten.py, rule 3

    The violator is `waits_for_the_refused`.
    """

    def test_one_more_than_the_limit_is_refused_and_logged_with_no_thread(self, limited):
        server, out, taken, _ = limited(2)
        with ExitStack() as stack:
            self._holding(stack, server, taken)
            self._holding(stack, server, taken)
            _, status, body = self._refused(stack, server)
            assert (status, body["layer"], body["control"]) == (503, LAYER_COMPARER, "too-many-connections")
            assert [(line["event"], line["layer"], line["control"]) for line in lines(out)] == [
                ("refused", LAYER_COMPARER, "too-many-connections")
            ]
            assert taken.empty()

    def test_a_refused_client_that_sends_its_whole_request_reads_the_refusal(self, limited):
        """The client reads the refusal to its end, and only then sends more
        than the kernel's buffers at both ends hold, as in
        `TestARefusalDecidedFromTheHeadOutlivesItsBody`."""

        server, _, taken, _ = limited(1)
        with ExitStack() as stack:
            self._holding(stack, server, taken)
            client, status, _ = self._refused(stack, server)
            assert status == 503
            for start in range(0, MAX_BODY_BYTES, 16384):
                client.sendall(bytes(min(16384, MAX_BODY_BYTES - start)))

    def test_a_place_given_back_is_taken_by_the_next(self, limited):
        server, _, taken, returned = limited(1)
        with ExitStack() as stack:
            holder = self._holding(stack, server, taken)
            assert self._refused(stack, server)[1] == 503
            holder.close()
            returned.get(timeout=self.WAIT)
            status, body = post(f"http://127.0.0.1:{server.server_port}/{SENDER}", a_frame())
            assert (status, body["kind"]) == (200, BASELINE)

    def test_a_thread_that_does_not_start_gives_its_place_back(self, limited, monkeypatch):
        server, _, taken, _ = limited(1)
        real_start = threading.Thread.start
        refusals = iter([RuntimeError("can't start new thread")])

        def start(thread) -> None:
            for refusal in refusals:
                raise refusal
            real_start(thread)

        monkeypatch.setattr(threading.Thread, "start", start)
        with ExitStack() as stack:
            client = stack.enter_context(socket.create_connection(server.server_address, timeout=self.WAIT))
            assert client.recv(1) == b""
            self._holding(stack, server, taken)

    def _next_is_answered(self, limited, wait: float, refuse=None) -> bool:
        """With a refused client still there and silent, is one more answered within ``wait``?"""

        server, _, taken, _ = limited(1)
        if refuse is not None:
            server._refuse = lambda connection: refuse(server, connection)
        with ExitStack() as stack:
            self._holding(stack, server, taken)
            stack.enter_context(socket.create_connection(server.server_address, timeout=self.WAIT))
            try:
                return self._refused(stack, server, wait)[1] == 503
            except TimeoutError:
                return False

    def test_a_refused_client_that_stays_does_not_hold_up_the_next(self, limited):
        assert self._next_is_answered(limited, self.WAIT)

    def test_a_refusal_that_waits_for_its_client_is_refused_by_this_reading(self, limited):
        assert not self._next_is_answered(limited, 1, waits_for_the_refused)

    @pytest.mark.parametrize(
        ("drain_bytes", "drain_seconds"),
        [pytest.param(MAX_BODY_BYTES, 0.2, id="at-its-time"), pytest.param(10, 30.0, id="at-its-bytes")],
    )
    def test_a_refused_client_that_stays_is_let_go(self, limited, drain_bytes, drain_seconds):
        server, _, taken, _ = limited(1, drain_bytes=drain_bytes, drain_seconds=drain_seconds)
        with ExitStack() as stack:
            self._holding(stack, server, taken)
            assert self._let_go(self._refused(stack, server)[0])

    def test_the_first_refused_is_let_go_when_more_than_the_limit_stay(self, limited):
        server, _, taken, _ = limited(1)
        with ExitStack() as stack:
            self._holding(stack, server, taken)
            first = self._refused(stack, server)[0]
            self._refused(stack, server)
            assert self._let_go(first)


class StandInConnection(io.RawIOBase):
    """A connection whose client sent ``sent``, and which then raises what it
    is given: ``on_read`` for a read past that, ``on_write`` for any write. So
    a case does not turn on what one system's kernel says of a client that has
    left, or on when it says it."""

    def __init__(self, sent: bytes, on_read: OSError | None = None, on_write: OSError | None = None) -> None:
        super().__init__()
        self._sent = io.BytesIO(sent)
        self._on_read = on_read
        self._on_write = on_write
        self.written = b""

    def readable(self) -> bool:
        return True

    def readinto(self, buffer) -> int:
        received = self._sent.readinto(buffer)
        if not received and self._on_read is not None:
            raise self._on_read
        return received

    def makefile(self, *_) -> io.BufferedReader:
        return io.BufferedReader(self)

    def sendall(self, data: bytes) -> None:
        if self._on_write is not None:
            raise self._on_write
        self.written += data

    def settimeout(self, _) -> None:
        pass

    def shutdown(self, _) -> None:
        pass


class TestWhatIsPrintedAsAFault:
    """A client that has left is not a fault of the comparer's, so no traceback
    is printed for it. A fault of the comparer's own still prints one."""

    def _printed(self, comparer: Comparer, connection: StandInConnection, capsys) -> str:
        """What standard error holds once the thread that handled ``connection`` is done with it."""

        server = make_server(("127.0.0.1", 0), comparer)
        done = threading.Event()
        server.shutdown_request = lambda request: done.set()
        try:
            server.process_request(connection, ("a client", 0))
            assert done.wait(10)
            return capsys.readouterr().err
        finally:
            server.server_close()

    @pytest.mark.parametrize(
        "connection",
        [
            pytest.param(
                lambda: StandInConnection(b"POST / HTTP/1.1\r\n\r\n", on_write=BrokenPipeError(32, "Broken pipe")),
                id="before-its-answer",
            ),
            pytest.param(
                lambda: StandInConnection(b"POST / HTTP/1.1\r\n", on_read=ConnectionResetError(104, "reset by peer")),
                id="part-way-through-its-request",
            ),
        ],
    )
    def test_a_client_that_has_left_prints_nothing(self, tmp_path, capsys, connection):
        assert self._printed(a_comparer(tmp_path)[0], connection(), capsys) == ""

    def _a_whole_request(self) -> StandInConnection:
        frame = a_frame()
        return StandInConnection(f"POST /{SENDER} HTTP/1.1\r\nContent-Length: {len(frame)}\r\n\r\n".encode("ascii") + frame)

    def test_a_state_file_that_cannot_be_written_prints_and_nothing_is_answered(self, tmp_path, capsys, monkeypatch):
        def replace(src, dst):
            raise OSError(28, "No space left on device")

        monkeypatch.setattr(os, "replace", replace)
        comparer, out = a_comparer(tmp_path)
        connection = self._a_whole_request()
        assert "No space left on device" in self._printed(comparer, connection, capsys)
        assert (connection.written, lines(out)) == (b"", [])

    def test_a_line_that_cannot_be_written_prints(self, tmp_path, capsys):
        """The pipe that broke is the comparer's own output: the same error as
        a client's that has left, and not the same thing."""

        class Closed(io.StringIO):
            def write(self, _) -> int:
                raise BrokenPipeError(32, "Broken pipe")

        comparer = Comparer([SENDER], tmp_path / "baseline.json", Closed())
        assert "BrokenPipeError" in self._printed(comparer, self._a_whole_request(), capsys)


class TestEdgeCasesOfTheLimits(HoldsConnections):
    """Run on the branch and not merged: every way a connection ends gives its place back."""

    @pytest.mark.parametrize("way", ["answered", "refused", "timed-out", "reset", "raised", "exits", "half-a-head"])
    def test_every_end_gives_the_place_back(self, limited, monkeypatch, way):
        if way == "timed-out":
            monkeypatch.setattr(_Handler, "timeout", 0.2)
        if way in ("raised", "exits"):
            def receive(*_):
                raise RuntimeError("planted") if way == "raised" else SystemExit(3)

            monkeypatch.setattr(Comparer, "receive", receive)
        server, _, taken, returned = limited(1, drain_seconds=0.1)
        frame = a_frame()
        head = f"POST /{SENDER} HTTP/1.1\r\nContent-Length: {len(frame)}\r\n\r\n".encode("ascii")
        with ExitStack() as stack:
            client = self._holding(stack, server, taken)
            if way in ("answered", "raised", "exits"):
                client.sendall(head + frame)
            elif way == "refused":
                client.sendall(b"POST /a/b HTTP/1.1\r\n\r\n")
            elif way == "half-a-head":
                client.sendall(head[:10])
                client.shutdown(socket.SHUT_WR)
            elif way == "reset":
                linger = struct.pack("hh" if sys.platform == "win32" else "ii", 1, 0)
                client.setsockopt(socket.SOL_SOCKET, socket.SO_LINGER, linger)
                client.close()
            if way != "exits":
                returned.get(timeout=self.WAIT)
            else:
                with suppress(OSError):
                    while client.recv(65536):
                        pass
                time.sleep(0.2)
            self._holding(stack, server, taken)

    def test_a_producer_past_the_limit_reads_the_refusal(self, limited):
        server, _, taken, _ = limited(1)
        with ExitStack() as stack:
            self._holding(stack, server, taken)
            for size in (500, 20_000, 200_000, MAX_BODY_BYTES):
                answer = produce_post(f"http://127.0.0.1:{server.server_port}/{SENDER}", bytes(size), timeout=10)
                assert isinstance(answer, tuple), answer
                assert (answer[0], answer[1]["control"]) == (503, "too-many-connections")

    def test_a_refusal_whose_line_cannot_be_written_closes_the_connection_and_the_loop_goes_on(self, limited):
        server, out, taken, returned = limited(1)
        with ExitStack() as stack:
            holder = self._holding(stack, server, taken)
            out.close()
            client = stack.enter_context(socket.create_connection(server.server_address, timeout=self.WAIT))
            assert client.recv(100) == b""
            holder.close()
            returned.get(timeout=self.WAIT)
            self._holding(stack, server, taken)


class TestEdgeCasesOfWhatIsPrinted:
    """Run on the branch and not merged: the stdlib's own refusals to a client
    that has left, and real clients that hang up."""

    _printed = TestWhatIsPrintedAsAFault._printed

    @pytest.mark.parametrize(
        "fault",
        [BrokenPipeError(32, "gone"), ConnectionAbortedError(103, "gone"), TimeoutError("timed out")],
        ids=lambda fault: type(fault).__name__,
    )
    @pytest.mark.parametrize(
        "sent", [b"GET / HTTP/1.1\r\n\r\n", b"nonsense\r\n", b"POST /"], ids=["no-such-method", "bad-line", "no-version"]
    )
    def test_the_stdlibs_own_refusal_to_a_client_that_has_left(self, tmp_path, capsys, sent, fault):
        assert self._printed(a_comparer(tmp_path)[0], StandInConnection(sent, on_write=fault), capsys) == ""

    def test_real_clients_that_hang_up(self, tmp_path, capfd):
        server = make_server(("127.0.0.1", 0), a_comparer(tmp_path)[0])
        threading.Thread(target=server.serve_forever, args=(0.02,), daemon=True).start()
        linger = struct.pack("hh" if sys.platform == "win32" else "ii", 1, 0)
        for turn in range(60):
            client = socket.create_connection(server.server_address, timeout=5)
            client.sendall([b"POST /s HTTP/1.1\r\n", b"POST /", b"POST /s HTTP/1.1\r\n\r\n"][turn % 3])
            if turn % 2:
                time.sleep(0.005)
                client.setsockopt(socket.SOL_SOCKET, socket.SO_LINGER, linger)
            client.close()
        time.sleep(1)
        server.shutdown()
        server.server_close()
        assert capfd.readouterr().err == ""


class TestMain:
    def test_the_entry_point_hands_serve_what_it_parsed(self, tmp_path):
        seen = {}

        def run(bind, senders, baseline):
            seen.update(bind=bind, senders=senders, baseline=baseline)

        code = main(
            ["--bind", "10.0.0.2:8100", "--sender", "a", "--sender", "b",
             "--baseline", str(tmp_path / "b.json")],
            run=run,
        )
        assert code == 0
        assert seen == {
            "bind": ("10.0.0.2", 8100),
            "senders": ["a", "b"],
            "baseline": tmp_path / "b.json",
        }

    def test_the_bind_defaults_to_loopback(self, tmp_path):
        seen = {}
        main(["--sender", "a", "--baseline", str(tmp_path / "b.json")],
             run=lambda bind, *_: seen.update(bind=bind))
        assert seen["bind"] == ("127.0.0.1", 8100)

    @pytest.mark.parametrize("bind", ["8100", ":8100", "host:", "host:port", "host:70000"])
    def test_a_bind_that_is_not_host_and_port_is_refused(self, tmp_path, bind):
        with pytest.raises(SystemExit) as caught:
            main(["--bind", bind, "--sender", "a", "--baseline", str(tmp_path / "b.json")],
                 run=lambda *_: None)
        assert caught.value.code == 2

    def test_a_sender_is_required(self, tmp_path):
        with pytest.raises(SystemExit):
            main(["--baseline", str(tmp_path / "b.json")], run=lambda *_: None)
