# prove-tests

A skill for Claude Code and other agents that checks whether a test can fail. It breaks the code on purpose, confirms that the test notices, and puts the code back.

Agents write tests that pass. Some of them would still pass with the feature deleted. This catches those while the change is fresh.

```
CAUGHT  limit check removed (1.2s)
MISSED  limit moved by one (1.1s): the tests still pass with the code broken
1 of 2 breaks caught. Files restored, tests pass.
```

## What makes a result count

- The tests must pass before anything is broken, and at least one must run. The script recognizes the "no tests" messages of common runners.
- The failure must print the text you predicted, so a syntax error is not proof.
- Files are restored after every break, also on Ctrl-C, a timeout or a normal kill. If someone else edits the file during the run, their edit stays and the original is saved to a temporary file.

## Install

```bash
git clone --depth 1 https://github.com/jubscodes/harness ~/.harness
cp -r ~/.harness/skills/prove-tests ~/.claude/skills/
```

For one project only, copy it into the project's `.claude/skills/` instead.

## Use

```
prove the tests you just wrote
would this test catch the bug?
why did the tests not catch this?
```

The script also works alone: `python3 scripts/prove.py --help`.

## Requirements

- Python 3.9 or later, standard library only
- macOS or Linux
- Any test runner that exits with a non-zero code on failure

Run its own tests with `python3 -I scripts/test_prove.py`.
