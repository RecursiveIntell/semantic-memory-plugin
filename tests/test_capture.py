import json, os, sys, tempfile
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "plugin-provider", "semantic-memory"))
import capture as cap


def test_extraction_picks_durable_statements():
    cands = cap.extract_candidates("I prefer cargo test over pytest for this repo", "Sure, noted.")
    assert len(cands) == 1
    assert cands[0]["namespace"] == "conversation"
    assert "cargo test" in cands[0]["content"]


def test_extraction_picks_user_reference():
    cands = cap.extract_candidates("the user decided to standardize on rust 1.90", "ok")
    assert len(cands) == 1


def test_extraction_ignores_smalltalk():
    assert cap.extract_candidates("ok thanks", "sure!") == []


def test_extraction_ignores_questions():
    assert cap.extract_candidates("do you prefer tabs or spaces?", "spaces") == []


def test_dedupe_repeated_statements():
    a = cap.extract_candidates("I prefer vim bindings", "noted")
    b = cap.extract_candidates("I prefer vim bindings", "noted again")
    assert a and b
    assert a[0]["content_hash"] == b[0]["content_hash"]


def test_queue_flush_calls_add_fact(monkeypatch=None):
    calls = []
    class FakeMcp:
        def tool_call(self, name, args):
            calls.append((name, args))
            return {"content": [{"type": "text",
                    "text": json.dumps({"ok": True, "fact_id": "f1", "receipt": {"receipt_id": "r1", "operation": "append", "namespace": "conversation"}})}]}
    q = cap.CaptureQueue(mcp_factory=lambda: FakeMcp(), flush_turns=2)
    q.sync_turn("I prefer the blue theme", "noted", "s1")
    assert calls == []  # queue holds until flush_turns
    q.sync_turn("The build process uses make, not cargo", "ok", "s1")
    flushed = [c for c in calls if c[0] == "sm_add_fact"]
    assert flushed, "flush after 2 turns expected"
    nss = [a.get("namespace") for _n, a in flushed]
    assert all(ns == "conversation" for ns in nss)


def test_fail_open_bad_mcp():
    def bad_factory():
        raise RuntimeError("down")
    q = cap.CaptureQueue(mcp_factory=bad_factory, flush_turns=1)
    q.sync_turn("I prefer tea", "ok", "s")
    # no exception; queued statement retained (re-held)


def _successful_append():
    return {"isError": False, "structuredContent": {
        "ok": True, "fact_id": "f1", "receipt": {
            "receipt_id": "r1", "operation": "append", "namespace": "conversation",
        },
    }}


def test_capture_rejects_false_or_ambiguous_acknowledgments():
    valid = _successful_append()
    outcomes = [
        None, {}, {"structuredContent": {"ok": False}},
        dict(valid, isError=True),
        {"structuredContent": dict(valid["structuredContent"], receipt=None)},
        {"structuredContent": {}, "content": [
            {"type": "text", "text": json.dumps(valid["structuredContent"])}
        ]},
        {"structuredContent": dict(valid["structuredContent"], receipt={
            "receipt_id": "r1", "operation": "append", "namespace": "other",
        })},
    ]
    for outcome in outcomes:
        class FakeMcp:
            def tool_call(self, _name, _args):
                return outcome
        q = cap.CaptureQueue(lambda: FakeMcp(), flush_turns=1)
        assert q.sync_turn("I prefer the blue theme", "") == 0, outcome
        assert q.pending() == 1, outcome


def test_capture_retries_lost_reply_with_same_key():
    from mcp_client import McpClient
    from unittest.mock import patch

    sent = []
    commits = {}
    class Reply:
        def __enter__(self):
            return self
        def __exit__(self, *_):
            return None
        def read(self):
            return b'data: ' + json.dumps({
                "jsonrpc": "2.0", "id": 2, "result": _successful_append(),
            }).encode() + b'\n\n'

    def fake_urlopen(request, **_kwargs):
        args = json.loads(request.data)["params"]["arguments"]
        key = args["idempotency_key"]
        sent.append(args)
        if key not in commits:
            commits[key] = args
            raise TimeoutError("fixture: reply lost after commit")
        assert commits[key] == args
        return Reply()

    q = cap.CaptureQueue(lambda: McpClient("http://unused.invalid"), flush_turns=1)
    with patch("mcp_client._urlopen", fake_urlopen):
        assert q.sync_turn("I prefer the blue theme", "") == 0
        assert q.pending() == 1
        assert q.flush() == 1
    assert q.pending() == 0
    assert len(commits) == 1
    assert len(sent) == 2 and sent[0] == sent[1]


def test_partial_batch_counts_only_acknowledged_items():
    seen = []
    class FakeMcp:
        def tool_call(self, _name, args):
            seen.append(args)
            if args["content"] == "I prefer the blue theme":
                return {"isError": True}
            return _successful_append()
    q = cap.CaptureQueue(lambda: FakeMcp(), flush_turns=99)
    for value in ("green", "blue", "red"):
        q.sync_turn(f"I prefer the {value} theme", "")
    assert q.flush() == 1
    assert q.pending() == 2
    assert q.flush() == 1
    assert q.pending() == 1
    assert seen[0]["idempotency_key"] != seen[1]["idempotency_key"]
    assert seen[1]["idempotency_key"] == seen[3]["idempotency_key"]


if __name__ == "__main__":
    ns = dict(globals())
    tests = [(k, v) for k, v in ns.items() if k.startswith("test_") and callable(v)]
    failed = []
    for name, fn in tests:
        try:
            fn()
            print("PASS", name)
        except Exception as e:
            failed.append(name)
            print("FAIL", name, e)
    print(f"\n{len(tests) - len(failed)}/{len(tests)} passed")
    sys.exit(1 if failed else 0)