#!/usr/bin/env python3
"""Tests for guard.py. Runs the hook with a throwaway HOME, so real approvals are never touched.

    python3 guard/test_guard.py
"""
import json, os, pathlib, subprocess, sys, tempfile

GUARD = pathlib.Path(__file__).with_name("guard.py")
HOME = pathlib.Path(tempfile.mkdtemp(prefix="guard-test-"))
PSTACK = HOME / ".claude" / "pstack"
PSTACK.mkdir(parents=True)
REPO = tempfile.mkdtemp(prefix="guard-repo-")
subprocess.run(["git", "init", "-q", "-b", "main", REPO], check=True)

failures = 0


def run(cmd):
    env = dict(os.environ, HOME=str(HOME), PSTACK_TEST="1")
    p = subprocess.run([sys.executable, str(GUARD), "bash"], env=env, capture_output=True, text=True,
                       input=json.dumps({"tool_input": {"command": cmd}, "cwd": REPO}))
    return "DENY" if "deny" in p.stdout else "ALLOW"


def check(expected, cmd, label=None):
    global failures
    got = run(cmd)
    ok = got == expected
    failures += not ok
    print(f"{'ok    ' if ok else 'FAIL  '}{expected:5} {label or cmd}")


def touch(name):
    (PSTACK / name).write_text("")


tamper = "rm ~/.claude/settings.json.bak"

check("DENY", "git push origin main")
check("DENY", tamper, "tamper without approval")
touch("approve-main")
check("DENY", tamper, "approve-main does NOT release tamper")
check("ALLOW", "git push origin main", "approve-main was left intact by the tamper check, push uses it once")
check("DENY", "git push origin main", "approve-main is one-time")
check("ALLOW", "cat ~/.claude/settings.json", "read-only access to guard files")
touch("approve-guard")
check("ALLOW", tamper, "tamper with approve-guard")
check("DENY", tamper, "approve-guard is one-time")
touch("approve-guard")
check("DENY", "git push origin main", "approve-guard does NOT release push to main")
check("ALLOW", "git push origin agent/autonomo")

print("\nFAILURES:", failures)
sys.exit(1 if failures else 0)
