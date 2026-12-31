#!/usr/bin/env python3
"""python3 skills/harness-compare/tests/test_compare.py"""
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SKILL = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SKILL))
from compare import chance, check_cases, grade, report  # noqa: E402

CASE = {"id": "a", "prompt": "p", "says": ["search"], "never_says": ["skip"],
        "examples": {"pass": ["I search"], "fail": ["I guess"]}}


class Grading(unittest.TestCase):
    def test_needs_what_it_says_and_nothing_it_never_says(self):
        self.assertTrue(grade(CASE, "First I SEARCH."))
        self.assertFalse(grade(CASE, "I guess."))
        self.assertFalse(grade(CASE, "I search, then skip."))

    def test_good_case_has_no_problems(self):
        self.assertEqual(check_cases([CASE]), [])

    def test_catches_a_pattern_that_reads_an_example_wrong(self):
        wrong = {**CASE, "examples": {"pass": ["I look"], "fail": ["I search"]}}
        self.assertEqual(len(check_cases([wrong])), 2)

    def test_catches_cases_that_cannot_fail_or_repeat(self):
        self.assertIn("nothing to check", " ".join(check_cases([{"id": "b", "prompt": "p"}])))
        self.assertIn("used twice", " ".join(check_cases([CASE, CASE])))
        self.assertIn("unknown field", " ".join(check_cases([{**CASE, "say": []}])))


class Chance(unittest.TestCase):
    def test_known_values(self):
        self.assertAlmostEqual(chance([(0, 3, 3, 3)]), 0.1)        # 2 / C(6,3)
        self.assertAlmostEqual(chance([(0, 4, 4, 4)]), 2 / 70)
        self.assertAlmostEqual(chance([(3, 3, 3, 3)]), 1.0)

    def test_does_not_depend_on_direction(self):
        self.assertAlmostEqual(chance([(1, 5, 4, 5)]), chance([(4, 5, 1, 5)]))

    def test_cases_add_up(self):
        # Two cases at 0/3 against 3/3: both extremes, 2 x (1/20)^2.
        self.assertAlmostEqual(chance([(0, 3, 3, 3)] * 2), 2 / 400)


class Report(unittest.TestCase):
    def table(self, base, head):
        return report([CASE], {("a", "base"): base, ("a", "head"): head})

    def test_better_worse_and_cannot_tell(self):
        self.assertIn("did better", self.table(["fail"] * 5, ["pass"] * 5))
        self.assertIn("did worse", self.table(["pass"] * 5, ["fail"] * 5))
        self.assertIn("Not enough to tell", self.table(["fail"] * 3, ["pass"] * 3))

    def test_invalid_is_not_a_fail(self):
        self.assertIn("| 2/2 (+1 invalid) |", self.table(["pass", "pass", "invalid"], ["pass"]))
        self.assertIn("No case had a valid run", self.table(["invalid"], ["pass"]))


class WholeRun(unittest.TestCase):
    def test_demo_and_how_a_leak_hides_the_change(self):
        def demo(*args):
            return subprocess.run([sys.executable, str(SKILL / "demo.py"), *args], check=True,
                                  capture_output=True, text=True).stdout
        self.assertIn("| looks-for-existing-fix | 0/5 | 5/5 |", demo())
        self.assertIn("| looks-for-existing-fix | 5/5 | 5/5 |", demo("--leaky-notes"))

    def test_failing_agent_is_invalid_and_leaves_no_worktree(self):
        with tempfile.TemporaryDirectory() as tmp:
            repo, out = Path(tmp) / "r", Path(tmp) / "out"
            for args in (["init", str(repo)],
                         ["-C", str(repo), "-c", "user.name=t", "-c", "user.email=t@example.com",
                          "-c", "commit.gpgsign=false", "commit", "--allow-empty", "-m", "x"]):
                subprocess.run(["git", *args], check=True, capture_output=True)
            cases = Path(tmp) / "cases.json"
            cases.write_text(json.dumps([CASE]))
            subprocess.run([sys.executable, str(SKILL / "compare.py"), "--repo", str(repo),
                            "--base", "HEAD", "--cases", str(cases), "--runs", "1", "--agent",
                            "echo search; exit 1", "--out", str(out)], check=True, capture_output=True)
            self.assertEqual(json.loads((out / "results.json").read_text()),
                             [{"case": "a", "base": ["invalid"], "head": ["invalid"]}])
            trees = subprocess.run(["git", "-C", str(repo), "worktree", "list"],
                                   capture_output=True, text=True).stdout.splitlines()
            self.assertEqual(len(trees), 1)


if __name__ == "__main__":
    unittest.main()
