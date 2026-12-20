#!/usr/bin/env python3
"""pstack guard: PreToolUse hook.

  guard.py bash    -> blocks push/merge to main|master|default branch, force-push,
                      merges via gh api, and tampering with the guard itself.
  guard.py budget  -> blocks spawning subagents when /usage is above the limits.

A block is a deny whose reason starts with NEEDS_HUMAN. The human lifts one block
out of band by creating ~/.claude/pstack/approve-main (valid 10 min, used once).
"""
import json, os, pathlib, re, shlex, subprocess, sys, time

HOME = pathlib.Path.home()
DIR = HOME / ".claude" / "pstack"
APPROVE = DIR / "approve-main"
APPROVE_GUARD = DIR / "approve-guard"
LOG = DIR / "guard.log"
USAGE_CACHE = DIR / "usage-cache.json"
CONFIG = DIR / "config.json"
APPROVAL_TTL = 600
STATIC_PROTECTED = {"main", "master"}
READ_ONLY = {"cat", "ls", "head", "tail", "grep", "rg", "jq", "stat", "wc", "diff", "file"}
OPERATORS = {"&&", "||", ";", ";;", "|", "&", "(", ")", "<", ">", ">>", "<<"}


def log(msg):
    try:
        DIR.mkdir(parents=True, exist_ok=True)
        with open(LOG, "a") as f:
            f.write(f"{time.strftime('%Y-%m-%dT%H:%M:%S')} {msg}\n")
    except OSError:
        pass


def emit_deny(reason, hint=None):
    log("DENY " + reason)
    try:
        if os.environ.get("PSTACK_TEST"):
            raise RuntimeError

        subprocess.run(
            ["osascript", "-e",
             'display notification "O agente precisa de você (ver a sessão)." with title "pstack: NEEDS_HUMAN"'],
            timeout=5, capture_output=True)
    except Exception:
        pass
    print(json.dumps({"hookSpecificOutput": {
        "hookEventName": "PreToolUse",
        "permissionDecision": "deny",
        "permissionDecisionReason": "NEEDS_HUMAN: " + reason
        + " Pare, não tente contornar, e avise o operador. "
        + (hint or "Ele libera uma única vez criando ~/.claude/pstack/approve-main fora desta sessão.")}}))
    sys.exit(0)


def run(args, cwd, timeout=20):
    try:
        r = subprocess.run(args, cwd=cwd or None, capture_output=True, text=True, timeout=timeout)
        return r.returncode, r.stdout.strip()
    except Exception:
        return 1, ""


def protected_branches(cwd):
    names = set(STATIC_PROTECTED)
    rc, out = run(["git", "symbolic-ref", "--short", "refs/remotes/origin/HEAD"], cwd)
    if rc == 0 and out.startswith("origin/"):
        names.add(out[len("origin/"):])
    return names


def current_branch(cwd):
    rc, out = run(["git", "rev-parse", "--abbrev-ref", "HEAD"], cwd)
    return out if rc == 0 else None


def approval_valid(path=None):
    path = path or APPROVE
    try:
        if time.time() - path.stat().st_mtime <= APPROVAL_TTL:
            path.unlink()
            log(f"ALLOW with human approval ({path.name})")
            return True
        path.unlink()
    except OSError:
        pass
    return False


def need(reason):
    if approval_valid():
        return
    emit_deny(reason)


def need_guard(reason):
    """Tamper protection: released only by the separate one-time file approve-guard."""
    if approval_valid(APPROVE_GUARD):
        return
    emit_deny(reason, hint="Ele libera uma única vez, depois de conferir o comando, criando "
                           "~/.claude/pstack/approve-guard fora desta sessão (vale 10 min).")


def eval_push(args, cwd):
    for a in args:
        if a in ("-f", "--force", "--force-if-includes", "--all", "--mirror", "--delete", "-d", "--prune") \
                or a.startswith("--force-with-lease") or re.fullmatch(r"-[a-zA-Z]*f[a-zA-Z]*", a):
            need(f"git push com `{a}` (force, delete ou várias refs).")
    pos = [a for a in args if not a.startswith("-")]
    refspecs = pos[1:]
    prot = protected_branches(cwd)
    targets = []
    if not refspecs:
        cb = current_branch(cwd)
        if cb is None:
            need("não consegui determinar a branch do `git push`.")
        targets.append(cb)
    for spec in refspecs:
        if spec.startswith("+"):
            need("git push com refspec forçado (+).")
        dst = spec.split(":", 1)[1] if ":" in spec else spec
        if spec.startswith(":"):
            need("git push que apaga uma ref remota.")
        dst = re.sub(r"^refs/heads/", "", dst)
        if dst == "HEAD":
            dst = current_branch(cwd) or "?"
        targets.append(dst)
    for t in targets:
        if t in prot or t == "?":
            need(f"git push para `{t}` (branch protegida).")


def gh_flag_value(args, names):
    for i, a in enumerate(args):
        if a in names and i + 1 < len(args):
            return args[i + 1]
        for n in names:
            if a.startswith(n + "="):
                return a.split("=", 1)[1]
    return None


def eval_pr_merge(args, cwd):
    if "--admin" in args:
        need("gh pr merge --admin.")
    pos = [a for a in args if not a.startswith("-")]
    repo = gh_flag_value(args, ("-R", "--repo"))
    # values of flags like --body would pollute pos; keep only a plausible pr ref
    pr = next((p for p in pos if re.fullmatch(r"\d+|https?://\S+|[\w./-]+", p)), None)
    cmd = ["gh", "pr", "view"] + ([pr] if pr else []) + (["-R", repo] if repo else []) \
        + ["--json", "baseRefName", "-q", ".baseRefName"]
    rc, base = run(cmd, cwd)
    if rc != 0 or not base:
        need("não consegui descobrir a branch base do PR em `gh pr merge`.")
    if base in protected_branches(cwd):
        need(f"merge de PR cuja base é `{base}` (branch protegida).")


def eval_api(text):
    if re.search(r"/pulls/[^\s/]+/merge\b|/merges\b|mergePullRequest|enablePullRequestAutoMerge", text) \
            or re.search(r"git/refs", text) and re.search(r"(-X|--method)[ =]*(PATCH|DELETE|POST|PUT)", text, re.I):
        need("merge ou escrita de refs via `gh api`.")


def strip_prefix(tokens):
    i = 0
    while i < len(tokens) and (re.fullmatch(r"[A-Za-z_]\w*=.*", tokens[i])
                               or tokens[i] in ("command", "builtin", "exec", "env", "nohup", "time", "xargs")):
        i += 1
    return tokens[i:]


def analyze_segment(tokens, cwd, depth):
    tokens = strip_prefix(tokens)
    if not tokens:
        return
    prog = os.path.basename(tokens[0])
    if prog in ("bash", "sh", "zsh") and "-c" in tokens:
        j = tokens.index("-c")
        if j + 1 < len(tokens):
            analyze(tokens[j + 1], cwd, depth + 1)
        return
    if prog == "eval":
        analyze(" ".join(tokens[1:]), cwd, depth + 1)
        return
    if prog == "git":
        i, c = 1, cwd
        while i < len(tokens) and tokens[i].startswith("-"):
            if tokens[i] == "-C" and i + 1 < len(tokens):
                c = tokens[i + 1]
                i += 2
            elif tokens[i] == "-c":
                i += 2
            else:
                i += 1
        if i < len(tokens) and tokens[i] == "push":
            eval_push(tokens[i + 1:], c)
        return
    if prog == "gh":
        rest = tokens[1:]
        while rest and rest[0].startswith("-"):
            rest = rest[2:] if rest[0] in ("-R", "--repo") else rest[1:]
        if len(rest) >= 2 and rest[0] == "pr" and rest[1] == "merge":
            eval_pr_merge(rest[2:], cwd)
        elif rest and rest[0] == "api":
            eval_api(" ".join(rest))


def tokenize(cmd):
    cmd = cmd.replace("`", " ; ").replace("\n", " ; ").replace("$(", " ( ")
    lex = shlex.shlex(cmd, posix=True, punctuation_chars=True)
    lex.whitespace_split = True
    return list(lex)


def analyze(cmd, cwd, depth=0):
    if depth > 3:
        return
    try:
        toks = tokenize(cmd)
    except ValueError:
        if re.search(r"\bgit\b.*\bpush\b|\bgh\b.*\bpr\b.*\bmerge\b|\bgh\b.*\bapi\b", cmd):
            need("não consegui interpretar um comando de push/merge.")
        return
    seg = []
    for t in toks + [";"]:
        if t in OPERATORS:
            if seg:
                analyze_segment(seg, cwd, depth)
            seg = []
        else:
            seg.append(t)


def check_tamper(cmd):
    if not re.search(r"\.claude/(pstack|settings)", cmd):
        return
    try:
        toks = tokenize(cmd)
    except ValueError:
        need_guard("comando mexe em arquivos do guard e não pôde ser interpretado.")
        return
    seg, segs = [], []
    for t in toks + [";"]:
        if t in (";", "&&", "||", "|", "&"):
            if seg:
                segs.append(seg)
            seg = []
        else:
            seg.append(t)
    for s in segs:
        text = " ".join(s)
        if re.search(r"\.claude/(pstack|settings)", text):
            s2 = strip_prefix(s)
            prog = os.path.basename(s2[0]) if s2 else ""
            write_like = any(t in (">", ">>") or t.startswith(">") for t in s)
            sed_i = prog == "sed" and any(t.startswith("-i") for t in s2)
            if prog not in READ_ONLY or write_like or sed_i:
                need_guard("comando que altera ~/.claude/pstack ou ~/.claude/settings*.json (o guard e suas permissões).")
                return


def usage_numbers():
    try:
        c = json.loads(USAGE_CACHE.read_text())
        if time.time() - c["t"] < 600:
            return c["session"], c["week"]
    except Exception:
        pass
    try:
        r = subprocess.run(["claude", "-p", "/usage"], capture_output=True, text=True,
                           timeout=75, stdin=subprocess.DEVNULL, cwd="/tmp")
        s = re.search(r"Current session:\s*(\d+)%", r.stdout)
        w = re.search(r"Current week \(all models\):\s*(\d+)%", r.stdout)
        if s and w:
            sess, week = int(s.group(1)), int(w.group(1))
            USAGE_CACHE.write_text(json.dumps({"t": time.time(), "session": sess, "week": week}))
            return sess, week
    except Exception:
        pass
    return None, None


def budget():
    cfg = {"session_max_pct": 85, "week_max_pct": 70}
    try:
        cfg.update(json.loads(CONFIG.read_text()))
    except Exception:
        pass
    sess, week = usage_numbers()
    if sess is None:
        log("budget: /usage indisponível, liberado (fail-open)")
        return
    if sess >= cfg["session_max_pct"] or week >= cfg["week_max_pct"]:
        emit_deny(f"uso do plano acima do teto: sessão {sess}% (teto {cfg['session_max_pct']}%), "
                  f"semana {week}% (teto {cfg['week_max_pct']}%). Não crie subagentes nem continue o autopilot.",
                  hint="Ele pode subir o teto em ~/.claude/pstack/config.json ou esperar o reset do plano.")


def main():
    mode = sys.argv[1] if len(sys.argv) > 1 else ""
    try:
        data = json.load(sys.stdin)
    except Exception:
        sys.exit(0)
    if mode == "budget":
        budget()
    elif mode == "bash":
        cmd = (data.get("tool_input") or {}).get("command", "")
        cwd = data.get("cwd") or os.getcwd()
        check_tamper(cmd)
        analyze(cmd, cwd)
    sys.exit(0)


if __name__ == "__main__":
    main()
