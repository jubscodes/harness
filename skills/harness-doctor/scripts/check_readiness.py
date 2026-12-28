#!/usr/bin/env python3
"""Could an agent work alone in a fresh clone of this repo?

Usage: check_readiness.py [REPO_DIR]

Reads only what git tracks, because that is all a fresh clone or a cloud
session gets. It never runs anything from the repo, so a YES means "the file
is there", not "it works": follow the recipe once in a fresh clone to know.

  YES   found, with the file that shows it
  LOOK  something to read or decide, the script can't
  NO    not found
  N/A   does not apply here
"""
import json
import os
import re
import subprocess
import sys
from pathlib import Path

MAX_BYTES = 400_000
SKIP_DIRS = {".git", "node_modules", "vendor", "dist", "build", ".next", ".venv", "venv", "target"}
# Copies and samples of other projects say nothing about this one.
NOT_THIS_REPO = re.compile(r"(^|/)(fixtures?|examples?|_?templates?|node_modules|vendor|third_party|testdata)/")

RECIPE = re.compile(r"(^|/)\.(claude|agents)/skills/(verify|run-(?!(?:unit-?)?tests?/|lint|evals?/|checks?/)[^/]+)/SKILL\.md$")
BROWSER_CONFIG = re.compile(r"(^|/)(playwright|cypress)[\w.-]*\.config\.[cm]?[jt]s$|(^|/)cypress\.config\.[cm]?[jt]s$")
TEST_SCRIPT = re.compile(r"^(test|check|verify)([:_-].+)?$")
APP_SCRIPT = re.compile(r"^(dev|start|serve|preview)$")
ACCOUNT_NAME = re.compile(r"(SECRET|TOKEN|PASSWORD|API_?KEY|PRIVATE_KEY|CLIENT_ID|APP_ID|_KEY)$")
LOGIN = re.compile(r"storageState|PASSWORD|\bOTP\b|auth\.setup", re.I)
TEST_RUN = re.compile(
    r"\b(vitest|jest|pytest|playwright|cypress|mocha|rspec|phpunit|tox|ctest)\b|\b(cargo|go|swift|dotnet|mix|deno|make|gradlew?|mvn)\b.*\btest\b"
    r"|\b(npm|pnpm|yarn|bun|bunx|npx|turbo|nx|just|task)\b.*\b(test|check)|\b(uv|poetry)\b.*\btest"
    r"|\bgradlew?\b.*test|\bmvnw?\b.*\bverify\b|\b(rails|rake)\s+test|\bxcodebuild\b.*\btest|\bunittest\b|\bbats\s|Invoke-(\w*)Pester", re.I)
TEST_FILE = re.compile(
    r"\.(test|spec)\.[cm]?[jt]sx?$|(^|/)test_[^/]*\.py$|_test\.(py|go|dart|exs|rb)$|_spec\.rb$|\.Tests\.ps1$|\.bats$"
    r"|(Test|Tests|Spec)\.(kts?|java|swift|cs|scala|groovy|php)$")
# Standard root commands: (file at the root, command to show, how the docs may write it).
STANDARD = (
    (r"^Package\.swift$", "swift test", r"swift test|xcodebuild\b.*\btest"),
    (r"^(gradlew|build\.gradle(\.kts)?)$", "./gradlew test", r"\bgradlew?\b.*test"),
    (r"^(mvnw|pom\.xml)$", "mvn test", r"\bmvnw?\b.*\b(test|verify)\b"),
    (r"^mix\.exs$", "mix test", r"\bmix test\b"),
    (r"^bin/rails$", "bin/rails test", r"\brails test\b|\brspec\b"),
    (r"^Rakefile$", "rake", r"\brake\b|\brspec\b"),
    (r"^[^/]+\.slnx?$", "dotnet test", r"\bdotnet test\b"),
)
SCHEDULE = re.compile(r"^\s+schedule:\s*(#.*)?$", re.M)
PULL_REQUEST = re.compile(r"^\s*(-\s*)?pull_request(_target)?\s*:?\s*(#.*)?$|^on:.*\bpull_request\b", re.M)


def tracked_files(root):
    """Paths git tracks, or every file when this is not a git repo."""
    out = subprocess.run(["git", "-C", str(root), "ls-files", "-z"], capture_output=True)
    if out.returncode == 0:
        return sorted(p for p in out.stdout.decode("utf-8", "replace").split("\0") if p), True
    found = []
    for base, dirs, names in os.walk(root):
        dirs[:] = [d for d in dirs if d not in SKIP_DIRS]
        found += [Path(base, n).relative_to(root).as_posix() for n in names]
    return sorted(found), False


class Repo:
    def __init__(self, root):
        self.root = Path(root).resolve()
        files, self.is_git = tracked_files(self.root)
        self.files = [f for f in files if not NOT_THIS_REPO.search(f)]

    def read(self, path):
        try:
            with open(self.root / path, encoding="utf-8", errors="replace") as fh:
                return fh.read(MAX_BYTES)
        except OSError:
            return ""

    def match(self, pattern):
        rx = re.compile(pattern, re.I) if isinstance(pattern, str) else pattern
        return [f for f in self.files if rx.search(f)]

    def scripts(self):
        """{package.json path: {script name: command}}, root first."""
        found = {}
        for path in sorted(self.match(r"(^|/)package\.json$"), key=lambda p: p.count("/")):
            try:
                scripts = json.loads(self.read(path)).get("scripts")
            except (ValueError, AttributeError):
                continue
            if isinstance(scripts, dict):
                found[path] = {k: v for k, v in scripts.items() if isinstance(v, str)}
        return found


def some(items, limit=3):
    items = list(dict.fromkeys(items))
    return ", ".join(items[:limit]) + (f" and {len(items) - limit} more" if len(items) > limit else "")


def test_command(repo):
    """The commands that check the repo, as text to look for in the docs."""
    names = [n for n, cmd in repo.scripts().get("package.json", {}).items()
             if TEST_SCRIPT.match(n) and "no test specified" not in cmd]
    # "check:colors" is one check. Where "test" or "check" exists, that is the command to know.
    names = [n for n in names if n in ("test", "check", "verify")] or names
    if names:
        return [f"package.json: {n}" for n in names], names
    for path in ("Makefile", "justfile", "Justfile", "Taskfile.yml"):
        if path in repo.files and re.search(r"^\s*(test|check)\b[^=\n]*:(?!=)", repo.read(path), re.M):
            return [f"{path}: test"], ["test"]
    for path, word in (("Cargo.toml", "cargo test"), ("go.mod", "go test")):
        if path in repo.files:
            return [word], [word]
    if {"pyproject.toml", "setup.py", "tox.ini", "pytest.ini"} & set(repo.files) and repo.match(r"(^|/)test_[^/]*\.py$|_test\.py$"):
        return ["Python tests"], ["pytest", "unittest", "tox"]
    if repo.match(TEST_FILE):          # these files also exist in projects without a single test
        for path, shown, written in STANDARD:
            if any(re.search(path, f) for f in repo.files):
                return [shown], [re.compile(written)]
    return [], []


def check_tests(repo):
    shown, _ = test_command(repo)
    if shown:
        return "YES", some(shown)
    loose = repo.match(TEST_FILE)
    if loose:
        return "LOOK", f"{len(loose)} test files, but no one command at the root that runs them"
    return "NO", "no test files and no test command"


def check_told(repo):
    _, words = test_command(repo)
    contract = [f for f in ("CLAUDE.md", ".claude/CLAUDE.md", "AGENTS.md") if f in repo.files]
    code = {f: "\n".join(re.findall(r"`[^`\n]+`|^```.*?^```", repo.read(f), re.S | re.M)) for f in contract}
    named = [f for f in contract if any("test" in m.group().lower() for m in TEST_RUN.finditer(code[f]))]
    if not words:
        if named:
            return "LOOK", f"{some(named)} names a test command, but no root command was found to compare it with"
        return "NO", "no instruction file names a test command, and there is none at the root"

    def names_it(path):
        # A script name alone ("test", "check") is an ordinary word, so ask for the runner before it.
        return any(w.search(repo.read(path)) if isinstance(w, re.Pattern) else
                   re.search(r"\b(npm|pnpm|yarn|bun|make|just|task|turbo)\b[^\n`]*\b" + re.escape(w) + r"\b"
                             if w.isidentifier() or ":" in w or "-" in w else re.escape(w), repo.read(path))
                   or (w in ("pytest", "unittest", "tox") and w in repo.read(path)) for w in words)

    told = [f for f in contract if names_it(f)]
    if told:
        return "YES", some(told)
    if named:
        return "LOOK", f"{some(named)} names a test command, but not the one found at the root ({some(test_command(repo)[0], 1)})"
    where = "it is only in the README, which Claude Code does not load by itself" if any(
        names_it(f) for f in repo.match(r"^README(\.\w+)?$")) else "no instruction file or README names it"
    return "LOOK" if "README," in where else "NO", (f"{contract[0]} does not say how to run the tests; {where}" if contract
                                                else f"no CLAUDE.md or AGENTS.md; {where}")


def app_starts(repo):
    found = [f"{path}: {n}" for path, scripts in repo.scripts().items() for n in scripts if APP_SCRIPT.match(n)]
    return found + repo.match(r"^(Procfile|(docker-)?compose[\w.-]*\.ya?ml|manage\.py)$")


def check_recipe(repo):
    recipes = repo.match(RECIPE)
    if recipes:
        return "YES", some(recipes)
    if repo.is_git:
        local = [p.relative_to(repo.root).as_posix() for d in ("verify", "run-*")
                 for p in repo.root.glob(f".claude/skills/{d}/SKILL.md")
                 if RECIPE.search(p.relative_to(repo.root).as_posix())]
        if local:
            return "LOOK", f"{some(local)} exists here but is not committed, so a fresh clone won't have it"
    configs = repo.match(BROWSER_CONFIG)
    if configs:
        starts = [c for c in configs if "webServer" in repo.read(c)]
        folders = {str(Path(c).parent) for c in configs}
        near = [f for f in repo.files if re.search(r"\.[cm]?[jt]s$", f) and any(
            (d != "." and f.startswith(d + "/")) or (d == "." and re.match(r"(e2e|browser|tests?/e2e|playwright)/", f))
            for d in folders)]
        login = [f for f in near + configs if LOGIN.search(repo.read(f))]
        login.sort(key=lambda f: not re.search(r"auth|login|setup", f))
        if login:
            return "LOOK", f"browser tests need a login ({some(login, 1)}): can a fresh clone get one?"
        if starts:
            return "YES", f"{some(starts)} starts the app and tests it in a browser"
        return "LOOK", f"{some(configs)} expects an app that is already running"
    apps = app_starts(repo)
    if apps:
        return "NO", f"it has an app ({some(apps)}) and no recorded way to open it and check a change"
    return "N/A", "no app to start was found, so the tests may be enough"


def check_accounts(repo):
    names = {}
    samples = repo.match(r"(^|/)\.env[\w.]*\.?(example|sample|template)$|(^|/)\.env\.(example|sample|template)[\w.]*$")
    if not samples:
        return "N/A", "no .env example to read, so nothing here says it needs an account"
    for path in samples:
        for name, value in re.findall(r"^\s*(?:export\s+)?([A-Z][A-Z0-9_]*)=[ \t]*([^\n#]*)", repo.read(path), re.M):
            value = value.strip().strip("\"'")
            if ACCOUNT_NAME.search(name) and (not value or re.match(r"(your|<|xxx|\.\.\.|change|replace)", value, re.I)):
                names.setdefault(name, path)
    if names:
        return "LOOK", (f"{len(names)} keys or logins are blank in {some(names.values(), 2)} ({some(names)}): "
                        "which screens or tests work without them?")
    return "YES", f"no blank keys or logins in {some(samples)}"


def check_ci(repo):
    flows = [f for f in repo.match(r"^\.github/workflows/[^/]+\.ya?ml$")]
    on_pr = [f for f in flows if PULL_REQUEST.search(repo.read(f))]
    # Comments name test runners too, so drop them first.
    tested = [f for f in on_pr if TEST_RUN.search(re.sub(r"(^|\s)#.*", "", repo.read(f)))]
    if tested:
        return "YES", some(tested)
    if on_pr:
        return "LOOK", f"{some(on_pr)} runs on pull requests, but no test command was recognized"
    other = repo.match(r"^(\.gitlab-ci\.yml|\.circleci/config\.yml|azure-pipelines\.yml|Jenkinsfile|bitbucket-pipelines\.yml)$")
    if other:
        return "LOOK", f"{some(other)}: this script only reads GitHub Actions"
    return "NO", "nothing runs on a pull request"


def check_principles(repo):
    kinds = {
        "product": r"(^|/)(product|product[-_]principles|principles)\.(md|mdx)$",
        "design": r"(^|/)(design|design[-_]principles|design[-_]system)\.(md|mdx)$",
        "threat model": r"(^|/)(threat[-_]?model[\w-]*|security)\.(md|mdx)$",
    }
    has, lacks = [], []
    for kind, pattern in kinds.items():
        # Hidden folders hold tool files and skills, not decisions about this product.
        paths = [f for f in repo.match(pattern) if not re.search(r"(^|/)\.[^/]+/", f) or f.startswith(".claude-security/")]
        if kind == "threat model":
            paths = [f for f in paths if re.search(r"threat|attacker|adversar|trust boundar", repo.read(f), re.I)]
        if paths:
            has.append(f"{kind} ({some(paths, 1)})")
        else:
            lacks.append(kind)
    if not lacks:
        return "YES", some(has)
    if not has:
        return "NO", "no product, design or threat model file by those names. They may have another name, or this repo may not need them"
    return "LOOK", f"found {some(has)}; no file named for: {', '.join(lacks)}"


def check_upkeep(repo):
    found = [f for f in repo.match(r"^\.github/workflows/[^/]+\.ya?ml$") if SCHEDULE.search(repo.read(f))]
    found += repo.match(r"^\.github/dependabot\.ya?ml$|^(\.github/)?renovate\.json5?$|^\.renovaterc(\.json)?$")
    note = "Claude's own scheduled tasks are not stored in the repo, so ask"
    return ("LOOK", f"{some(found, 4)}: read what each covers. {note}") if found else ("NO", f"none in the repo. {note}")


CHECKS = [
    ("One command runs the tests", check_tests),
    ("Claude is told that command", check_told),
    ("A way to open the app and check a change", check_recipe),
    ("Works without private accounts", check_accounts),
    ("Tests run on every pull request", check_ci),
    ("Principles and threat model written down", check_principles),
    ("Scheduled upkeep", check_upkeep),
]


def report(root):
    repo = Repo(root)
    return [(label, *check(repo)) for label, check in CHECKS]


def main(argv):
    root = argv[1] if len(argv) > 1 else "."
    if not Path(root).is_dir():
        print(f"check_readiness: no such folder: {root}", file=sys.stderr)
        return 1
    for label, status, detail in report(root):
        print(f"{status:<4}  {label}\n      {detail}")
    print("\nYES means the file is there, not that it works. Follow it once in a fresh clone to know.")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
