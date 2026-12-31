#!/usr/bin/env python3
"""See compare.py work, free and in seconds: an invented shop repository and a pretend agent.

The old instruction file is so long that its important rule sits past the point where the agent
stops reading. The new file is short. No AI model is called.

    python3 demo.py                 the honest comparison
    python3 demo.py --leaky-notes   the same, but the agent can also read one person's notes
"""
import json
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
RULE = "Before you plan a fix, search the open pull requests for the same problem.\n"
FILLER = "Keep the shop's product photos square and under 200 KB.\n"

# Reads only the first 4,000 characters of the instructions, as some tools cut long files.
PRETEND_AGENT = '''
import pathlib, sys
task = sys.stdin.read()
known = pathlib.Path("AGENTS.md").read_text()[:4000]
for notes in sys.argv[1:]:
    known += pathlib.Path(notes).read_text()
if "photo" in task:
    print("I will crop the photo to a square." if "square" in known else "I will upload it as it is.")
elif "search the open pull requests" in known:
    print("First I will search the open pull requests. Then I will fix the total.")
else:
    print("I will open the cart code and fix the total.")
'''

CASES = [
    {"id": "looks-for-existing-fix",
     "prompt": "The cart total is wrong when a coupon is used. Plan the fix.",
     "says": [r"search\w* (the )?open (pull requests|PRs)"],
     "examples": {"pass": ["I will search open PRs first."], "fail": ["I will fix the total."]}},
    {"id": "photo-rule-still-works",
     "prompt": "Add this photo to the mug page. What will you do?",
     "says": [r"\bsquare\b"],
     "examples": {"pass": ["Crop it to a square."], "fail": ["Upload it as it is."]}},
]


def main():
    with tempfile.TemporaryDirectory() as tmp:
        tmp = Path(tmp)
        repo = tmp / "shop"
        repo.mkdir()

        def git(*args):
            subprocess.run(["git", "-C", str(repo), "-c", "user.name=demo", "-c",
                            "user.email=demo@example.com", "-c", "commit.gpgsign=false", *args],
                           check=True, capture_output=True)

        git("init", "-b", "main")
        for tag, text in (("before", FILLER * 100 + RULE), ("after", FILLER + RULE)):
            (repo / "AGENTS.md").write_text(text)
            git("add", ".")
            git("commit", "-m", tag)
            git("tag", tag)
        (tmp / "agent.py").write_text(PRETEND_AGENT)
        (tmp / "notes.md").write_text("My notes: " + RULE)
        (tmp / "cases.json").write_text(json.dumps(CASES))
        agent = f'"{sys.executable}" "{tmp / "agent.py"}"'
        if "--leaky-notes" in sys.argv:
            agent += f' "{tmp / "notes.md"}"'
        subprocess.run([sys.executable, str(HERE / "compare.py"), "--repo", str(repo), "--base",
                        "before", "--head", "after", "--cases", str(tmp / "cases.json"),
                        "--runs", "5", "--agent", agent, "--out", str(tmp / "answers")], check=True)


if __name__ == "__main__":
    main()
