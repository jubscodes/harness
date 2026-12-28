#!/usr/bin/env python3
"""Tests for scripts/check_readiness.py. Run: python3 tests/test_check_readiness.py

Each case is a small git repo built from a dict of files, and the status one
question must give for it. A pair that differs by one file or line shows that
the status follows that file or line.
"""
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parent.parent / "scripts"
sys.dont_write_bytecode = True
sys.path.insert(0, str(SCRIPTS))
import check_readiness as cr  # noqa: E402


def pkg(**scripts):
    return json.dumps({"scripts": {k.replace("__", ":"): v for k, v in scripts.items()}})


PR_TEST = "on:\n  pull_request:\njobs:\n  t:\n    steps:\n      - run: npm test\n"
SERVER = "export default { webServer: { command: 'npm run dev' } };"

# name: (question, files, status)
CASES = {
    "tests_script": (cr.check_tests, {"package.json": pkg(test="vitest run")}, "YES"),
    "tests_npm_placeholder": (cr.check_tests, {"package.json": pkg(test='echo "Error: no test specified" && exit 1')}, "NO"),
    "tests_files_without_command": (cr.check_tests, {"package.json": pkg(dev="vite"), "src/a.test.ts": ""}, "LOOK"),
    "tests_only_in_fixtures": (cr.check_tests, {"fixtures/a.test.ts": ""}, "NO"),
    "tests_makefile": (cr.check_tests, {"Makefile": "test:\n\tgo test ./...\n"}, "YES"),
    "tests_makefile_variable": (cr.check_tests, {"Makefile": "test := 1\n"}, "NO"),

    "tests_gradle": (cr.check_tests, {"gradlew": "", "app/src/test/java/a/CartTest.kt": ""}, "YES"),
    "tests_gradle_template_without_tests": (cr.check_tests, {"gradlew": "", "app/src/main/Cart.kt": ""}, "NO"),
    "tests_swift_app_without_command": (cr.check_tests, {"App/Tests/CartTests.swift": ""}, "LOOK"),
    "tests_rails": (cr.check_tests, {"bin/rails": "", "test/models/cart_test.rb": ""}, "YES"),
    "tests_elixir": (cr.check_tests, {"mix.exs": "", "test/cart_test.exs": ""}, "YES"),
    "tests_powershell": (cr.check_tests, {"tests/Cart.Tests.ps1": ""}, "LOOK"),
    "tests_capital_justfile": (cr.check_tests, {"Justfile": "test *args:\n    go test ./...\n"}, "YES"),

    "told_gradle_module_task": (cr.check_told, {"gradlew": "", "a/CartTest.kt": "", "CLAUDE.md": "`./gradlew :app:testDebugUnitTest`"}, "YES"),
    "told_gradle_build_only": (cr.check_told, {"gradlew": "", "a/CartTest.kt": "", "CLAUDE.md": "`./gradlew build`"}, "NO"),
    "told_another_command": (cr.check_told, {"package.json": pkg(test="x"), "CLAUDE.md": "`go test ./...`"}, "LOOK"),
    "told_in_contract": (cr.check_told, {"package.json": pkg(test="x"), "CLAUDE.md": "Run `npm test`."}, "YES"),
    "told_in_agents": (cr.check_told, {"package.json": pkg(test="x"), "AGENTS.md": "Run `pnpm run test`."}, "YES"),
    "told_word_only": (cr.check_told, {"package.json": pkg(test="x"), "CLAUDE.md": "Always test your work."}, "NO"),
    "told_part_command_only": (cr.check_told, {"package.json": pkg(test="x", check__colors="y"), "CLAUDE.md": "`npm run check:colors`"}, "NO"),
    "told_readme_only": (cr.check_told, {"package.json": pkg(test="x"), "README.md": "`npm test`"}, "LOOK"),
    "told_no_root_command": (cr.check_told, {"CLAUDE.md": "Run `npm run test:unit -w app`."}, "LOOK"),
    "told_nothing": (cr.check_told, {"CLAUDE.md": "Make sure to test."}, "NO"),

    "recipe_verify_skill": (cr.check_recipe, {"package.json": pkg(dev="x"), ".claude/skills/verify/SKILL.md": "x"}, "YES"),
    "recipe_run_skill_nested": (cr.check_recipe, {"apps/web/.claude/skills/run-web/SKILL.md": "x"}, "YES"),
    "recipe_run_tests_is_not_opening_the_app": (cr.check_recipe, {"package.json": pkg(dev="x"), ".claude/skills/run-tests/SKILL.md": "x"}, "NO"),
    "recipe_other_skill": (cr.check_recipe, {"package.json": pkg(dev="x"), ".claude/skills/pdf/SKILL.md": "x"}, "NO"),
    "recipe_browser_tests_start_app": (cr.check_recipe, {"playwright.config.ts": SERVER, "e2e/home.spec.ts": "test()"}, "YES"),
    "recipe_browser_tests_need_login": (cr.check_recipe, {"playwright.config.ts": SERVER, "e2e/home.spec.ts": "fill(process.env.PASSWORD)"}, "LOOK"),
    "recipe_browser_tests_need_running_app": (cr.check_recipe, {"playwright.config.ts": "export default {}"}, "LOOK"),
    "recipe_app_without_one": (cr.check_recipe, {"apps/web/package.json": pkg(dev="next dev")}, "NO"),
    "recipe_library": (cr.check_recipe, {"package.json": pkg(build="tsc")}, "N/A"),

    "accounts_blank": (cr.check_accounts, {".env.example": "STRIPE_SECRET=\nPORT=3000\n"}, "LOOK"),
    "accounts_placeholder": (cr.check_accounts, {".env.example": "OPENAI_API_KEY=your-key-here\n"}, "LOOK"),
    "accounts_filled": (cr.check_accounts, {".env.example": "APP_SECRET=dev-only\nPORT=\n"}, "YES"),
    "accounts_no_example": (cr.check_accounts, {"README.md": ""}, "N/A"),

    "ci_tests_on_pr": (cr.check_ci, {".github/workflows/ci.yml": PR_TEST}, "YES"),
    "ci_tests_on_push_only": (cr.check_ci, {".github/workflows/ci.yml": PR_TEST.replace("pull_request", "push")}, "NO"),
    "ci_test_only_in_comment": (cr.check_ci, {".github/workflows/ci.yml": PR_TEST.replace("- run: npm test", "- run: echo hi # npm test")}, "LOOK"),
    "ci_linter_only": (cr.check_ci, {".github/workflows/ci.yml": PR_TEST.replace("npm test", "uv run ruff check")}, "LOOK"),
    "ci_gradle": (cr.check_ci, {".github/workflows/ci.yml": PR_TEST.replace("npm test", "./gradlew testDebugUnitTest")}, "YES"),
    "ci_inline_trigger": (cr.check_ci, {".github/workflows/ci.yml": PR_TEST.replace("on:\n  pull_request:", "on: [push, pull_request]")}, "YES"),

    "principles_all": (cr.check_principles, {"docs/PRODUCT.md": "x", "docs/DESIGN.md": "x", "docs/SECURITY.md": "## Threat model"}, "YES"),
    "principles_none": (cr.check_principles, {"README.md": "x"}, "NO"),
    "principles_security_is_a_contact_page": (cr.check_principles, {"docs/PRODUCT.md": "x", "docs/DESIGN.md": "x", "SECURITY.md": "Email us."}, "LOOK"),
    "principles_in_a_skill": (cr.check_principles, {"docs/PRODUCT.md": "x", ".claude/skills/a/design.md": "x", "docs/SECURITY.md": "threat"}, "LOOK"),
}


def build(folder, files, commit=True):
    for path, text in files.items():
        target = Path(folder, path)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(text)
    subprocess.run(["git", "init", "-q", folder], check=True)
    if commit:
        subprocess.run(["git", "-C", folder, "add", "-A", "-f"], check=True)


class Readiness(unittest.TestCase):
    def test_cases(self):
        for name, (check, files, expected) in CASES.items():
            with self.subTest(name), tempfile.TemporaryDirectory() as tmp:
                build(tmp, files)
                status, detail = check(cr.Repo(tmp))
                self.assertEqual(status, expected, detail)

    def test_upkeep_names_the_schedule_and_never_says_yes(self):
        cron = "on:\n  schedule:\n    - cron: '0 9 * * 1'\n"
        for text, named in ((cron, True), (cron.replace("schedule:", "# schedule:"), False)):
            with self.subTest(named=named), tempfile.TemporaryDirectory() as tmp:
                build(tmp, {".github/workflows/weekly.yml": text})
                status, detail = cr.check_upkeep(cr.Repo(tmp))
                self.assertEqual((status, "weekly.yml" in detail), ("LOOK" if named else "NO", named))

    def test_a_recipe_that_is_not_committed_is_reported(self):
        with tempfile.TemporaryDirectory() as tmp:
            build(tmp, {".claude/skills/verify/SKILL.md": "x"}, commit=False)
            status, detail = cr.check_recipe(cr.Repo(tmp))
            self.assertEqual(status, "LOOK")
            self.assertIn("not committed", detail)

    def test_values_in_env_example_are_never_printed(self):
        with tempfile.TemporaryDirectory() as tmp:
            build(tmp, {".env.example": "A_SECRET=your-hunter2\nB_TOKEN=\n"})
            self.assertNotIn("hunter2", str(cr.report(tmp)))

    def test_scan_shows_it_and_counts_tests_in_a_large_repo(self):
        with tempfile.TemporaryDirectory() as tmp:
            build(tmp, {f"src/some/longer/folder/name/{i}.test.ts": "" for i in range(4000)})
            out = subprocess.run(["bash", str(SCRIPTS / "scan.sh"), tmp], capture_output=True, text=True).stdout
            self.assertIn("test files: found", out)
            self.assertIn("One command runs the tests", out)

    def test_works_outside_git_and_refuses_a_missing_folder(self):
        with tempfile.TemporaryDirectory() as tmp:
            Path(tmp, "go.mod").write_text("module x")
            run = [sys.executable, str(SCRIPTS / "check_readiness.py")]
            self.assertIn("go test", subprocess.run(run + [tmp], capture_output=True, text=True).stdout)
            self.assertEqual(subprocess.run(run + [tmp + "/nope"], capture_output=True).returncode, 1)


if __name__ == "__main__":
    unittest.main()
