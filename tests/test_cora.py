import tempfile
from pathlib import Path
import os
import json
from cora.auditor import get_git_status_info, build_audit_prompt, build_review_prompt, save_report
from cora.engine import discover_models, get_hardware_specs, load_all_profiles, pick_best_default_model
from cora.vault import SessionManager, create_checkpoint, rollback_checkpoint, list_sessions, log_event, list_checkpoints
from cora.cli import parse_exact_command, resolve_indexed_choice

def test_profiles_load():
    profiles = load_all_profiles()
    assert len(profiles) >= 7
    assert "cf_web" in profiles
    assert profiles["founder_comms"]["output_mode"] == "prose"

def test_hardware_and_models():
    hw = get_hardware_specs()
    assert hw["ram_gb"] > 0
    assert hw["backend"] in ("gpu", "cpu")
    models = discover_models()
    assert isinstance(models, dict)
    if models:
        best = pick_best_default_model(models, hw)
        assert best in models

def test_git_status_non_git():
    with tempfile.TemporaryDirectory() as tmp:
        info = get_git_status_info(tmp)
        assert info["is_git"] is False
        assert info["branch"] == "no-git"

def test_vault_checkpoint_and_rollback():
    with tempfile.TemporaryDirectory() as tmp:
        sample = Path(tmp) / "hello.txt"
        sample.write_text("v1", encoding="utf-8")
        snap = create_checkpoint(tmp, "unit-test")
        sample.write_text("v2-broken", encoding="utf-8")
        ok, _ = rollback_checkpoint(tmp, snap["timestamp"])
        assert ok is True
        assert sample.read_text(encoding="utf-8") == "v1"

def test_session_manager():
    with tempfile.TemporaryDirectory() as tmp:
        sm = SessionManager(tmp)
        sm.record_turn("main", "cora_dev", "gemma-4-26b", "test prompt", "test response", "20260101-000000")
        assert "test prompt" in sm.build_resume_context()

def test_project_handoff():
    import tempfile
    from cora.handoff import generate_handoff_doc
    with tempfile.TemporaryDirectory() as tmp:
        (Path(tmp) / "app.py").write_text("print('hi')", encoding="utf-8")
        out_path, content = generate_handoff_doc(active_repo=tmp, active_role="cf_web", copy_to_clipboard=False)
        assert out_path.exists()
        assert "Quick Takeover Prompt" in content
        assert "app.py" in content

def test_auditor_prompts():
    with tempfile.TemporaryDirectory() as tmp:
        audit_p = build_audit_prompt(str(tmp), "main", "test_role")
        assert "Run a READ-ONLY technical & operational audit" in audit_p
        
        review_p = build_review_prompt(str(tmp), "main", "test_role")
        assert "Run a READ-ONLY pre-commit code & security review" in review_p

def test_cli_parsing():
    # Test parse_exact_command
    assert parse_exact_command("/project my_path") == ("/project", "my_path")
    assert parse_exact_command("/role") == ("/role", "")
    assert parse_exact_command("audit") == ("audit", "")
    assert parse_exact_command("  /git branch main  ") == ("/git", "branch main")
    assert parse_exact_command("some random text") == (None, "some random text")

    # Test resolve_indexed_choice
    items = ["a", "b", "c"]
    assert resolve_indexed_choice("1", items) == "a"
    assert resolve_indexed_choice("2", items) == "b"
    assert resolve_indexed_choice("3", items) == "c"
    assert resolve_indexed_choice("4", items) is None
    
    items_obj = [{"key": "k1", "name": "N1"}, {"key": "k2", "name": "N2"}]
    assert resolve_indexed_choice("1", items_obj, lambda x: x["key"]) == {"key": "k1", "name": "N1"}
    assert resolve_indexed_choice("k2", items_obj, lambda x: x["key"]) == {"key": "k2", "name": "N2"}

def test_help_and_commands():
    from cora.cli import KNOWN_COMMANDS, parse_exact_command
    assert "/help" in KNOWN_COMMANDS
    assert parse_exact_command("/help") == ("/help", "")
    assert parse_exact_command("/Users/il0g/test.py") == (None, "/Users/il0g/test.py")

def test_batch_queue_and_report():
    import tempfile
    from cora.batch import create_batch_queue, parse_queue_lines, write_batch_report
    tasks = parse_queue_lines(
        ["1. [wp_security] Harden xmlrpc", "[cora_dev] Add tests", "Fix typo"],
        default_role="cf_web",
        valid_roles={"cf_web", "wp_security", "cora_dev"},
    )
    assert len(tasks) == 3
    assert tasks[0]["role"] == "wp_security"
    assert tasks[2]["role"] == "cf_web"
    with tempfile.TemporaryDirectory() as tmp:
        q = create_batch_queue(tmp, tasks)
        q["items"][0]["status"] = "DONE"
        q["items"][1]["status"] = "FAILED"
        q["items"][1]["snapshot"] = "20261222-050000"
        q["items"][1]["error_detail"] = "Timeout"
        rpath = write_batch_report(tmp, q)
        rep = rpath.read_text(encoding="utf-8")
        assert "Selective Rollback Tracker" in rep
        assert "20261222-050000" in rep

def test_no_unawaited_menu_ask():
    from pathlib import Path
    import re
    src = Path("src/cora/cli.py").read_text(encoding="utf-8")
    unawaited = re.findall(r"(?<!async def )(?<!await )\bmenu_ask\(", src)
    assert unawaited == [], f"Found unawaited menu_ask calls: {unawaited}"
