# Fork patches (davidwcl92/plugins)

Base: cursor/plugins @ 6e5454d (pstack 0.15.51). Branch: `agent/autonomo`. Only `harness/pstack/claude-code/` (the copy Claude Code installs) is patched. `pstack/` is left as upstream.

Audited 2026-12-20. Re-review these files on every upstream sync.

| File | Change |
|---|---|
| `skills/make-bot-ui/` | Removed (Cursor-only, `curl \| sudo sh`, open port). References removed from README, guide 09, poteto-help. |
| `skills/poteto-mode/worker.md` | Line 7 rewritten: stop list + `NEEDS_HUMAN` protocol + untrusted-author rule (trusted login: `davidwcl92`). |
| `skills/principle-never-block-on-the-human/SKILL.md` | Rewritten: "if a rule says call the human, call the human". |
| `skills/poteto-mode/SKILL.md` | Autonomy section rewritten (overrides never lift the stop list); default models Sonnet; Opus after two failed Sonnet attempts, or up front for architecture/security/auth/payments/concurrency/multi-file. |
| `skills/poteto-mode/playbooks/{shipping,autopilot-full,worktree-cleanup,autonomous-run}.md` | Fork guard banner at the top. |
| `skills/setup-pstack/SKILL.md` | `disable-model-invocation: true` (was the only auto-invocable skill; writes `~/.claude/rules`). |
| `skills/guard-check/` | **New.** Per-project checklist: hooks, branch `agent/autonomo`, env ignore, credentials, default-branch protection, usage ceilings. |
| `guard/` (repo root) | **New.** `guard.py` (PreToolUse hook: push/merge to protected branches, force-push, `gh api` merges, tamper protection, `/usage` budget gate) and `settings-snippet.json`. The live copy is under `~/.claude/pstack/`. Two one-time human approvals, created outside the agent session (valid 10 min): `approve-main` (push or merge to protected branches) and `approve-guard` (commands that touch the guard files). `guard/test_guard.py` tests both. |

Not enforceable from the plugin: the GitHub ruleset (unavailable on a private repo on the free plan) and the weekly upstream check (a scheduled routine).
