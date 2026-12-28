---
name: prove-tests
description: Use when a test was just written or changed, a bug fix ships with a regression test, or someone asks "would this test catch it?", "prove the test", "is this test real?" or "why did the tests not catch this?". Breaks the code on purpose, checks that the test fails for the right reason, and restores the code.
license: MIT
metadata:
  author: jubscodes
  version: "1.0"
---

# Prove tests

A passing test shows that the test passes. It does not show that the test would notice the bug. Break the behavior the test claims to protect, and watch it fail. If it stays green, the test protects nothing yet.

## 1. Name what each test protects

For each new or changed test, write one sentence: "This fails if ___." Fill the blank with a behavior a user or caller would notice. If you can't fill it, the test has no job: rewrite or remove it.

## 2. Pick the smallest break for each sentence

Change the **code under test**, never the test. One break per behavior.

| The test protects | Break it by |
|---|---|
| A guard or permission check | making the condition never fire |
| A limit or boundary | moving it by one (`<=` to `<`) |
| A bug fix | putting the file back to the version before the fix (`from_ref`) |
| A calculation | dropping one term or swapping a sign |
| A call that must happen | removing the call |
| An error path | swallowing the error |
| A mapping or label | swapping two entries |

The broken code must still compile and run. A syntax error turns every test red and proves nothing.

`from_ref` replaces the whole file, so it only works when the old file still fits the rest of the code. If it doesn't, write the old lines as an `old`/`new` edit.

## 3. Run it

Write the plan to a scratch path outside the repo, then run from the repo root:

```bash
python3 <this skill's folder>/scripts/prove.py --test "<command for just these tests>" /tmp/plan.json
```

```json
[
  {
    "name": "limit check removed",
    "file": "src/cart.ts",
    "old": "if (total > limit) throw",
    "new": "if (false) throw",
    "expect": "expected function to throw"
  },
  { "name": "code before the fix", "file": "src/cart.ts", "from_ref": "origin/main", "expect": "expected 2" }
]
```

- `old` must match exactly once in the file.
- `expect` is text the **failing** run prints: the assertion message, not the test's name if the runner also lists passing tests. If you can't predict it, run once with your best guess and read the output under `UNCLEAR`. Only copy text that names the behavior you broke: a bare `AssertionError` is refused, because any failure prints it.
- If the break should make the code hang, write `"expect_timeout": true` instead of `expect`, and pass a short `--timeout`.
- Call the test runner directly. A task runner with its own cache can replay an old pass.
- Let nothing else edit or test this checkout during the run. In a shared checkout, use a separate worktree.

The script runs the tests clean first, applies one break at a time, restores each file, and ends with a clean run. It works on uncommitted changes and doesn't touch git. Only `kill -9` or a power cut can leave a break behind; after one, check `git diff`.

## 4. Act on the result

| Result | Meaning | Do |
|---|---|---|
| `CAUGHT` | The test failed for the expected reason | Keep it |
| `MISSED` | The code is broken and the tests pass | Strengthen the test, then run the same break again |
| `UNCLEAR` | It failed for another reason, or timed out | Read the output, fix the break or `expect`, run again |
| `STOPPED` | Nothing could be judged | Fix what the message names |

For `MISSED`, first check that the break changes behavior at all. If no caller could tell the difference, pick another break and say so. If every break is `MISSED`, check that the command really runs these tests. Otherwise the usual causes are an assertion that is too loose, a mock that replaces the code you broke, or a setup that never reaches it.

**Never** loosen `expect`, choose an easier break, or drop a break to get a clean result.

## 5. Report

One line per break: what you broke, which test caught it, and anything still `MISSED` or not tried. "3 of 3 breaks caught" covers those three breaks. It does not mean the code is fully tested.

## When to skip it

Skip it for snapshots, generated code, and tests you only moved or renamed. For a suite too slow to run several times, prove the riskiest behavior and say what you left out. For whole-codebase scores, use a mutation testing tool such as Stryker, mutmut or cargo-mutants.
