#!/usr/bin/env python3
"""Contract tests for the Python-to-Rust receipts bridge."""
from __future__ import annotations

import json
import pathlib
import tempfile
import unittest
from unittest import mock

from wisp import proof_core


class ReceiptsBridgeTest(unittest.TestCase):
    def test_unavailable_without_core_binary(self):
        with mock.patch.object(proof_core, "core_binary", return_value=None):
            with self.assertRaises(proof_core.ProofCoreUnavailable):
                proof_core.receipts({"cmd": "receipts"}, "/tmp/trace.jsonl")

    def test_passes_compact_query_and_trace_path(self):
        with tempfile.TemporaryDirectory() as td:
            trace = pathlib.Path(td) / "trace.jsonl"
            trace.write_text("")
            with mock.patch.object(proof_core, "core_binary",
                                   return_value=pathlib.Path("/fake/wispd")), \
                    mock.patch.object(
                        proof_core, "run_core",
                        return_value=(0, '{"ok": true, "receipts": []}', "")) as run:
                out = proof_core.receipts(
                    {"cmd": "receipt", "turn": "t1"}, trace, timeout=3.5)
        self.assertEqual(out, {"ok": True, "receipts": []})
        binary, args, payload, timeout = run.call_args.args
        self.assertEqual(binary, pathlib.Path("/fake/wispd"))
        self.assertEqual(args, ["receipts", "--path", str(trace)])
        self.assertEqual(payload, '{"cmd":"receipt","turn":"t1"}')
        self.assertEqual(timeout, 3.5)

    def test_nonzero_exit_reports_last_error_line(self):
        with mock.patch.object(proof_core, "core_binary",
                               return_value=pathlib.Path("/fake/wispd")), \
                mock.patch.object(proof_core, "run_core",
                                  return_value=(2, "", "first\nlast line\n")):
            with self.assertRaises(proof_core.ProofCoreError) as ctx:
                proof_core.receipts({"cmd": "receipts"}, "/tmp/trace.jsonl")
        self.assertEqual(str(ctx.exception), "last line")

    def test_invalid_json_and_missing_envelope_are_errors(self):
        with mock.patch.object(proof_core, "core_binary",
                               return_value=pathlib.Path("/fake/wispd")):
            for output in ("not json", "[]", '{"receipts": []}'):
                with self.subTest(output=output):
                    with mock.patch.object(proof_core, "run_core",
                                           return_value=(0, output, "")):
                        with self.assertRaises(proof_core.ProofCoreError):
                            proof_core.receipts({"cmd": "receipts"}, "/tmp/trace.jsonl")

    def test_real_core_reads_a_trace_when_binary_is_built(self):
        if proof_core.core_binary() is None:
            self.skipTest("wispd proof core binary is not built")
        events = [
            {"ts": "2026-12-28T10:00:00Z", "turn": "t1", "step": "observe",
             "kind": "act", "ms": 20,
             "data": {"detail": "Active window: Write report"}},
            {"ts": "2026-12-28T10:00:01Z", "turn": "t1", "step": "proof",
             "kind": "act", "ms": 10,
             "data": {"checks": ['shows "Saved"'],
                      "labels": ['shows "Saved"'], "holds": [True],
                      "new": [True], "passed": True}},
            {"ts": "2026-12-28T10:00:02Z", "turn": "t1", "step": "engine_receipt",
             "kind": "engine", "ms": 2,
             "data": {"receipt": {"turn_id": "t1", "task": "save the report",
                                  "status": "completed",
                                  "summary": "Saved report."}}},
        ]
        with tempfile.TemporaryDirectory() as td:
            trace = pathlib.Path(td) / "trace.jsonl"
            trace.write_text("\n".join(json.dumps(e) for e in events) + "\n")
            listed = proof_core.receipts({"cmd": "receipts"}, trace)
            self.assertTrue(listed["ok"], listed)
            self.assertEqual(len(listed["receipts"]), 1)
            summary = listed["receipts"][0]
            self.assertEqual(summary["status"], "done")
            self.assertEqual(summary["evidence_excerpt"], 'shows "Saved"')
            detail = proof_core.receipts({"cmd": "receipt", "turn": "t1"}, trace)
            self.assertTrue(detail["ok"], detail)
            receipt = detail["receipt"]
            self.assertEqual(receipt["status"], "done")
            self.assertEqual(len(receipt["steps"]), 3)
            self.assertIn("Proof passed", receipt["steps"][1]["detail"])
            missing = proof_core.receipts(
                {"cmd": "receipt", "turn": "missing"}, trace)
            self.assertEqual(missing, {
                "ok": False,
                "error": "No trace steps were recorded for turn missing.",
            })
            absent = proof_core.receipts(
                {"cmd": "receipts"}, pathlib.Path(td) / "none.jsonl")
            self.assertEqual(absent, {
                "ok": False, "error": "Trace file not found.",
            })


if __name__ == "__main__":
    unittest.main()
