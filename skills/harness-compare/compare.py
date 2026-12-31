#!/usr/bin/env python3
"""Compare two versions of an agent harness on the same tasks.

    compare.py --base main --head my-branch --cases cases.json --runs 3

Each run gets a fresh, detached git worktree at one of the two commits. The task goes to the
agent on stdin and its answer is read from stdout. The script then checks the answer against
the case's `says` and `never_says` patterns.

A run that errors, times out or answers nothing is "invalid": it is shown, never counted as a
fail. The last line says whether the difference is bigger than chance usually gives.

Needs Python 3.9+ and git. No packages.
"""
import argparse
import concurrent.futures
import hashlib
import json
import math
import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path

# Reads only, and leaves out this person's settings, MCP servers and memory: a teammate has none
# of them, so a rule found there would make both versions look good.
DEFAULT_AGENT = "claude -p --tools Read,Grep,Glob --setting-sources project --strict-mcp-config"
CLEAN_ENV = {"CLAUDE_CODE_DISABLE_AUTO_MEMORY": "1"}
CASE_KEYS = {"id", "prompt", "says", "never_says", "examples"}


def grade(case, answer):
    """True when every `says` pattern is found and no `never_says` pattern is."""
    def found(pattern):
        return re.search(pattern, answer, re.I | re.S)
    return all(found(p) for p in case.get("says", [])) and not any(
        found(p) for p in case.get("never_says", []))


def check_cases(cases):
    """Problems in the case file, before any agent run is paid for."""
    problems, seen = [], set()
    for case in cases:
        name = case.get("id") or "a case with no id"
        if name in seen:
            problems.append(f"{name}: this id is used twice")
        seen.add(name)
        if unknown := set(case) - CASE_KEYS:
            problems.append(f"{name}: unknown field {', '.join(sorted(unknown))}")
        if not case.get("prompt"):
            problems.append(f"{name}: no prompt")
        if not case.get("says") and not case.get("never_says"):
            problems.append(f"{name}: nothing to check, so every answer would pass")
        try:
            for wanted, passes in (("pass", True), ("fail", False)):
                samples = case.get("examples", {}).get(wanted, [])
                if not samples:
                    problems.append(f"{name}: no example answer that should {wanted}")
                for text in samples:
                    if grade(case, text) != passes:
                        problems.append(f"{name}: this example should {wanted}: {text!r}")
        except re.error as error:
            problems.append(f"{name}: bad pattern: {error}")
    return problems


def chance(rows):
    """Two-sided exact test, comparing only runs of the same case.

    `rows` holds (base passed, base valid, head passed, head valid) for each case. If the change
    did nothing, a case's passes fall on either side at random. This returns the probability of
    a total at least as unlikely as the one seen.
    """
    dist = {0: 1.0}
    for base_pass, base_n, head_pass, head_n in rows:
        passes, total = base_pass + head_pass, base_n + head_n
        ways = math.comb(total, passes)
        step = {k: math.comb(head_n, k) * math.comb(base_n, passes - k) / ways
                for k in range(max(0, passes - base_n), min(head_n, passes) + 1)}
        merged = {}
        for a, pa in dist.items():
            for b, pb in step.items():
                merged[a + b] = merged.get(a + b, 0) + pa * pb
        dist = merged
    seen = dist[sum(row[2] for row in rows)]
    return min(1.0, sum(p for p in dist.values() if p <= seen * (1 + 1e-9)))


def git(repo, *args):
    return subprocess.run(["git", "-C", str(repo), *args], check=True, capture_output=True,
                          text=True).stdout.strip()


def run_once(repo, commit, case, agent, timeout, log):
    """'pass', 'fail' or 'invalid' for one agent run in its own worktree."""
    with tempfile.TemporaryDirectory(prefix="harness-compare-") as tmp:
        tree = Path(tmp) / "repo"
        git(repo, "worktree", "add", "--detach", str(tree), commit)
        try:
            done = subprocess.run(agent, shell=True, cwd=tree, input=case["prompt"], text=True,
                                  capture_output=True, timeout=timeout,
                                  env={**os.environ, **CLEAN_ENV})
            answer, note = done.stdout, f"exit {done.returncode}\n{done.stderr}"
            valid = done.returncode == 0 and bool(answer.strip())
        except subprocess.TimeoutExpired:
            answer, note, valid = "", f"no answer after {timeout} seconds", False
        finally:
            git(repo, "worktree", "remove", "--force", str(tree))
    result = ("pass" if grade(case, answer) else "fail") if valid else "invalid"
    log.write_text(f"{result}\n\n--- answer\n{answer}\n--- agent\n{note}\n")
    return result


def report(cases, results):
    """The table and the closing sentence. `results` maps (case id, side) to a list of results."""
    def cell(name, side):
        got = results[name, side]
        invalid = got.count("invalid")
        text = f"{got.count('pass')}/{len(got) - invalid}"
        return text + (f" (+{invalid} invalid)" if invalid else "")

    lines = ["| Case | Before | After | Note |", "| --- | --- | --- | --- |"]
    rows = []
    for case in cases:
        name, row = case["id"], []
        for side in ("base", "head"):
            got = results[name, side]
            row += [got.count("pass"), len(got) - got.count("invalid")]
        rows.append(row)
        base_pass, base_n, head_pass, head_n = row
        note = ""
        if not base_n or not head_n:
            note = "not compared: no valid run on one side"
        elif base_pass == head_pass == 0:
            note = "fails on both sides: check the case itself"
        elif base_pass == base_n and head_pass == head_n:
            note = "passes on both sides: guards against damage, shows no gain"
        lines.append(f"| {name} | {cell(name, 'base')} | {cell(name, 'head')} | {note} |")
    rows = [row for row in rows if row[1] and row[3]]
    if not rows:
        return "\n".join(lines + ["", "No case had a valid run on both sides."])
    before, before_n, after, after_n = (sum(column) for column in zip(*rows))
    lines += [f"| **All** | {before}/{before_n} | {after}/{after_n} | |", ""]
    p = chance(rows)
    if p >= 0.05:
        verdict = "Not enough to tell the two versions apart. This does not show they are equal."
    else:
        verdict = f"The new version did {'better' if after / after_n > before / before_n else 'worse'} on these cases."
    lines.append(f"{verdict} If the change did nothing, a result at least this unlikely would "
                 f"still happen {p:.1%} of the time.")
    return "\n".join(lines)


def main():
    ap = argparse.ArgumentParser(description="Compare two versions of an agent harness.")
    ap.add_argument("--base", required=True, help="commit or branch before the change")
    ap.add_argument("--head", default="HEAD", help="commit or branch with the change")
    ap.add_argument("--cases", required=True, type=Path)
    ap.add_argument("--runs", type=int, default=3, help="runs per case on each side")
    ap.add_argument("--agent", default=DEFAULT_AGENT, help="command: task on stdin, answer on stdout")
    ap.add_argument("--repo", type=Path, default=Path("."))
    ap.add_argument("--timeout", type=int, default=600, help="seconds per run")
    ap.add_argument("--parallel", type=int, default=2)
    ap.add_argument("--out", type=Path, help="folder for the answers (default: a new temp folder)")
    ap.add_argument("--check", action="store_true", help="check the cases and stop, without running an agent")
    args = ap.parse_args()
    if args.runs < 1:
        ap.error("--runs must be at least 1")

    raw = args.cases.read_bytes()
    cases = json.loads(raw)
    if not isinstance(cases, list) or not cases:
        sys.exit("The case file must be a list with at least one case.")
    if problems := check_cases(cases):
        sys.exit("Fix the cases first:\n- " + "\n- ".join(problems))
    commits = {side: git(args.repo, "rev-parse", "--verify", f"{ref}^{{commit}}")
               for side, ref in (("base", args.base), ("head", args.head))}
    total = len(cases) * 2 * args.runs
    print(f"{len(cases)} cases x 2 versions x {args.runs} runs = {total} agent runs", file=sys.stderr)
    if args.check:
        return
    out = args.out or Path(tempfile.mkdtemp(prefix="harness-compare-answers-"))
    out.mkdir(parents=True, exist_ok=True)

    results = {(case["id"], side): [] for case in cases for side in commits}
    with concurrent.futures.ThreadPoolExecutor(args.parallel) as pool:
        jobs = {}
        # Alternate the versions, so a slow or overloaded hour hits both.
        for n in range(args.runs):
            for index, case in enumerate(cases):
                for side, commit in commits.items():
                    log = out / f"{index + 1}-{side}-{n + 1}.txt"
                    jobs[pool.submit(run_once, args.repo, commit, case, args.agent,
                                     args.timeout, log)] = (case["id"], side)
        for job in concurrent.futures.as_completed(jobs):
            results[jobs[job]].append(job.result())

    (out / "results.json").write_text(json.dumps(
        [{"case": case["id"], **{side: results[case["id"], side] for side in commits}}
         for case in cases], indent=2) + "\n")
    print(f"Before {commits['base'][:10]}, after {commits['head'][:10]}, "
          f"cases {hashlib.sha256(raw).hexdigest()[:10]}, {args.runs} runs each.\nAgent: `{args.agent}`\n")
    print(report(cases, results))
    print(f"\nRead the answers before you trust the table: {out}")


if __name__ == "__main__":
    main()
