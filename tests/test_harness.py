import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import harness


def test_safe_path_blocks_escape_and_secrets(tmp_path):
    for bad in ["../outside.txt", ".env", "keys/private.pem"]:
        try:
            harness.safe_path(tmp_path, bad)
            raise AssertionError(f"{bad} should be blocked")
        except harness.HarnessError:
            pass


def test_replace_requires_exact_match(tmp_path):
    (tmp_path / "a.txt").write_text("hello world")
    assert "replaced" in harness.do_replace(tmp_path, "a.txt", "world", "boss")
    assert (tmp_path / "a.txt").read_text() == "hello boss"


def test_full_loop_with_fake_model(tmp_path):
    (tmp_path / "a.txt").write_text("old")
    replies = iter([
        json.dumps({"action": "read", "path": "a.txt"}),
        json.dumps({"action": "replace", "path": "a.txt", "old": "old", "new": "new"}),
        json.dumps({"action": "run_check"}),
        json.dumps({"action": "done", "summary": "changed a.txt, check passed"}),
    ])
    result = harness.run(tmp_path, "change old to new", "grep -q new a.txt", 10,
                         lambda msgs: next(replies))
    assert result["done"] is True
    assert (tmp_path / "a.txt").read_text() == "new"
