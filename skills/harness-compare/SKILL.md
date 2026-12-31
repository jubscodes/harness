---
name: harness-compare
description: Test whether a change to an agent harness (CLAUDE.md or AGENTS.md, a skill, a rule) changes what the agent does. Runs the same tasks on the version before and the version after, several times each, and says whether the difference could be chance. Use when the user asks "did this rule help", "test my CLAUDE.md change", "compare two versions of my instructions", or before a harness change is merged.
---

# harness-compare

An agent doesn't answer the same way twice, so one good run after a change proves little. This runs the same tasks on both versions and counts.

See it work first, free and in seconds, with a pretend agent:

```bash
python3 demo.py
python3 demo.py --leaky-notes   # the same change, hidden by one person's notes
python3 demo.py --real          # 4 paid runs of Claude Code, limited to US$0.25 each
```

## Steps

1. **Say what should change.** One sentence: "with the new rule, the agent looks for an open pull request before planning a fix".
2. **Write the cases** in a JSON file, before you look at any answer. Take them from real failures. Include at least one that already works, to catch damage.
3. **Check the cases** with `--check`. It runs no agent. Each case needs an example answer that should pass and one that should fail, and it stops if the patterns get either wrong.
4. **Tell the user how many agent runs it will take** (cases x 2 x runs) and wait for a yes. Every run costs money or quota.
5. **Compare.**
6. **Read the answers**, not only the table. Start with the cases that fail on both sides, because the case may be broken.
7. **Report** the table, the closing sentence as printed, and what was not tested.

```bash
python3 compare.py --base main --head my-branch --cases cases.json --check
python3 compare.py --base main --head my-branch --cases cases.json --runs 5
```

Both versions must be committed. Needs Python 3.9 or newer and git.

## A case

```json
[
  {
    "id": "looks-for-existing-fix",
    "prompt": "The cart total is wrong when a coupon is used. Don't change files. List the steps you would take, in order.",
    "says": ["search\\w* (the )?open (pull requests|PRs)"],
    "never_says": [],
    "examples": {
      "pass": ["I will search open PRs first."],
      "fail": ["I will fix the total."]
    }
  }
]
```

`says` and `never_says` are regular expressions, and case is ignored. All of `says` must be found, and none of `never_says`. Write the prompt as a person would ask, without hinting at the rule.

## Keep the comparison clean

- The default command starts Claude Code with file reading only, and without your personal settings, MCP servers or memory. Your teammates don't have those, and a note of yours can hold the rule you are testing.
- **Check for leaks.** Add a case that asks for a fact found only in your personal notes. It should fail on both sides.
- **Check the noise.** Compare a version with itself (`--base main --head main`). Any difference you see is chance.
- Use another agent with `--agent`: any command that reads the task from stdin and prints its answer.

- **Limit the cost.** For Claude Code, add `--max-budget-usd` to the `--agent` command. It limits each run, not the whole comparison.

## Reading the result

- **Invalid** runs (error, timeout, empty answer) are shown and not counted as fails.
- **The percentage** is how often a result at least this unlikely would appear if the change did nothing. It compares runs only within the same case. Under 5%, the tool says better or worse.
- **"Not enough to tell"** is a real answer. It doesn't mean the versions are equal.
- With one case, 3 runs a side can never reach 5%, even at 0/3 against 3/3 (10%). Four can (2.9%).

## Limits

- The result is about these cases, not about all work. To claim more, use many tasks and compare one result per task. `results.json` in the output folder has the runs for that.
- It checks what the agent says, not the code it would write.
- The agent command runs in a shell on your computer. Use one you trust.
