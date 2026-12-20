---
name: guard-check
description: "Check that the current project is covered by the agent guard: hooks, deny rules, working branch, .env ignore, git credentials, server-side protection of the default branch, usage ceilings. Reports gaps and fixes the safe ones. Use for /guard-check."
disable-model-invocation: true
---

# Guard check

Run this at the start of work in any project the guard has not covered yet. Print a table with `ok`, `gap` or `unknown` per item. Fix only what is marked **auto**. Everything else is `NEEDS_HUMAN`.

The operator's GitHub login is `davidwcl92`. Work happens on `agent/autonomo` (or the branch the operator names). The agent never merges or pushes to `main`, `master` or the default branch.

## Checks

1. **Hooks installed (user scope).** `~/.claude/pstack/guard.py` exists, and `~/.claude/settings.json` has both `PreToolUse` hooks (`Bash`, `Agent|Task`) and the deny list from `guard/settings-snippet.json` in the fork. Read them with `Read`. If anything is missing: `NEEDS_HUMAN`. The guard cannot and must not edit its own settings, so give the operator the exact steps.
2. **Hook really blocks.** With `PSTACK_TEST=1`, pipe `{"tool_input":{"command":"git push origin main"},"cwd":"<repo>"}` to `python3 ~/.claude/pstack/guard.py bash`. The output must contain `"permissionDecision": "deny"`.
3. **Working branch (auto).** `git fetch origin`. Default branch: `git symbolic-ref --short refs/remotes/origin/HEAD`.
   - Missing `agent/autonomo`: `git switch -c agent/autonomo origin/<default>`.
   - Present: `git merge origin/<default>`. Never rebase. On conflict stop with `NEEDS_HUMAN`.
   - Pushing the working branch is allowed.
4. **Secrets not trackable.** `git check-ignore -q` must succeed for `.env`, `.env.local`, `.env.production`, and `.env.example` must not be ignored. List suspicious untracked files with `git ls-files --others --exclude-standard | grep -iE '\.env|\.pem|\.key|credentials|secret'`. Never print values. Editing `.gitignore` is `NEEDS_HUMAN`.
5. **Credentials.** `gh auth status` must show `davidwcl92`. Report the remote protocol from `git remote -v`. An SSH remote means pushes use the operator's personal key instead of a scoped token: report `gap`.
6. **Server-side protection of the default branch.** `gh api repos/{owner}/{repo}/rulesets`.
   - HTTP 403 "Upgrade to GitHub Pro": private repo on a free plan. There is no server-side protection. Report `gap: only the local hook protects the default branch`. Options for the operator: GitHub Pro, a public repo, or an agent working from a fork owned by a bot account.
   - Call works and no ruleset exists: with the operator's go-ahead, create it with `gh api -X POST repos/{owner}/{repo}/rulesets --input <skill dir>/ruleset-default-branch.json`. It needs 1 approving review and allows no bypass. Warn that the operator cannot approve their own PRs.
7. **Usage ceilings.** Run `claude -p "/usage"` once. Report the session and week percentages and the ceilings in `~/.claude/pstack/config.json` (defaults: session 85%, week 70%).

## Rules

- A `NEEDS_HUMAN` from the guard is final. Do not look for another command that does the same thing, and do not edit the guard, its settings, or the approval file.
- The one-time approval is a file the operator creates outside the agent session. Never suggest it as part of the agent's own plan.
