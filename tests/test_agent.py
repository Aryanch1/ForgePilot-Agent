"""ForgePilot engine tests. Author: Aryanmouli Cherupalli."""

import os
import sys
from datetime import datetime, timedelta

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "desktop"))
from agent import blank_state, handle  # noqa: E402

NOW = datetime(2026, 12, 21, 9, 30)  # Monday


def run(state, command, now=NOW):
    return handle(state, command, now=now, mode="demo")


def test_help_lists_commands():
    result = run(blank_state(), "help")
    assert "explain:" in result["reply"]
    assert "approvals" in result["reply"]


def test_explain_python():
    state = blank_state()
    result = run(state, "explain: import os\n\ndef greet(name):\n    for i in range(3):\n        print(name)\n    return name")
    assert "Language looks like: python" in result["reply"]
    assert "greet" in result["reply"]
    assert "Loops: 1" in result["reply"]
    assert state["stats"]["explains"] == 1


def test_explain_javascript():
    result = run(blank_state(), "explain: const add = (a, b) => { return a + b; };")
    assert "javascript" in result["reply"]


def test_review_flags_secret_and_redacts():
    secret = "sk-live-1234567890abcdef"
    code = f"api_key = '{secret}'\ntry:\n    risky()\nexcept:\n    pass"
    result = run(blank_state(), "review: " + code)
    assert "critical" in result["reply"]
    assert "bare except" in result["reply"]
    assert secret not in result["reply"]
    assert "Verified by recount" in result["reply"]


def test_review_clean_code_scores_high():
    result = run(blank_state(), "review: def add(a, b):\n    return a + b")
    assert "Score: 100/100" in result["reply"]


def test_review_mutable_default_and_none_compare():
    code = "def f(items=[]):\n    if items == None:\n        return []\n    return items"
    result = run(blank_state(), "review: " + code)
    assert "mutable default" in result["reply"]
    assert "is not" in result["reply"]


def test_review_eval_and_todo_and_long_line():
    code = "x = eval(user_input)  # TODO fix\n" + "y = " + "1 + " * 40 + "2"
    result = run(blank_state(), "review: " + code)
    assert "eval/exec" in result["reply"]
    assert "TODO/FIXME" in result["reply"]
    assert "very long line" in result["reply"]


def test_review_counts_in_briefing():
    state = blank_state()
    run(state, "review: def add(a, b):\n    return a + b")
    assert "Code reviews run so far: 1" in run(state, "briefing")["reply"]


def test_debug_keyerror():
    result = run(blank_state(), "debug: KeyError: 'email'")
    assert "KeyError" in result["reply"]
    assert ".get" in result["reply"]


def test_debug_traceback_paste():
    tb = "Traceback (most recent call last):\n  File 'app.py', line 3\nTypeError: unsupported operand"
    result = run(blank_state(), tb)
    assert "TypeError" in result["reply"]


def test_debug_unknown_is_honest():
    result = run(blank_state(), "debug: SomethingWeird happened at noon")
    assert "will not invent" in result["reply"]


def test_complexity_nested_loops():
    code = "for i in items:\n    for j in items:\n        print(i, j)"
    result = run(blank_state(), "complexity: " + code)
    assert "O(n^2)" in result["reply"]
    assert "estimate" in result["reply"]


def test_complexity_single_loop_and_constant():
    assert "O(n)" in run(blank_state(), "complexity: for i in items:\n    print(i)")["reply"]
    assert "O(1)" in run(blank_state(), "complexity: x = a + b")["reply"]


def test_complexity_branching_recursion():
    code = "def fib(n):\n    return fib(n - 1) + fib(n - 2)"
    assert "O(2^n)" in run(blank_state(), "complexity: " + code)["reply"]


def test_generate_validate_email_python_default():
    result = run(blank_state(), "write a function to validate email")
    assert "def validate_email" in result["reply"]


def test_generate_uses_remembered_language():
    state = blank_state()
    run(state, "remember my language is javascript")
    result = run(state, "write a function to validate email")
    assert "function validateEmail" in result["reply"]


def test_generate_unknown_is_labelled_skeleton():
    result = run(blank_state(), "write a function to teleport the database")
    assert "skeleton" in result["reply"]
    assert "NotImplementedError" in result["reply"]


def test_tests_for_signature():
    result = run(blank_state(), "tests for: def add(a, b):")
    assert "test_add_happy_path" in result["reply"]
    assert "edge_case" in result["reply"]
    assert "error_case" in result["reply"]


def test_git_undo_keep_changes():
    result = run(blank_state(), "git undo last commit keep changes")
    assert "git reset --soft HEAD~1" in result["reply"]
    assert "Risk: low" in result["reply"]
    assert "never runs git" in result["reply"]


def test_git_new_branch_named():
    result = run(blank_state(), "git create new branch feature-login")
    assert "git checkout -b feature-login" in result["reply"]


def test_destructive_git_gated_until_approval():
    state = blank_state()
    result = run(state, "git force push")
    assert "approval inbox" in result["reply"]
    assert "git push" not in result["reply"]
    approval_id = state["approvals"][0]["id"]
    listing = run(state, "approvals")["reply"]
    assert "git push" not in listing
    approved = run(state, f"approve {approval_id}")
    assert "git push --force-with-lease" in approved["reply"]
    assert "never runs commands" in approved["reply"]


def test_shell_request_gated_and_reject():
    state = blank_state()
    result = run(state, "run command rm -rf build")
    assert "approval inbox" in result["reply"]
    assert "rm -rf" not in result["reply"]
    approval_id = state["approvals"][0]["id"]
    rejected = run(state, f"reject {approval_id}")
    assert "Nothing was run" in rejected["reply"]
    assert state["approvals"][0]["status"] == "rejected"


def test_approval_edit_and_snooze():
    state = blank_state()
    run(state, "delete file old.log")
    approval_id = state["approvals"][0]["id"]
    run(state, f"edit {approval_id} rm old.log")
    assert state["approvals"][0]["command"] == "rm old.log"
    run(state, f"snooze {approval_id}")
    assert state["approvals"][0]["status"] == "pending"


def test_approval_expires_after_48_hours():
    state = blank_state()
    run(state, "git force push")
    later = NOW + timedelta(hours=49)
    result = run(state, "approvals", now=later)
    assert "empty" in result["reply"]
    assert state["approvals"][0]["status"] == "expired"


def test_regex_email_verified_by_running():
    result = run(blank_state(), "regex for email")
    assert "ada@example.com -> True" in result["reply"]
    assert "Verified: True" in result["reply"]


def test_regex_uuid_and_explain():
    assert "Verified: True" in run(blank_state(), "regex for uuid")["reply"]
    explained = run(blank_state(), r"explain regex ^\d{4}$")
    assert "any digit" in explained["reply"]


def test_memory_view_and_clear():
    state = blank_state()
    run(state, "remember my editor is VS Code")
    assert "editor: VS Code" in run(state, "what do you remember")["reply"]
    run(state, "forget everything")
    assert state["preferences"] == {}
    assert "No preferences" in run(state, "what do you remember")["reply"]


def test_reminder_tomorrow_and_done():
    state = blank_state()
    result = run(state, "remind me tomorrow to review the pull request")
    assert "review the pull request" in result["reply"]
    assert state["reminders"][0]["due"] == "2026-12-22"
    reminder_id = state["reminders"][0]["id"]
    run(state, f"done reminder {reminder_id}")
    assert state["reminders"][0]["done"] is True


def test_followup_lifecycle_and_briefing():
    state = blank_state()
    run(state, "follow up on the API refactor")
    assert "Open follow ups: 1" in run(state, "briefing")["reply"]
    followup_id = state["followups"][0]["id"]
    run(state, f"resolve follow up {followup_id}")
    assert "No open follow ups" in run(state, "follow ups")["reply"]


def test_demo_mode_never_invents():
    result = run(blank_state(), "what is the best database in the world")
    assert result["mode"] == "demo"
    assert "will not invent" in result["reply"]


def test_gemini_text_passes_through_live():
    result = handle(blank_state(), "explain closures", now=NOW,
                    gemini_text="A closure captures variables.", mode="live")
    assert result["mode"] == "live"
    assert "closure" in result["reply"]
