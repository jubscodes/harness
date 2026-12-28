#!/usr/bin/env python3
"""Break the code on purpose and check that the tests notice.

    prove.py --test "npx vitest run src/cart.test.ts" plan.json

plan.json is a list of breaks. Each is one edit, or a file put back to an older version:

    [{"name": "limit check removed", "file": "src/cart.ts",
      "old": "if (total > limit) throw", "new": "if (false) throw",
      "expect": "refuses an order above the limit"},
     {"name": "code before the fix", "file": "src/cart.ts",
      "from_ref": "origin/main", "expect": "expected 2, got 1"}]

`expect` is text the failing run must print, so a syntax error cannot pass as proof.
For a break that must make the code hang, write "expect_timeout": true instead.
Every file is restored after its run. Standard library only; macOS and Linux.
Exit: 0 every break was caught, 1 at least one was not, 2 nothing could be judged.
"""
import argparse, json, os, pathlib, re, signal, subprocess, sys, tempfile, time

ANSI = re.compile(r"\x1b\[[0-9;?]*[A-Za-z]")
TIMEOUT = "timeout"

# Some runners exit 0 when they found no tests. Then every break would look MISSED.
RAN_NOTHING = re.compile(
    r"\[no test files\]|\[no tests to run\]|^test result: ok\. 0 passed|\bRan 0 tests\b|\b0 runs, 0 assertions"
    r"|\b0 examples, 0 failures|^\s*0 passing\b|^\S?\s*tests 0$|^\W*No tests? (?:files )?found\b", re.M)
RAN_SOMETHING = re.compile(
    r"^ok\s+\S+(?!.*\[no test)|\b[1-9]\d* (?:passed|passing|runs|examples)\b|\bRan [1-9]|^\S?\s*tests [1-9]", re.M)
# On their own these match any failure, so they do not show that the right thing broke.
TOO_BROAD = re.compile(r"\W*(?:\w*error|assert\w*|exception|expected|fail(?:s|ed|ure|ures)?|panicked|not ok)\W*", re.I)
# A passing test can have "error" in its name.
PASSED = re.compile(r"\s*(?:[\u2713\u2714\u221a]|ok |PASS|--- PASS)")
MESSAGE = re.compile(r"\w*(?:Error|Exception)\b|\b(?:expected|actual|received|assert\w*|panicked|fail\w*|got)\b", re.I)


class Stop(Exception):
    """The plan or the checkout is not in a state that can be judged."""


def run(command, limit):
    """Exit code (or TIMEOUT) and output of a shell command. Kills its whole process group on the way out."""
    # Python can load stale bytecode when a same-length edit lands within the same second.
    env = {**os.environ, "PYTHONDONTWRITEBYTECODE": "1"}
    with tempfile.TemporaryFile() as out:
        proc = subprocess.Popen(command, shell=True, stdin=subprocess.DEVNULL, stdout=out,
                                stderr=subprocess.STDOUT, env=env, start_new_session=True)
        try:
            code = proc.wait(timeout=limit)
        except subprocess.TimeoutExpired:
            code = TIMEOUT
        finally:
            try:
                os.killpg(proc.pid, signal.SIGKILL)
            except (ProcessLookupError, PermissionError):
                pass
            proc.wait()
        out.seek(0)
        return code, ANSI.sub("", out.read().decode("utf-8", "replace"))


def broken(item, original):
    """The bytes of the file with this break applied."""
    path = item["file"]
    if "from_ref" in item:
        shown = subprocess.run(["git", "show", f"{item['from_ref']}:./{os.path.basename(path)}"],
                               cwd=os.path.dirname(path) or ".", capture_output=True)
        if shown.returncode:
            raise Stop(f"{item['name']}: {shown.stderr.decode(errors='replace').strip()}")
        result = shown.stdout
    else:
        old, new = item["old"].encode(), item["new"].encode()
        found = original.count(old) if old else 0
        if found != 1:
            raise Stop(f"{item['name']}: `old` must match exactly once in {path}, found {found}")
        result = original.replace(old, new)
    if result == original:
        raise Stop(f"{item['name']}: the break changes nothing in {path}")
    return result


def load(source):
    try:
        plan = json.loads(sys.stdin.read() if source == "-" else pathlib.Path(source).read_text())
    except (OSError, ValueError) as error:
        raise Stop(f"cannot read the plan: {error}")
    if not isinstance(plan, list) or not plan:
        raise Stop("the plan must be a list with at least one break")
    for n, item in enumerate(plan, 1):
        if not isinstance(item, dict):
            raise Stop(f"break {n} is not an object")
        edit = {"old", "new"} <= item.keys()
        if edit == ("from_ref" in item):
            raise Stop(f"break {n} needs either `old` and `new`, or `from_ref`")
        hangs = item.get("expect_timeout", False)
        if hangs not in (True, False) or (hangs and "expect" in item):
            raise Stop(f"break {n} needs either `expect` as text, or `expect_timeout`: true")
        for key in ("name", "file", *(() if hangs else ("expect",)), *(("old", "new") if edit else ("from_ref",))):
            if not isinstance(item.get(key), str) or (key != "new" and not item[key].strip()):
                raise Stop(f"break {n} needs `{key}` as text")
        if not hangs and TOO_BROAD.fullmatch(item["expect"]):
            raise Stop(f"break {n}: `expect` is \"{item['expect']}\", which any failure prints. "
                       "Use the part of the message that names what broke")
    return plan


def restore(path, original, mutant):
    """Put the original back, unless someone else changed the file meanwhile."""
    if path.exists() and path.read_bytes() == mutant:
        path.write_bytes(original)
        return
    with tempfile.NamedTemporaryFile(delete=False, prefix="prove-original-", suffix=path.suffix) as copy:
        copy.write(original)
    raise Stop(f"{path} changed while the tests ran, so it was left alone. The original is in {copy.name}")


def judge(code, output, item):
    if item.get("expect_timeout"):
        if code == TIMEOUT:
            return "CAUGHT", ""
        return ("MISSED", "the tests still pass with the code broken") if code == 0 else (
            "UNCLEAR", "the run failed, but it did not hang")
    if code == TIMEOUT:
        return "UNCLEAR", "the run timed out. If the break should hang, use `expect_timeout`"
    if code == 0:
        return "MISSED", "the tests still pass with the code broken"
    if item["expect"] not in output:
        return "UNCLEAR", "the run failed, but not with the expected text"
    return "CAUGHT", ""


def prove(command, plan, limit):
    # Every break is checked before the first run, so a typo costs nothing.
    ready = []
    for item in plan:
        path = pathlib.Path(item["file"])
        if not path.is_file():
            raise Stop(f"{item['name']}: no file at {path}")
        original = path.read_bytes()
        ready.append((item, path, original, broken(item, original)))

    code, clean = run(command, limit)
    if code != 0:
        raise Stop(f"the tests must pass before anything is broken (exit {code}):\n{tail(clean)}")
    if RAN_NOTHING.search(clean) and not RAN_SOMETHING.search(clean):
        raise Stop(f"the command passed without running any test, so it can't catch anything:\n{tail(clean)}")
    for item in plan:
        if item.get("expect", "\0") in clean:
            raise Stop(f"{item['name']}: `expect` is also printed when the tests pass, so it proves nothing. "
                       "Use the assertion message")

    results = []
    for item, path, original, mutant in ready:
        if path.read_bytes() != original:
            raise Stop(f"{path} changed since the start; nothing else was run")
        started = time.time()
        try:
            path.write_bytes(mutant)
            code, output = run(command, limit)
        finally:
            restore(path, original, mutant)
        verdict, why = judge(code, output, item)
        results.append(verdict)
        print(f"{verdict:8}{item['name']} ({time.time() - started:.1f}s){': ' + why if why else ''}", flush=True)
        if verdict == "UNCLEAR":
            print(failure(output, clean), flush=True)

    code, output = run(command, limit)
    if code != 0:
        raise Stop(f"files are restored, but the tests no longer pass (exit {code}):\n{tail(output)}")
    if set(results) == {"MISSED"}:
        print("Every break was missed. Check that the command runs the tests you mean, and that they reach this code.")
    print(f"{results.count('CAUGHT')} of {len(results)} breaks caught. Files restored, tests pass.")
    return 0 if set(results) == {"CAUGHT"} else 1


def failure(output, clean, limit=16):
    """The lines that look like the failure message, then the end of the output."""
    lines = output.strip().splitlines()
    before, keep = set(clean.splitlines()), []
    for n, line in enumerate(lines):
        if line.strip() and line not in before and MESSAGE.search(line) and not PASSED.match(line):
            keep += [k for k in range(n, min(n + 3, len(lines))) if k not in keep and lines[k].strip()
                     and not PASSED.match(lines[k])]
    keep = [k for k in keep[:limit] if k < len(lines) - 8]
    shown = [lines[k] for k in keep] + (["..."] if keep else []) + lines[-8 if keep else -15:]
    return "\n".join("    " + line[:300] for line in shown)


def tail(output, lines=15):
    return "\n".join("    " + line for line in output.strip().splitlines()[-lines:])


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--test", required=True, help="command that runs the tests, as narrow as possible")
    parser.add_argument("--timeout", type=float, default=300, help="seconds per run (default 300)")
    parser.add_argument("plan", help="path to the plan, or - for stdin")
    args = parser.parse_args()
    # A plain kill or a closed terminal would skip the restore; turn both into an exception.
    for name in (signal.SIGTERM, signal.SIGHUP):
        signal.signal(name, lambda number, _: sys.exit(128 + number))
    try:
        return prove(args.test, load(args.plan), args.timeout)
    except Stop as stop:
        print(f"STOPPED {stop}", file=sys.stderr)
        return 2
    except KeyboardInterrupt:
        print("STOPPED interrupted; the file was restored", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
