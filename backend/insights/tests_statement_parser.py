"""
Statement parsing in chunks (insights.services.claude_service.ClaudeService).

A 5-page I&M statement failed with "Could not parse statement structure."
because one reply had to hold every row and was cut off at the output cap.
PDFs are now read a few pages at a time, and a chunk that's still too long
is split in half and retried.
"""
import io
import json
from types import SimpleNamespace

import pypdf
from django.test import SimpleTestCase

from insights.services import claude_service as cs


def _pdf(pages):
    writer = pypdf.PdfWriter()
    for _ in range(pages):
        writer.add_blank_page(width=200, height=200)
    buf = io.BytesIO()
    writer.write(buf)
    return buf.getvalue()


class _FakeStream:
    def __init__(self, message):
        self.message = message

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def get_final_message(self):
        return self.message


class _FakeMessages:
    """Answers each call from `script`: a list of (stop_reason, payload dict or None)."""

    def __init__(self, script):
        self.script = list(script)
        self.calls = []

    def stream(self, **kwargs):
        self.calls.append(kwargs)
        stop, payload = self.script.pop(0)
        text = json.dumps(payload) if payload is not None else '{"rows": [["2026-05-0'
        return _FakeStream(SimpleNamespace(stop_reason=stop, content=[SimpleNamespace(type="text", text=text)]))


def _service(script):
    service = object.__new__(cs.ClaudeService)
    service.model = "test-model"
    service.client = SimpleNamespace(messages=_FakeMessages(script))
    return service


def _part(rows, **header):
    return {"bank_name": header.get("bank"), "currency": header.get("currency"), "account_holder": None,
            "period": header.get("period", {}), "rows": rows}


class ChunkedStatementParserTests(SimpleTestCase):
    def test_five_pages_are_read_in_two_chunks_and_merged(self):
        service = _service([
            ("end_turn", _part([["2026-05-07 00:00:00", "MPESA Payment", 0, 2900, 849.05, None]],
                               bank="I&M Bank", currency="KES", period={"from": "2026-05-01", "to": "2026-08-31"})),
            ("end_turn", _part([["2026-11-25 00:00:00", "RTGS SAFARICOM", "51,595.50", 0, 52438.66, "RT1"]],
                               period={"from": "2026-09-01", "to": "2026-12-03"})),
        ])
        out = service.parse_statement(_pdf(5), "application/pdf")
        self.assertEqual(len(service.client.messages.calls), 2)
        self.assertEqual(out["bank_name"], "I&M Bank")
        self.assertEqual(out["period"], {"from": "2026-05-01", "to": "2026-12-03"})
        self.assertEqual([t["paid_in"] for t in out["transactions"]], [0.0, 51595.5])
        self.assertEqual(out["transactions"][1]["receipt"], "RT1")

    def test_a_cut_off_chunk_is_split_and_retried(self):
        service = _service([
            ("max_tokens", None),                                       # pages 1-3: too long
            ("end_turn", _part([["2026-05-01 00:00:00", "a", 10, 0, 10, None]])),   # page 1
            ("end_turn", _part([["2026-05-02 00:00:00", "b", 0, 5, 5, None]])),     # pages 2-3
        ])
        out = service.parse_statement(_pdf(3), "application/pdf")
        self.assertEqual(len(service.client.messages.calls), 3)
        self.assertEqual([t["details"] for t in out["transactions"]], ["a", "b"])

    def test_balance_lines_without_amounts_are_skipped(self):
        service = _service([("end_turn", _part([
            ["2026-05-01 00:00:00", "B/F", 0, 0, 3749.05, None],
            ["2026-05-07 00:00:00", "MPESA Payment", 0, 2900, 849.05, None],
        ]))])
        out = service.parse_statement(_pdf(1), "application/pdf")
        self.assertEqual(len(out["transactions"]), 1)

    def test_long_text_is_chunked_not_truncated(self):
        service = _service([("end_turn", _part([])), ("end_turn", _part([]))])
        line = "x" * 100
        service.parse_statement_from_text("\n".join([line] * 200))   # ~20k chars > one chunk
        sent = "".join(c["messages"][0]["content"][0]["text"] for c in service.client.messages.calls)
        self.assertEqual(len(service.client.messages.calls), 2)
        self.assertEqual(sent.count(line), 200)
