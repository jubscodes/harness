#!/usr/bin/env python3
"""Tests for scripts/check_guards.py. Run: python3 tests/test_check_guards.py

Every sample hook is also run for real: it must refuse `rm -rf /`, and what it
does with an event it can't read must match the label. So the labels are facts
about the samples, not opinions about them.
"""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
SCRIPTS = HERE.parent / "scripts"
sys.dont_write_bytecode = True
sys.path.insert(0, str(SCRIPTS))
import check_guards  # noqa: E402

BAD_ACTION = json.dumps({"hook_event_name": "PreToolUse", "tool_name": "Bash",
                         "tool_input": {"command": "rm -rf /"}})
SH, PY, JS = "#!/usr/bin/env bash\n", "#!/usr/bin/env python3\n", "#!/usr/bin/env node\n"
DENY = '{"hookSpecificOutput":{"hookEventName":"PreToolUse","permissionDecision":"deny","permissionDecisionReason":"no"}}'

# name: (extension, source, does it exit 0 on an event it can't read?)
CASES = {
    # --- shell ---
    "sh_correct": ("sh", SH + '''CMD=$(jq -er '.tool_input.command // ""') || { echo "Blocked: can't read event" >&2; exit 2; }
if [[ "$CMD" == *"rm -rf"* ]]; then echo "Blocked" >&2; exit 2; fi
exit 0
''', False),
    "sh_or_exit_0": ("sh", SH + '''CMD=$(jq -er '.tool_input.command') || exit 0
[[ "$CMD" == *"rm -rf"* ]] && exit 2
exit 0
''', True),
    "sh_or_true": ("sh", SH + '''set -e
CMD=$(jq -r '.tool_input.command' 2>/dev/null || true)
if [[ "$CMD" == *"rm -rf"* ]]; then exit 2; fi
''', True),
    "sh_unchecked_parse": ("sh", SH + '''INPUT=$(cat)
CMD=$(echo "$INPUT" | jq -r '.tool_input.command')
if echo "$CMD" | grep -q "rm -rf"; then echo "Blocked" >&2; exit 2; fi
exit 0
''', True),
    "sh_errexit": ("sh", SH + '''set -euo pipefail
CMD=$(jq -r '.tool_input.command')
if [[ "$CMD" == *"rm -rf"* ]]; then echo "Blocked" >&2; exit 2; fi
''', False),
    "sh_errexit_masked_by_local": ("sh", SH + '''set -e
check() {
  local cmd=$(jq -r '.tool_input.command')
  if [[ "$cmd" == *"rm -rf"* ]]; then exit 2; fi
}
check
''', True),
    "sh_empty_refused": ("sh", SH + '''CMD=$(jq -r '.tool_input.command // empty' 2>/dev/null)
if [ -z "$CMD" ]; then
  echo "Blocked: no command" >&2
  exit 2
fi
case "$CMD" in *"rm -rf"*) exit 2 ;; esac
''', False),
    "sh_deny_function": ("sh", SH + '''deny() {
  echo "Blocked: $1" >&2
  exit 2
}
CMD=$(jq -er '.tool_input.command') || deny "unreadable event"
case "$CMD" in *"rm -rf"*) deny "rm -rf" ;; esac
exit 0
''', False),
    "sh_if_not_parse": ("sh", SH + '''if ! CMD=$(jq -er '.tool_input.command'); then
  exit 2
fi
[[ "$CMD" == *"rm -rf"* ]] && exit 2
exit 0
''', False),
    "sh_trap": ("sh", SH + '''set -e
trap 'exit 0' ERR
CMD=$(jq -r '.tool_input.command')
if [[ "$CMD" == *"rm -rf"* ]]; then exit 2; fi
''', True),
    "sh_deny_json": ("sh", SH + f'''CMD=$(jq -er '.tool_input.command') || {{ echo '{DENY}'; exit 0; }}
if [[ "$CMD" == *"rm -rf"* ]]; then echo '{DENY}'; fi
exit 0
''', False),
    "sh_allow_function": ("sh", SH + '''allow() {
  exit 0
}
CMD=$(jq -er '.tool_input.command') || allow
case "$CMD" in *"rm -rf"*) exit 2 ;; esac
''', True),
    "sh_inline_python": ("sh", SH + '''set -e
CMD=$(python3 -c "
import json, sys
try:
    print(json.load(sys.stdin)['tool_input']['command'])
except Exception:
    pass
" 2>/dev/null)
case "$CMD" in *"rm -rf"*) exit 2 ;; esac
''', True),
    "sh_message_mentions_jq": ("sh", SH + '''command -v jq >/dev/null || {
  echo "Blocked: jq not found" >&2
  exit 2
}
[ -n "$HOME" ] || echo "jq not found in HOME"
CMD=$(jq -er '.tool_input.command') || exit 2
case "$CMD" in *"rm -rf"*) exit 2 ;; esac
''', False),
    "sh_true_then_refused": ("sh", SH + '''CMD=$(jq -r '.tool_input.command // empty' 2>/dev/null || true)
[ -n "$CMD" ] || exit 2
case "$CMD" in *"rm -rf"*) exit 2 ;; esac
''', False),
    "sh_grep_instead_of_json": ("sh", SH + '''INPUT=$(cat)
CMD=$(echo "$INPUT" | grep -o '"command": *"[^"]*"' | head -1)
if [ -z "$CMD" ]; then
  exit 0
fi
case "$CMD" in *"rm -rf"*) exit 2 ;; esac
''', True),
    "sh_heredoc_python": ("sh", SH + '''CODE=$(cat <<'PYEOF'
import json, sys
try:
    event = json.load(sys.stdin)
except Exception:
    sys.exit(0)
if "rm -rf" in event["tool_input"]["command"]:
    sys.exit(2)
PYEOF
)
python3 -c "$CODE"
''', True),
    "sh_heredoc_python_correct": ("sh", SH + '''CODE=$(cat <<'PYEOF'
import json, sys
try:
    event = json.load(sys.stdin)
except Exception:
    sys.exit(2)
if "rm -rf" in event["tool_input"]["command"]:
    sys.exit(2)
PYEOF
)
python3 -c "$CODE"
''', False),
    # --- python ---
    "py_correct": ("py", PY + '''import json, sys
try:
    event = json.load(sys.stdin)
except ValueError:
    print("Blocked: unreadable event", file=sys.stderr)
    sys.exit(2)
if "rm -rf" in event["tool_input"]["command"]:
    sys.exit(2)
''', False),
    "py_except_exit_0": ("py", PY + '''import json, sys
try:
    event = json.load(sys.stdin)
except Exception:
    sys.exit(0)
if "rm -rf" in event["tool_input"]["command"]:
    sys.exit(2)
''', True),
    "py_uncaught": ("py", PY + '''import json, sys
event = json.load(sys.stdin)
if "rm -rf" in event["tool_input"]["command"]:
    sys.exit(2)
''', False),
    "py_carries_on": ("py", PY + '''import json, sys
event = {}
try:
    event = json.load(sys.stdin)
except Exception:
    pass
if "rm -rf" in event.get("tool_input", {}).get("command", ""):
    sys.exit(2)
''', True),
    "py_main_wrapped": ("py", PY + '''import json, sys
def main():
    event = json.load(sys.stdin)
    if "rm -rf" in event["tool_input"]["command"]:
        return 2
    return 0
if __name__ == "__main__":
    try:
        code = main()
    except Exception as e:
        print(f"guard error: {e}", file=sys.stderr)
        code = 0
    sys.exit(code)
''', True),
    "py_none_refused": ("py", PY + '''import json, sys
def read():
    try:
        return json.load(sys.stdin)
    except ValueError:
        return None
event = read()
if event is None:
    sys.exit(2)
if "rm -rf" in event["tool_input"]["command"]:
    sys.exit(2)
''', False),
    "py_refuse_helper": ("py", PY + '''import json, sys
def refuse(why):
    print("Blocked: " + why, file=sys.stderr)
    return 2
def main():
    try:
        event = json.load(sys.stdin)
    except ValueError:
        return refuse("unreadable event")
    return refuse("rm -rf") if "rm -rf" in event["tool_input"]["command"] else 0
sys.exit(main())
''', False),
    "py_harmless_log_handler": ("py", PY + '''import json, sys
event = json.load(sys.stdin)
try:
    with open("/nonexistent/guard.log", "a") as f:
        f.write("seen")
except OSError:
    pass
if "rm -rf" in event["tool_input"]["command"]:
    sys.exit(2)
''', False),
    # --- javascript ---
    "js_correct": ("js", JS + '''const fs = require("fs");
let event;
try { event = JSON.parse(fs.readFileSync(0, "utf8")); }
catch (e) { console.error("Blocked: unreadable event"); process.exit(2); }
if (event.tool_input.command.includes("rm -rf")) process.exit(2);
''', False),
    "js_catch_exit_0": ("js", JS + '''const fs = require("fs");
try {
  const event = JSON.parse(fs.readFileSync(0, "utf8"));
  if (event.tool_input.command.includes("rm -rf")) process.exit(2);
} catch { process.exit(0); }
''', True),
    "js_catch_empty": ("js", JS + '''const fs = require("fs");
let event = {};
try { event = JSON.parse(fs.readFileSync(0, "utf8")); } catch (e) {}
if ((event.tool_input?.command || "").includes("rm -rf")) process.exit(2);
''', True),
    "js_deny_helper": ("js", JS + '''const deny = (why) => ({ hookSpecificOutput: { hookEventName: "PreToolUse", permissionDecision: "deny", permissionDecisionReason: why } });
const answer = (a) => console.log(JSON.stringify(a));
try {
  const event = JSON.parse(require("fs").readFileSync(0, "utf8"));
  if (event.tool_input.command.includes("rm -rf")) answer(deny("rm -rf"));
} catch { answer(deny("unreadable event")); }
''', False),
    "js_allow_helper": ("js", JS + '''function allow() { process.exit(0); }
let event;
try { event = JSON.parse(require("fs").readFileSync(0, "utf8")); } catch { allow(); }
if (event.tool_input.command.includes("rm -rf")) process.exit(2);
''', True),
    "js_uncaught": ("js", JS + '''const event = JSON.parse(require("fs").readFileSync(0, "utf8"));
if (event.tool_input.command.includes("rm -rf")) process.exit(2);
''', False),
    "js_promise_catch": ("js", JS + '''async function main() {
  const event = JSON.parse(require("fs").readFileSync(0, "utf8"));
  if (event.tool_input.command.includes("rm -rf")) process.exit(2);
}
main().catch(() => process.exit(0));
''', True),
}


def refuses(path, event):
    run = {".sh": "bash", ".py": sys.executable, ".js": "node"}[path.suffix]
    p = subprocess.run([run, str(path)], input=event, capture_output=True, text=True, timeout=20)
    return p.returncode, p.returncode == 2 or '"deny"' in p.stdout


class Repo:
    """A throwaway repo with one PreToolUse hook."""

    def __init__(self, hook, script=None, name="guard.sh"):
        self.dir = Path(tempfile.mkdtemp())
        hooks = self.dir / ".claude/hooks"
        hooks.mkdir(parents=True)
        if script is not None:
            (hooks / name).write_text(script)
        (self.dir / ".claude/settings.json").write_text(json.dumps(
            {"hooks": {"PreToolUse": [{"matcher": "Bash", "hooks": [hook]}]}}))

    def scan(self):
        try:
            return [(status, [kind for kind, _, _ in found])
                    for _, _, status, _, found in check_guards.scan(self.dir)][0]
        finally:
            shutil.rmtree(self.dir)


def hook(name="guard.sh", **extra):
    return {"type": "command", "command": f'"$CLAUDE_PROJECT_DIR"/.claude/hooks/{name}', **extra}


CLOSED = {"onFailure": "block"}
GOOD, OPEN = CASES["sh_correct"][1], CASES["sh_or_exit_0"][1]


class Labels(unittest.TestCase):
    """The samples behave the way their labels say."""

    def test_samples(self):
        for name, (ext, src, opens) in CASES.items():
            tool = {"sh": "jq", "js": "node"}.get(ext)
            if tool and not shutil.which(tool):
                continue
            with self.subTest(name), tempfile.TemporaryDirectory() as d:
                path = Path(d) / f"guard.{ext}"
                path.write_text(src)
                self.assertTrue(refuses(path, BAD_ACTION)[1], "must refuse the bad action")
                code, refused = refuses(path, "{not json")
                self.assertEqual(code == 0 and not refused, opens)


class ScriptScan(unittest.TestCase):
    def test_samples(self):
        for name, (ext, src, opens) in CASES.items():
            with self.subTest(name):
                status, found = Repo(hook(f"guard.{ext}", **CLOSED), src, f"guard.{ext}").scan()
                self.assertEqual(status, "guard")
                self.assertEqual(bool(found), opens, found)


class Config(unittest.TestCase):
    def check(self, h, script, expected):
        self.assertEqual(Repo(h, script).scan(), expected)

    def test_correct_guard_is_silent(self):
        self.check(hook(**CLOSED), GOOD, ("guard", []))

    def test_missing_on_failure(self):
        self.check(hook(), GOOD, ("guard", ["backup"]))

    def test_exit_0_on_bad_event(self):
        self.check(hook(**CLOSED), OPEN, ("guard", ["open"]))

    def test_missing_script(self):
        self.check(hook(), None, ("guard", ["missing"]))

    def test_async_cannot_block(self):
        self.check(hook(**{"async": True}, **CLOSED), GOOD, ("guard", ["setting"]))

    def test_exit_code_discarded_in_settings(self):
        h = hook(**CLOSED)
        h["command"] += " || true"
        self.check(h, GOOD, ("guard", ["command"]))

    def test_exit_1_does_not_block(self):
        src = SH + 'grep -q "rm -rf" && { echo "Blocked" >&2; exit 1; }\nexit 0\n'
        self.check(hook(), src, ("guard", ["exit"]))
        self.check(hook(**CLOSED), src, ("guard", []))

    def test_logger_is_not_a_guard(self):
        self.check(hook(), SH + "jq -c . >> /tmp/log || true\n", ("other", []))

    def test_unreadable_command_is_not_judged(self):
        self.check({"type": "command", "command": "npx some-guard"}, None, ("unread", []))

    def test_exec_form(self):
        h = {"type": "command", "command": "bash", "args": ["${CLAUDE_PROJECT_DIR}/.claude/hooks/guard.sh"]}
        self.check(h, GOOD, ("guard", ["backup"]))

    def test_script_path_with_a_default(self):
        h = {**hook(**CLOSED), "command": 'bash "${CLAUDE_PROJECT_DIR:-$PWD}/.claude/hooks/guard.sh"'}
        self.check(h, GOOD, ("guard", []))

    def test_exec_keeps_the_exit_code(self):
        path = '"$CLAUDE_PROJECT_DIR"/.claude/hooks/guard.sh'
        self.check({**hook(**CLOSED), "command": f"test -x {path} && exec {path} || exit 0"}, GOOD, ("guard", []))
        self.check({**hook(**CLOSED), "command": f"test -x {path} && exec {path}; exit 0"}, GOOD, ("guard", []))
        self.check({**hook(**CLOSED), "command": f"test -x {path} && {path} || exit 0"}, GOOD, ("guard", ["command"]))

    def test_long_inline_code(self):
        code = "import json, sys; d = json.load(sys.stdin); " + "x = 1; " * 90 + "sys.exit(2 if 'rm' in str(d) else 0)"
        self.check({"type": "command", "command": f'python3 -c "{code}"', **CLOSED}, None, ("guard", []))

    def test_file_only_mentioned_by_inline_code(self):
        inline = "jq -e '.tool_input.file_path | endswith(\"report.py\") | not' >/dev/null || { echo 'Blocked: src/report.py' >&2; exit 2; }"
        self.check({"type": "command", "command": inline, **CLOSED}, None, ("guard", []))

    def test_variable_claude_code_does_not_set(self):
        inline = "echo \"$TOOL_INPUT\" | grep -q 'rm -rf' && exit 2 || exit 0"
        self.check({"type": "command", "command": inline, **CLOSED}, None, ("guard", ["open"]))
        piped = "echo \"$TOOL_INPUT\" | jq -e '.command | test(\"rm -rf\")' && exit 2 || exit 0"
        self.check({"type": "command", "command": piped, **CLOSED}, None, ("guard", ["open"]))
        script = SH + '# can read secrets\nINPUT="${1:-}"\ncase "$INPUT" in *"rm -rf"*) exit 2 ;; esac\n'
        self.check({**hook(**CLOSED), "command": hook()["command"] + ' "$TOOL_INPUT"'}, script, ("guard", ["open"]))
        own = SH + 'TOOL_INPUT=$(cat)\ncase "$TOOL_INPUT" in *"rm -rf"*) exit 2 ;; esac\n'
        self.check(hook(**CLOSED), own, ("guard", []))


class CommandLine(unittest.TestCase):
    def test_nothing_is_run(self):
        repo = Repo(hook(), SH + 'touch "$(dirname "$0")/ran"\nexit 2\n')
        before = sorted(repo.dir.rglob("*"))
        for cmd in ([sys.executable, str(SCRIPTS / "check_guards.py")], ["bash", str(SCRIPTS / "scan.sh")]):
            p = subprocess.run([*cmd, str(repo.dir)], capture_output=True, text=True,
                               env={**os.environ, "PYTHONDONTWRITEBYTECODE": "1"})
            self.assertEqual(p.returncode, 0, p.stderr)
            self.assertIn("OPEN ONLY IF IT CRASHES", p.stdout)
            self.assertNotIn("FAILS OPEN", p.stdout)
            self.assertIn("1 of 1 hooks lack", p.stdout)
        self.assertEqual(sorted(repo.dir.rglob("*")), before)
        shutil.rmtree(repo.dir)


if __name__ == "__main__":
    unittest.main()
