---
name: "change-base"
description: "Make a change to `base/base` (the shared `luckydonald/base` files, like `scripts/°base/`, hooks, skills, settings) out of another project which uses it: fix and test it in that project first, commit it upstream with code, docs, test and the user's instruction, clean the history, push it fast-forward only, then commit it in the own repository with a reference to the upstream commit. Use whenever a script, hook or skill which came from the base needs a fix or a new feature while working in another repository, or the user says 'fix that in base/base', 'push that to base', 'add that to the base' or 'upstream this'."
---

# Change the base out of another project

*Own repository* is the project where the problem occurred, *upstream* is `base/base`.
The shared files have the same paths in both, e.g. `scripts/°base/…` and `ai/skills/…`.
To only pull in the newest base, use `/install-base` instead.

Do the steps in this order.
The commit in the own repository comes last, because it names the upstream commit, and that hash is only final after the push.

## 1. Implement it where the problem occurred

Change the files in the own repository first, where the real case is at hand.
Don't commit yet.
Keep a change to the project's own files apart from it, that is a commit of its own.

## 2. Check that it works

Run the script, hook or skill on the case which failed, and look at the result.
A green test does not replace this.

## 3. Write the test

- Tests live in `scripts/°base/tests/test_<name>.py`.
- For a change to something which exists, the test has to reproduce the problem: it fails without the change and passes with it.
  Run it both ways and keep the two results for the report.
  For the run without the change, put the old version of the changed file in place for a moment (`git show HEAD:<path>`), and restore the new one afterwards.
- Use neutral example data, nothing from the own project.

Run the new test, then the whole suite:

```bash
uv run --project scripts/°base python -m unittest discover -s scripts/°base/tests -p "test_<name>.py"
uv run --project scripts/°base python -m unittest discover -s scripts/°base/tests
```

## 4. Commit upstream

1. **Get a clean checkout.**
   Never work in a base checkout which has changes of somebody else.
   Fetch, then make a worktree from the newest upstream state:
   ```bash
   git -C <base checkout> fetch base
   git -C <base checkout> worktree add -b <topic> <new directory> base/base
   ```
   Read its `ai/°base/AGENTS.md`, mainly the parts about the commit format and `[source repo]`.
   If the local branch `base` has commits which are not pushed yet, they are not in this worktree. Tell the user about them, and don't push them along.
2. **Bring the change over**, only the files which belong to it, and run the tests there again.
3. **Look for dirty commits**, i.e. automatic `ai:` commits which were never folded into a work commit:
   ```bash
   scripts/dirty_ai_commits.py
   ```
   - `unpushed` ones are folded by the rules of `/commit-with-lplp-style`.
   - `pushed` ones are the user's decision. Ask, per commit or group: clean it up, or leave it as it is?
     Record the ones to leave with `scripts/dirty_ai_commits.py --allow <commit>…`.
     It writes to `ai/°base/.allowed-dirty-commits`, one full commit hash per line and nothing else, and from then on skips them. Commit that file, too.
     In every other repository the file is `ai/.allowed-dirty-commits`.
     Cleaning up pushed commits rewrites published history, see step 5.
4. **Commit** with `/commit-with-lplp-style`. One commit has all of:
   - the code and its test,
   - the documentation, if there is something to say: `ai/°base/AGENTS.md`, the skill, or the `README.md` next to it,
   - the user's instruction in `ai/°base/prompt.md`, never in `ai/prompt.md`, as a new `❯ …` entry at the end.
     Keep the original wording, intention and reasoning.
     Leave out what only addresses the upstream repository ("fix in base/base: …", "push that to base"), since this is where it is committed, and everything private of the own project.
5. **Squash** the automatic commits which came in meanwhile into the commit they belong to, and check with `scripts/dirty_ai_commits.py base/base..HEAD` that none is left.
6. **Remember the hash**: `git rev-parse HEAD`.

## 5. Push, fast-forward only

Rebase onto the newest `base/base` first, if it has moved, then test again and take the new hash.
Look at what goes out, `git log --oneline base/base..HEAD`: it has to be your commits and nothing else.

Push only if `HEAD` still is the commit you checked:

```bash
test "$(git rev-parse HEAD)" = "<expected full hash>" && git push base <expected full hash>:refs/heads/base
```

- Without `--force` and without a `+` in front of the hash, git rejects everything which is not a fast-forward.
  If that happens, somebody else has pushed: fetch, rebase, test, and use the new hash.
- If the `test` fails, a hook has committed something on top. Fold it in (step 4.5) and use the new hash.
- **Rewritten history which was already pushed needs the user's confirmation.** Never do that automatically. Use `/clean-unpushed-history` for the summary, the `continue`, and the leased push.

Verify it with `git fetch base && git rev-parse base/base`, which has to print the expected hash.
Then remove the worktree with `git worktree remove <directory>`.

## 6. Commit in the own repository

The same change as upstream, with the original prompt squashed in, unless that one is already part of an earlier, bigger commit.

- **Commit message**: like upstream, plus a line which names the upstream commit in GitHub's short format, `owner/repository@hash`:
  ```
  Upstream: luckydonald/base@0123456789abcdef0123456789abcdef01234567
  ```
  Always write the full 40 characters. GitHub turns it into a link and shows it as `luckydonald/base@0123456`.
- **`ai/prompt.md`**: add the same reference below the instruction, as a Markdown link, because GitHub doesn't link hashes in files by itself:
  ```md
  > Upstream: [luckydonald/base@0123456](https://github.com/luckydonald/base/commit/0123456789abcdef0123456789abcdef01234567)
  ```
  This is needed even if the instruction itself is already committed elsewhere, e.g. with a block of several tasks.
  When the project later updates to the newer base, the change itself drops out of this commit since the base has it already.
  The link keeps the commit from becoming empty and getting lost.

If the push of step 5 still waits for the user, stop before this step. A hash which was never pushed is a dead link.

## Report

Name the upstream commit and the own commit with their hashes, the test result without and with the change, and everything which still waits for the user.
