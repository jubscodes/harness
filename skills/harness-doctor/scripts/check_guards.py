#!/usr/bin/env python3
"""harness-doctor: do the PreToolUse guards block when they fail?

Reads hook config and hook scripts. Never runs them, never writes.

A guard can let the action through in two ways:
  1. It fails (crash, missing script, timeout, exit 1) and the hook does not set
     "onFailure": "block" (Claude Code 2.1.295 or later).
  2. Its own error handling exits 0. onFailure cannot catch that, because
     nothing failed as far as Claude Code can tell.

FAILS OPEN means the config or the code lets the action through. CHECK BY HAND
means a line that may let an unreadable event through. OPEN ONLY IF IT CRASHES
means the code looks fine and only onFailure is missing. These are static checks,
so "no problem found" is not proof. Proof is feeding the hook a bad event.

Usage: scripts/check_guards.py [REPO_DIR]   (defaults to the current directory)
"""
import ast
import json
import re
import shlex
import sys
from pathlib import Path

CARRIES_ON = "this error handler carries on, check that the guard then refuses what it could not read"

CONFIGS = (".claude/settings.json", ".claude/settings.local.json", "hooks/hooks.json")
SCRIPT_EXT = {".sh": "sh", ".bash": "sh", ".zsh": "sh", ".py": "py",
              ".js": "js", ".mjs": "js", ".cjs": "js", ".ts": "js"}

# A hook is a guard if it can refuse: exit 2, or a deny/ask/block decision.
DECISION = r"""['"\\](?:deny|ask|block)\\?['"]"""
EXIT_2 = r"\bexit\s*\(?\s*2\b|exitCode\s*=\s*2\b|\breturn\s+2\b"
REFUSES = re.compile(f"{EXIT_2}|{DECISION}")
# Exits with another error code while talking about blocking: meant to refuse, does not.
EXIT_OTHER = re.compile(r"\bexit\s*\(?\s*(?:1|[3-9]\d*)\b|exitCode\s*=\s*1\b")
# Names hooks often read that Claude Code does not set. The event arrives on stdin.
NEVER_SET = r"(?:CLAUDE_)?TOOL_(?:INPUT|NAME)|CLAUDE_(?:TOOL_INPUT_\w+|FILE_PATHS?)"
READS_STDIN = re.compile(r"\bcat\b(?!\s+[\"'$/\w.<])|\bjq\b|(?:^|[;&|({]|\bwhile|\bdo|\bthen)\s*(?:IFS=\S*\s+)?read\s|\bstdin\b|/dev/stdin|readFileSync\(\s*0|open\(\s*0", re.M)
BLOCK_WORDS = re.compile(r"\b(block(ed|ing)?|den(y|ied)|refus\w+|forbidden|not allowed)\b", re.I)


# --- shell ------------------------------------------------------------------

SH_OPEN = r"(?:exit(?:\s+0)?(?=\s*(?:[;})]|$))|return(?:\s+0)?(?=\s*(?:[;})]|$))|true\b|:(?=\s|$)|echo\b|printf\b)"
SH_PARSE = re.compile(r"(?:^|[|(;&!]|\b(?:if|then|do|else)\s)\s*jq\s|\bjson\.loads?\b|JSON\.parse", re.M)


def strip_sh_comments(src):
    return [re.sub(r"(^|\s)#.*$", r"\1", line) for line in src.split("\n")]


def sh_functions(text):
    """(functions that refuse, such as deny(); functions that exit 0, such as allow())"""
    closers, openers = set(), set()
    for m in re.finditer(r"^\s*(?:function\s+)?([\w-]+)\s*(?:\(\))?\s*\{(.*?)(?:^\s*\}|\}\s*$)", text, re.M | re.S):
        if sh_closes(m.group(2), set()):
            closers.add(m.group(1))
        elif re.search(r"\bexit\s+0", m.group(2)):
            openers.add(m.group(1))
    return closers, openers


def sh_closes(code, closers):
    if re.search(r"\bexit\s+[1-9]|\breturn\s+[1-9]", code) or re.search(DECISION, code):
        return True
    return any(re.search(rf"(?:^|[\s;{{&|]){re.escape(n)}(?=\s|;|$)", code) for n in closers)


def split_heredoc_python(src):
    """Shell text with embedded Python blanked, plus [(line offset, python source)]."""
    lines, out, blocks, i = src.split("\n"), [], [], 0
    while i < len(lines):
        out.append(lines[i])
        m = re.search(r"<<-?\s*([\"']?)(\w+)\1", lines[i])
        i += 1
        if not m:
            continue
        end = next((k for k in range(i, len(lines)) if lines[k].strip() == m.group(2)), None)
        if end is None:
            continue
        body = "\n".join(lines[i:end])
        if re.search(r"^\s*(import|from)\s+\w+", body, re.M) and "sys.std" in body:
            blocks.append((i, body))
            out += [""] * (end - i)
        else:
            out += lines[i:end]
        i = end
    return "\n".join(out), blocks


def check_sh(src):
    src, blocks = split_heredoc_python(src)
    out = [(kind, n + offset, msg) for offset, body in blocks for kind, n, msg in check_py(body)]
    lines = strip_sh_comments(src)
    text = "\n".join(lines)
    closers, openers = sh_functions(text)
    allow = "|".join([SH_OPEN, r"\w+=(?:\"\"|'')?\s*$", *(re.escape(n) + r"(?=\s|;|$)" for n in openers)])
    errexit = bool(re.search(r"^\s*set\s+(-\w*e|-o\s+errexit)|^#!.*\s-\w*e", src, re.M))
    pipefail = bool(re.search(r"^\s*set\b.*\bpipefail", text, re.M))
    stdin_vars = set(re.findall(r"(\w+)=[\"']?\$\((?:timeout\s[^)]*?\s)?cat\b[^|)]*\)", text)) | set(re.findall(r"\bread\s+(?:-\w+\s+)*(\w+)", text))
    judged = set()
    i = 0

    def unread(var, n, rest, certain=False):
        """The event could not be read, so var is empty. What happens next?"""
        judged.add(var)
        then = when_empty(var, rest, closers, openers) if var else None
        if then == "refused":
            return
        if certain or then == "allowed":
            out.append(("open", n, "an event the guard can't read is allowed"))
        else:
            out.append(("check", n, f"if the event can't be read, {'$' + var if var else 'this test'} is empty or false and the guard carries on"))

    while i < len(lines):
        start, line = i, lines[i]
        # Join continuation lines and `|| {` blocks so a handler is read whole.
        while i + 1 < len(lines) and (line.rstrip().endswith(("\\", "||", "&&", "|"))
                                      or re.search(r"\|\|\s*\{[^}]*$", line)):
            i += 1
            line = line.rstrip().rstrip("\\") + "\n" + lines[i]
        # So is a command substitution that spans lines, such as $(python3 -c "...").
        if re.search(r"=[\"']?\$\(", line):
            while line.count("(") > line.count(")") and i + 1 < len(lines) and i - start < 60:
                i += 1
                line += "\n" + lines[i]
            # A quoted script can close its parentheses before its quote.
            while re.search(r"\s-c\s*(['\"])\s*\n", line) and not re.search(r"^\s*['\"].*\)", line, re.M) \
                    and i + 1 < len(lines) and i - start < 60:
                i += 1
                line += "\n" + lines[i]
        i += 1
        n, rest = start + 1, "\n".join(lines[i:])

        if re.search(r"\btrap\b.*\bexit\s+0.*\b(ERR|EXIT)\b", line):
            out.append(("open", n, "trap turns every error into exit 0"))
            continue

        if re.search(r"^\s*(\.|source)\s.*\|\|\s*exit(\s+0)?\s*$", line):
            out.append(("open", n, "a missing helper file switches the guard off"))
            continue

        assigned = re.search(r"(\w+)=[\"']?\$\(", line)
        var = assigned.group(1) if assigned else None
        swallowed = re.search(r"\bexcept\b|\bcatch\b", line)
        fallback = re.search(r"\|\|\s*(\{?.*)\Z", line, re.S)

        if SH_PARSE.search(line) and not re.search(r"\bjq\s+(-\w+\s+)*-\w*n", line) \
                and not re.search(r"command\s+-v|\bwhich\b", line):
            if fallback and not swallowed:
                handler = fallback.group(1)
                if not sh_closes(handler, closers) and re.match(r"\{?\s*(?:" + allow + ")", handler, re.M):
                    exits = re.search(r"\bexit\b", handler) or any(re.search(rf"\b{re.escape(o)}\b", handler) for o in openers)
                    unread(var, n, rest, certain=bool(exits))
                elif var:
                    judged.add(var)
            elif re.search(r"^\s*(if|elif|while)\b", line):
                if not (re.search(r"\bif\s+!", line) and sh_closes("\n".join(lines[i:i + 4]), closers)):
                    unread(None, n, rest)
                elif var:
                    judged.add(var)
            else:
                masked = re.search(r"^\s*(local|export|declare|readonly)\s", line)
                last = re.split(r"(?<!\|)\|(?!\|)", line)[-1]
                pipe_hides = not SH_PARSE.search(last) and not pipefail and "|" in line
                if errexit and not (masked or pipe_hides or swallowed):
                    judged.add(var)
                elif var:
                    unread(var, n, rest)
            continue

        # Read without a JSON parser, or by a helper from another file.
        if var and var not in judged and not fallback:
            body = line[assigned.end():]
            helper = re.match(r"\s*(\w*(?:json|field|hook|input|payload|event)\w*)\s", body, re.I)
            if helper or any(re.search(rf"\$\{{?{v}\b", body) for v in stdin_vars):
                judged.add(var)
                if when_empty(var, rest, closers, openers) == "allowed":
                    out.append(("check", n, f"an empty ${var} is allowed, and an event the guard can't read may look the same"))
            continue

        # `command -v jq || exit 0`, `if ! command -v jq; then exit 0`
        if re.search(r"command\s+-v|\bwhich\b", line):
            block = line + "\n" + "\n".join(lines[i:i + 3]) if re.search(r"\bif\s+!", line) else line
            if re.search(r"\bexit\s+0|\|\|\s*exit\s*$", block, re.M) and not sh_closes(block, closers):
                out.append(("open", n, "a missing tool switches the guard off"))
    return sorted(out, key=lambda f: f[1])


def when_empty(var, code, closers, openers):
    """'refused', 'allowed' or None: what the tests for an empty var lead to."""
    for m in re.finditer(rf"\[\[?\s+(?:-z|(-n))\s+[\"']?\$\{{?{var}\b.*", code):
        tail = code[m.start():].split("\n")
        head = tail[0]
        if m.group(1):                       # [ -n "$X" ] || deny
            if "||" not in head:
                continue
            body = head.split("||", 1)[1]
        else:
            body = head.split("&&", 1)[1] if "&&" in head else "\n".join(tail[1:5]).split("\nfi")[0]
        if sh_closes(body, closers):
            return "refused"
        if re.search(r"\bexit\b", body) or any(re.search(rf"\b{re.escape(o)}\b", body) for o in openers):
            return "allowed"
    return None


# --- python -----------------------------------------------------------------

LOADS = {"load", "loads", "safe_load", "read_text", "read_bytes", "compile",
         "run", "check_output", "check_call", "urlopen"}


def call_name(node):
    f = node.func
    return f.attr if isinstance(f, ast.Attribute) else getattr(f, "id", "")


def exit_code(call):
    """The code of an exit call: int, 'error' for a message or variable, else None."""
    if call_name(call) not in ("exit", "_exit", "quit", "SystemExit"):
        return None
    if not call.args:
        return 0
    a = call.args[0]
    if isinstance(a, ast.Constant):
        if a.value is None:
            return 0
        return a.value if isinstance(a.value, int) else "error"
    return "error" if not isinstance(a, ast.Call) else None


def check_py(src):
    try:
        tree = ast.parse(src)
    except SyntaxError as e:
        return [("check", e.lineno or 1, "could not be parsed as Python, read it by hand")]
    funcs = {n.name: n for n in ast.walk(tree) if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))}

    def calls(nodes, seen=None):
        """Every call in these nodes, following functions defined in the file."""
        seen = set() if seen is None else seen
        for root in nodes:
            for c in ast.walk(root):
                if isinstance(c, ast.Call):
                    yield c
                    name = call_name(c)
                    if name in funcs and name not in seen:
                        seen.add(name)
                        yield from calls(funcs[name].body, seen)

    def closes(nodes):
        for root in nodes:
            for x in ast.walk(root):
                if isinstance(x, ast.Raise) and not (isinstance(x.exc, ast.Call) and exit_code(x.exc) == 0):
                    return True
                if isinstance(x, ast.Return) and isinstance(x.value, ast.Constant) \
                        and type(x.value.value) is int and x.value.value:
                    return True
                # return refuse("..."), where refuse() ends in return 2
                if isinstance(x, ast.Return) and isinstance(x.value, ast.Call) and call_name(x.value) in funcs \
                        and re.search(r"\breturn 2\b", ast.unparse(funcs[call_name(x.value)])):
                    return True
        for c in calls(nodes):
            if exit_code(c) not in (None, 0):
                return True
            for a in ast.walk(c):
                if isinstance(a, ast.Constant) and isinstance(a.value, str) \
                        and re.search(rf"^(deny|ask|block)$|{DECISION}", a.value):
                    return True
        return False

    def reads_input(nodes):
        for c in calls(nodes):
            name = call_name(c)
            if name in LOADS:
                return True
            if name == "open":
                mode = c.args[1] if len(c.args) > 1 else next((k.value for k in c.keywords if k.arg == "mode"), None)
                if not (isinstance(mode, ast.Constant) and re.search("[wax]", str(mode.value))):
                    return True
        return False

    def empty_is_refused():
        """Somewhere, `if not x:` or `if x is None:` leads to a refusal."""
        for n in ast.walk(tree):
            if isinstance(n, ast.If) and closes(n.body):
                for t in ast.walk(n.test):
                    if isinstance(t, ast.UnaryOp) and isinstance(t.op, ast.Not) and isinstance(t.operand, ast.Name):
                        return True
                    if isinstance(t, ast.Compare) and isinstance(t.ops[0], ast.Is) \
                            and isinstance(t.comparators[0], ast.Constant) and t.comparators[0].value is None:
                        return True
        return False

    out = []
    for t in ast.walk(tree):
        if not isinstance(t, ast.Try):
            continue
        for h in t.handlers:
            if closes(h.body):
                continue
            if any(exit_code(c) == 0 for c in calls(h.body)):
                out.append(("open", h.lineno, "this error handler exits 0, so the guard allows the action"))
            elif reads_input(t.body) and not empty_is_refused():
                out.append(("check", h.lineno, CARRIES_ON))
    return out


# --- javascript -------------------------------------------------------------

JS_READS = re.compile(r"JSON\.parse|readFileSync|readFile\(|require\(|import\(|fetch\(|exec\w*\(|spawn\w*\(|\bmain\(|\brun\(")

JS_EXIT_0 = re.compile(r"process\.exit\(\s*0?\s*\)")


def js_block(text, open_at):
    """Index just past the brace that closes the one at open_at."""
    depth = 0
    for k in range(open_at, len(text)):
        depth += (text[k] == "{") - (text[k] == "}")
        if depth == 0:
            return k + 1
    return len(text)


def check_js(src):
    blank = lambda m: re.sub(r"[^\n]", " ", m.group())
    text = re.sub(r"/\*.*?\*/|(?<![:\"'`\\])//[^\n]*", blank, src, flags=re.S)
    closing, opening = set(), set()
    for m in re.finditer(r"function\s+(\w+)\s*\([^)]*\)[^{\n]*(?=\{)|(?:const|let|var)\s+(\w+)\s*=\s*(?:async\s*)?(?:\([^)]*\)|\w+)\s*=>\s*", text):
        rest = text[m.end():]
        body = rest[:js_block(rest, rest.index("{"))] if re.match(r"\(?\{", rest) else rest.split("\n", 1)[0]
        if js_closes(body, ()):
            closing.add(m.group(1) or m.group(2))
        elif JS_EXIT_0.search(body):
            opening.add(m.group(1) or m.group(2))
    exits_0 = lambda code: JS_EXIT_0.search(code) or any(re.search(rf"\b{n}\(", code) for n in opening)
    line = lambda pos: text.count("\n", 0, pos) + 1
    out = []
    for m in re.finditer(r"\bcatch\s*(?:\([^)]*\))?\s*\{", text):
        body = text[m.end() - 1:js_block(text, m.end() - 1)]
        if js_closes(body, closing):
            continue
        if exits_0(body):
            out.append(("open", line(m.start()), "this error handler exits 0, so the guard allows the action"))
        elif JS_READS.search(js_try_body(text, m.start())) and not js_empty_is_refused(text, closing):
            out.append(("check", line(m.start()), CARRIES_ON))
    for m in re.finditer(r"\.catch\(|\.on\(\s*['\"](?:uncaughtException|unhandledRejection|error)['\"]\s*,|setTimeout\(", text):
        stmt = text[m.start():].split("\n", 1)[0] if "{" not in text[m.start():].split("\n", 1)[0] \
            else text[m.start():js_block(text, text.index("{", m.start()))]
        if exits_0(stmt) and not js_closes(stmt, closing):
            out.append(("open", line(m.start()), "this error or timeout path exits 0, so the guard allows the action"))
    return out


def js_closes(code, closing):
    return bool(re.search(rf"process\.exit\(\s*[1-9]|exitCode\s*=\s*[1-9]|\bthrow\b|\breturn\s+[1-9]|{DECISION}", code)
                or any(re.search(rf"\b{re.escape(n)}\(", code) for n in closing))


def js_try_body(text, catch_at):
    end = text.rfind("}", 0, catch_at)
    for m in reversed(list(re.finditer(r"\btry\s*\{", text[:catch_at]))):
        if js_block(text, m.end() - 1) == end + 1:
            return text[m.end():end]
    return ""


def js_empty_is_refused(text, closing):
    for m in re.finditer(r"\bif\s*\(\s*(?:!\s*\w+|\w+\s*===?\s*(?:null|undefined))\s*\)\s*", text):
        rest = text[m.end():]
        if js_closes(rest[:js_block(rest, 0)] if rest.startswith("{") else rest.split("\n", 1)[0], closing):
            return True
    return False


CHECKS = {"sh": check_sh, "py": check_py, "js": check_js}


# --- config -----------------------------------------------------------------

ROOT_DIR = re.compile(r"\$\{(?:CLAUDE_PROJECT_DIR|CLAUDE_PLUGIN_ROOT)(?::?-[^}]*)?\}|\$(?:CLAUDE_PROJECT_DIR|CLAUDE_PLUGIN_ROOT|PWD)\b"
                      r"|\$\(git rev-parse --show-toplevel\)")
OPERATOR = re.compile(r"[;&|()]+")
# Words that can stand between the start of a command and the script it runs.
RUNNER = re.compile(r"-.*|\w+=.*|\d+\w?|[!{]|(?:.*/)?(?:ba|z|da)?sh|(?:.*/)?python[\d.]*|(?:.*/)?(?:node|bun|deno|uv|npx|bunx|tsx|env)"
                    r"|run|exec|command|timeout|nohup|source|\.|if|then|do|else")


def is_file(path):
    try:
        return path.is_file()
    except (OSError, ValueError):      # inline code is not a path, and can be too long to ask about
        return False


def script_words(command, args, root):
    """The words of a command hook that name the program it runs, not the ones it only mentions."""
    text = ROOT_DIR.sub(lambda m: str(root), command)
    try:
        lexer = shlex.shlex(text.replace("\n", " ; "), posix=True, punctuation_chars=";&|()")
        lexer.whitespace_split, lexer.commenters = True, ""
        words = list(lexer)
    except ValueError:
        words = text.split()
    words += [ROOT_DIR.sub(lambda m: str(root), str(a)) for a in args]
    found, first = [], True
    for w in words:
        if OPERATOR.fullmatch(w):
            first = True
        elif first and not RUNNER.fullmatch(w):
            found.append(w)
            first = False
    # An unknown runner, such as `mise exec`. If the command refuses by itself, it is the guard.
    return found if REFUSES.search(command) else found + words


def find_script(hook, root):
    """(path or None, language) of the script a command hook runs."""
    for w in script_words(hook.get("command", ""), hook.get("args", []), root):
        p = Path(w).expanduser()
        p = p if p.is_absolute() else root / p
        if p.suffix in SCRIPT_EXT and not re.search(r"[$\s]", w.replace(str(root), "")):
            return p, SCRIPT_EXT[p.suffix]
        if "/" in w and is_file(p) and root in p.parents:
            first = p.read_text(errors="replace").split("\n", 1)[0]
            for pat, lang in (("python", "py"), ("node|bun|deno", "js"), (r"\b(ba|z|da)?sh\b", "sh")):
                if first.startswith("#!") and re.search(pat, first):
                    return p, lang
    return None, "sh"


def never_set(code):
    """A variable the guard judges by, which is always empty because Claude Code does not set it."""
    piped = re.sub(rf"\b(?:echo|printf)\b[^|\n]*\$\{{?{NEVER_SET}\b[^|\n]*\|\s*\w+", "", code)
    if READS_STDIN.search(piped):
        return None
    for m in re.finditer(rf"\$\{{?({NEVER_SET})\b(?!:?-)|(?:environ|getenv|process\.env)\W+({NEVER_SET})\b", code):
        name = m.group(1) or m.group(2)
        if not re.search(rf"\b{name}=", code):
            return name
    return None


def check_hook(hook, root):
    """(status, script label, findings). status: guard, other or unread."""
    kind = hook.get("type", "command")
    fails_closed = hook.get("onFailure") == "block"
    if kind in ("http", "mcp_tool"):
        label = hook.get("url") or f"{hook.get('server')}/{hook.get('tool')}"
        return "unread", label, [] if fails_closed else [("backup", None, 'no "onFailure": "block"')]
    if kind != "command":
        return "unread", f"{kind} hook", []

    command = hook.get("command", "")
    path, lang = find_script(hook, root)
    label = str(path.relative_to(root)) if path and root in path.parents else str(path or " ".join(command.split())[:70])
    if path and not is_file(path):
        effect = "every call is refused" if fails_closed else "every call goes through"
        return "guard", label, [("missing", None, f"the script does not exist, so {effect}")]

    src = path.read_text(errors="replace") if path else command
    code = "\n".join(strip_sh_comments(src)) if lang != "js" else src
    exits_1 = EXIT_OTHER.search(code) and BLOCK_WORDS.search(code)
    if not REFUSES.search(code):
        if not exits_1:
            # An inline command that starts another program can't be judged from here.
            unread = not path and not re.match(r"\s*(jq|echo|cat|printf|date)\b", command)
            return ("unread" if unread else "other"), label, []
        if not fails_closed:
            return "guard", label, [("exit", None, "refuses with an exit code other than 2, which does not block")]

    found = []
    if hook.get("async") or hook.get("asyncRewake"):
        found.append(("setting", None, "runs in the background, so it can never block"))
    elif not fails_closed:
        found.append(("backup", None, 'no "onFailure": "block": a crash, timeout or exit 1 lets the action through'))
    unset = never_set(command + "\n" + code)
    if unset:
        found.append(("open", None, f"reads ${unset}, which Claude Code does not set, so it never sees the action. The event arrives on stdin"))
    # `exec guard.sh || exit 0` keeps the guard's exit code, because exec replaces the shell.
    if path and not re.search(rf"\bexec\s[^|;&]*{re.escape(path.name)}", command) and re.search(r"\|\|\s*(true|:|exit\s+0)\s*$|;\s*(true|exit\s+0)\s*$", command):
        found.append(("command", None, "the command in settings discards the script's exit code"))
    found += CHECKS[lang](src)
    return "guard", label, found


def scan(root):
    """Yield (config, matcher, status, label, findings) for each PreToolUse hook."""
    root = Path(root).resolve()
    for name in CONFIGS:
        f = root / name
        if not f.is_file():
            continue
        try:
            data = json.loads(f.read_text())
            if data.get("disableAllHooks"):
                yield name, "*", "guard", "disableAllHooks", [("setting", None, "all hooks are switched off")]
            for group in data.get("hooks", {}).get("PreToolUse", []):
                for hook in group.get("hooks", []):
                    yield (name, group.get("matcher") or "*", *check_hook(hook, root))
        except (ValueError, AttributeError, TypeError) as e:
            yield name, "*", "guard", name, [("setting", None, f"could not be read ({e}), so check its hooks by hand")]


def main():
    root = sys.argv[1] if len(sys.argv) > 1 else "."
    if not Path(root).is_dir():
        sys.exit(f"check_guards: cannot enter '{root}'")
    rows = list(scan(root))
    if not rows:
        print("PreToolUse guards: none configured")
    lacking = 0
    for config, matcher, status, label, found in rows:
        if status == "other":
            print(f"- {label} ({matcher}): never refuses anything, so not a guard")
            continue
        kinds = {kind for kind, _, _ in found}
        lacking += "backup" in kinds
        verdict = ("FAILS OPEN" if kinds - {"check", "backup"} else "CHECK BY HAND" if "check" in kinds
                   else "can't judge from here, read it" if status == "unread"
                   else "OPEN ONLY IF IT CRASHES" if kinds else "no problem found")
        print(f"- {label} ({matcher}, {config}): {verdict}")
        for kind, line, msg in found:
            if kind == "backup":       # true of nearly every hook, so said once below
                continue
            print(f"    {'line ' + str(line) + ': ' if line else ''}{msg}")
    if lacking:
        print(f"\n{lacking} of {len(rows)} hooks lack \"onFailure\": \"block\": a crash, timeout or exit 1 lets the action through.")


if __name__ == "__main__":
    main()
