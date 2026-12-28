"""Run: python3 -I test_prove.py  (stdlib only, needs git)."""
import json, pathlib, signal, subprocess, sys, tempfile, time, unittest

PROVE = pathlib.Path(__file__).resolve().parent / "prove.py"
CODE = "def allowed(total, limit):\n    return total <= limit\n"
TEST = "from shop import allowed\nassert not allowed(11, 10), 'order above the limit'\nprint('ok')\n"


class ProveTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = pathlib.Path(self.tmp.name)
        self.code = self.dir / "shop.py"
        self.code.write_text(CODE)
        (self.dir / "check.py").write_text(TEST)

    def tearDown(self):
        self.tmp.cleanup()

    def item(self, **over):
        return {"name": "limit", "file": "shop.py", "old": "total <= limit", "new": "True",
                "expect": "AssertionError: order above the limit", **over}

    def args(self, test, *extra):
        return [sys.executable, str(PROVE), "--test", test or f"{sys.executable} check.py", *extra, "-"]

    def prove(self, *items, test=None, extra=()):
        done = subprocess.run(self.args(test, *extra), input=json.dumps(items), cwd=self.dir,
                              capture_output=True, text=True)
        return done.returncode, done.stdout + done.stderr

    def test_caught_and_restored(self):
        code, out = self.prove(self.item())
        self.assertEqual(code, 0, out)
        self.assertIn("1 of 1 breaks caught", out)
        self.assertEqual(self.code.read_text(), CODE)

    def test_missed_when_tests_stay_green(self):
        code, out = self.prove(self.item(), self.item(name="boundary", old="<=", new="<"))
        self.assertEqual(code, 1, out)
        self.assertIn("MISSED  boundary", out)
        self.assertIn("1 of 2 breaks caught", out)

    def test_failure_for_another_reason_is_not_proof(self):
        code, out = self.prove(self.item(new="total <="))
        self.assertEqual(code, 1, out)
        self.assertIn("UNCLEAR", out)
        self.assertIn("SyntaxError", out)
        self.assertEqual(self.code.read_text(), CODE)

    def test_hang_is_unclear_and_restored(self):
        code, out = self.prove(self.item(new="[0 for _ in iter(int, 1)]"), extra=("--timeout", "2"))
        self.assertEqual(code, 1, out)
        self.assertIn("timed out", out)
        self.assertEqual(self.code.read_text(), CODE)

    def test_expected_hang_is_caught(self):
        hang = self.item(new="[0 for _ in iter(int, 1)]", expect_timeout=True)
        del hang["expect"]
        code, out = self.prove(hang, extra=("--timeout", "2"))
        self.assertEqual(code, 0, out)
        code, out = self.prove({**hang, "new": "True"}, {**hang, "new": "total < limit"})
        self.assertIn("UNCLEAR limit", out)
        self.assertIn("MISSED  limit", out)

    def test_command_that_runs_no_tests_stops(self):
        for text in ("ok  \tm/a\t0.01s [no tests to run]", "?   \tm/a\t[no test files]",
                     "test result: ok. 0 passed; 0 failed", "0 runs, 0 assertions, 0 failures", "\u2139 tests 0",
                     "No test files found, exiting with code 0", "Ran 0 tests in 0.000s"):
            code, out = self.prove(self.item(), test=f"printf '%s\\n' '{text}'")
            self.assertEqual(code, 2, text + out)
            self.assertIn("without running any test", out)

    def test_an_empty_package_beside_a_tested_one_is_fine(self):
        for text in ("?   \tm/a\t[no test files]\nok  \tm/b\t0.01s", "ok  \tm/b\t(cached)\n?   \tm/a\t[no test files]",
                     "test result: ok. 0 passed; 0 failed\ntest result: ok. 12 passed; 0 failed"):
            code, out = self.prove(self.item(), test=f"printf '%s\\n' '{text}'; {sys.executable} check.py")
            self.assertEqual(code, 0, text + out)

    def test_all_missed_asks_to_check_the_command(self):
        self.assertIn("Every break was missed", self.prove(self.item(), test="echo fine")[1])
        self.assertNotIn("Every break", self.prove(self.item())[1])

    def test_unclear_shows_the_message_above_a_long_report(self):
        (self.dir / "check.py").write_text(TEST.replace("print('ok')", "") + "")
        noisy = f"{sys.executable} check.py; code=$?; for i in $(seq 40); do echo row $i; echo \"  \u2713 handles error $i\"; done; exit $code"
        code, out = self.prove(self.item(expect="nothing like it"), test=noisy)
        self.assertEqual(code, 1, out)
        self.assertIn("AssertionError: order above the limit", out)
        self.assertNotIn("row 20", out)

    def test_red_before_the_break_stops(self):
        self.code.write_text(CODE.replace("<=", ">="))
        code, out = self.prove(self.item(old="total >= limit"))
        self.assertEqual(code, 2, out)
        self.assertIn("must pass before", out)

    def test_expect_printed_by_a_passing_run_stops(self):
        code, out = self.prove(self.item(expect="ok"))
        self.assertEqual(code, 2, out)
        self.assertIn("also printed when the tests pass", out)

    def test_bad_plans_stop_before_any_run(self):
        ran = self.dir / "ran"
        for bad, why in [(self.item(old="nowhere"), "found 0"), (self.item(old="l"), "exactly once"),
                         (self.item(new="total <= limit"), "changes nothing"), (self.item(expect=" "), "`expect`"),
                         (self.item(expect="AssertionError:"), "any failure prints"), (self.item(expect="--- FAIL:"), "any failure"),
                         (self.item(expect_timeout=True), "either `expect`"),
                         (self.item(from_ref="HEAD"), "either"), (self.item(file="none.py"), "no file")]:
            code, out = self.prove(self.item(), bad, test=f"touch {ran}")
            self.assertEqual(code, 2, out)
            self.assertIn(why, out)
            self.assertFalse(ran.exists())

    def test_code_from_an_older_commit(self):
        git = lambda *a: subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@t", *a], cwd=self.dir,
                                        check=True, capture_output=True)
        self.code.write_text(CODE.replace("total <= limit", "True"))
        git("init", "-q")
        git("add", ".")
        git("commit", "-qm", "before the fix", "--no-gpg-sign")
        self.code.write_text(CODE)
        item = self.item(from_ref="HEAD")
        del item["old"], item["new"]
        code, out = self.prove(item)
        self.assertEqual(code, 0, out)
        self.assertEqual(self.code.read_text(), CODE)

    def test_edit_by_someone_else_is_kept(self):
        edit = "import pathlib; p = pathlib.Path('shop.py'); 'True' in p.read_text() and p.write_text('mine')"
        (self.dir / "edit.py").write_text(edit)
        code, out = self.prove(self.item(), test=f"{sys.executable} edit.py")
        self.assertEqual(code, 2, out)
        self.assertEqual(self.code.read_text(), "mine")
        saved = pathlib.Path(out.split("The original is in ")[1].strip())
        self.assertEqual(saved.read_text(), CODE)
        saved.unlink()

    def test_damage_left_by_a_broken_run_is_reported(self):
        code, out = self.prove(self.item(), test=f"[ ! -e left ] && {{ {sys.executable} check.py || {{ touch left; false; }}; }}")
        self.assertEqual(code, 2, out)
        self.assertIn("no longer pass", out)

    def test_kill_restores_the_file(self):
        slow = f"grep -q True shop.py && sleep 30; {sys.executable} check.py"
        proc = subprocess.Popen(self.args(slow), stdin=subprocess.PIPE, cwd=self.dir, text=True,
                                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        proc.stdin.write(json.dumps([self.item()]))
        proc.stdin.close()
        deadline = time.time() + 10
        while self.code.read_text() == CODE and time.time() < deadline:
            time.sleep(0.02)
        self.assertNotEqual(self.code.read_text(), CODE, "the break was never applied")
        proc.send_signal(signal.SIGTERM)
        proc.wait(timeout=10)
        self.assertEqual(self.code.read_text(), CODE)


if __name__ == "__main__":
    unittest.main()
