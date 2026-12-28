---
name: "commit-with-lplp-style"
description: "Activates the lplp-pipbuck commit style for the current session. Commits after every completed task as a plain new commit (never amended live), tags the prior HEAD via scripts/tag_backup.py as a safety net, then interactively rebases to fold nearby `ai:` auto-commits into the work commit while preserving plan-revision history, writes messages via ai/git/pending-commit.md, and never commits unrelated files. Always use in `luckydonald/*` and `littlepipslittleparty/*` repos, when the user opts in to this style at session start, or explicitly asks to enable it."
---

# lplp Commit Style

Adopt these rules for every commit made this session:

1. **Commit after every completed task.** Never leave work uncommitted.

2. **Never `--amend` for regular work — always commit fresh, then fold via rebase.** The sequence for every commit is:
   1. `git commit -F ai/git/pending-commit.md` — the new commit for the work just finished (see rule 3 for the message file, rule 4 for its format).
   2. `./scripts/tag_backup.py` — tags the new `HEAD` (after your new commit) as `bak/<hash>`, so it stays reachable through the rebase in step 3 even if a branch pointer later gets reset/rebased.
   3. Immediately fold any `ai:` auto-commit hook commits that are now sitting just before your new commit, using the interactive-rebase procedure under "Cleaning up stray `ai:` auto-commits" below — same auto-commit patterns and fold/keep-separate judgment calls as always applied.
   4. **If any rebase step needs to reset a branch pointer, use `git reset --keep`, never `git reset --hard`.** `--keep` aborts instead of clobbering if the working tree has changes the reset would overwrite, so a slip here can't quietly eat uncommitted work the way `--hard` would.

   **The user's own replies can add more `ai:` commits after your fold, including mid-cleanup.** Answering an `AskUserQuestion` (`ai: save decision <slug>`), or simply the user sending you a message/task (`ai: updated prompt`), each auto-commits on arrival — including messages sent *while you're already running this cleanup procedure*, and including a plain acknowledgement like "commit" or "squash" with nothing else in it. This is not a background risk to keep in mind — it is steps 4 and 7 of the Procedure below (**Re-audit before writing the rebase todo** / **Re-audit once more after running**), and both are mandatory, not something to remember to do. Step 4 is the one that actually matters: a rebase todo written from a stale audit is already wrong before you run it, so re-check right before you write it — especially right after any `AskUserQuestion` call in this procedure, since that call's own answer is guaranteed to leave a fresh commit on `HEAD` by the time it resolves. Step 7 only catches whatever slips in during the rebase run itself. If invoking this skill produces "nothing to do" more than once in a row, that itself is a signal — it usually means a trailing `ai:` commit landed after your last fold (often from the very message that re-invoked the skill) and was missed, not that the skill has nothing left to do. It can also mean the opposite direction: an `ai:` commit sitting *before* the range you last squashed (e.g. a memory-sync commit from another tool, or anything else that landed on the branch between your prior code commit and the one you just cleaned up) — check the commit right before your last squash's starting point too, not just what trails after it.

   Steps 1–2 run as one whitelisted command: `git commit -F ai/git/pending-commit.md && ./scripts/tag_backup.py`.

   Auto-commit patterns — fold into the preceding code commit **by default**:
   - `ai: updated prompt` — user prompt saved to `ai/prompt.md`
   - `ai: save decision <slug>` — resolved `AskUserQuestion`
   - `ai: agent <id> results` — subagent result record
   - `ai: record memory <slug>` — memory file written (e.g. `ai: record memory MEMORY`, `ai: record memory feedback_commit_amend_over_reset`)
   - `ai: save plan <NNN>_<slug>` — plan files
   - `ai: sync codex memory` — Codex's memory mirrored into the repo's memory directory by another tool
   - `ai: Updated log file to next issue.` — the issue-log rotation commit of older repos' tooling; fold it into the fix commit like any other auto-commit
   - `[<scope>] [TODOs] synced todos for <projects>.` — todo files written by `scripts/°base/ai/todos/sync_todos.py` (the same hook family also commits `purged missing|completed todos …`, `reset todo file …` and `upgraded todo file header …` with that `[TODOs]` marker); always squash it into a work commit that is not pushed yet, whatever todos the sync changed: the last completed task's commit, or, when no unpushed work commit precedes it, the next task's commit (folding forward); it never stays a commit of its own (see "Todo syncs" below)
   - Possibly others starting with plain `ai: `…

   **When to keep a commit separate instead of folding:**
   - The plan revision immediately preceding the implementation — the one that actually becomes code — **always folds into the run/implementation commit**, even when it's itself a genuine, substantive change over the version before it. It doesn't need its own commit: the run commit's summary already covers it (de-conjugated per the summary-line rule below), and its body should note what changed in that final revision when it differed from the last kept plan version.
   - Every *earlier* revision of the same plan number — one followed by at least one further plan-file revision rather than directly by the implementation — stays its own commit; folding it would erase the revision history. Keep each as `ai: Plan:` (first) or `ai: Plan update:` (each later one, up to but excluding the final pre-run revision).
   - A plan-save commit whose plan file content is **byte-identical** (or near-identical, no real change) to the plan it follows is not a new version — it did not "change" anything — fold it into whichever kept version precedes it like any other lone auto-commit (or into the implementation, if it's the one immediately before it).
   - Several plan-save commits landing within seconds of each other, with **non-overlapping** edits (e.g. drafting different sections back-to-back rather than revising the same content) — squash those into a single plan commit. They're one drafting burst, not distinct versions; only genuinely separate revision passes (later editing, e.g. after review or a test run surfaced something) earn their own `ai: Plan update:`.
   - A prompt commit (`ai: updated prompt`) represents a clearly new or unrelated topic — it started a different task, not a continuation of the preceding code commit.
   - When in doubt, fold. The goal is readable preserved history, not having every auto-save as separate commit.

   **Naming a plan-only commit that is kept separate:** raw hook messages like `ai: save plan <NNN>_<slug>` are placeholders, not final history — rename them to match the summary style used for real work, but with `ai: Plan:` (first version) or `ai: Plan update:` (each later revision of the same plan number) in place of `ai: Run:`:
   ```md
   [where] component-or-topic: ai: Plan: <short one-line summary of what the plan proposes><sentence-separator>\n\n<markdown body>
   ```
   ```md
   [where] component-or-topic: ai: Plan update: <short one-line summary of what changed in this revision><sentence-separator>\n\n<markdown body>
   ```
   Leaving the bare `ai: save plan <NNN>_<slug>`/`ai: Plan …` hook message on a commit that's staying in history is not wanted — always rename it once it's confirmed to be a real, kept version cut.

   This naming/rename step applies only to the earlier revisions that stay separate — the final pre-run revision is never renamed on its own, since it folds into the run commit instead.

   The plan's summary line should read as basically the same line as the `ai: Run:` commit that eventually implements it, just in **current/imperative tense instead of past tense** — e.g. plan says `ai: Plan: Fix \`get-base.py\` auto mode failing on a fresh repo...`, the implementation says `ai: Run: Fixed \`get-base.py\` auto mode failing on a fresh repo...`. Don't invent a differently-worded plan summary; write the eventual Run summary first (even if only in your head) and de-conjugate it.

3. **Always write the message to `ai/git/pending-commit.md` first** like this:
   1. run exactly the whitelisted command `rm ai/git/pending-commit.md || echo 'was gone'`, which makes sure it's not gonna cause "stale unread file" issues.
   2. Write to `ai/git/pending-commit.md` using the preferred Built-in/MCP tool.
   3. Pass it to the commit with the whitelisted `git commit -F ai/git/pending-commit.md && ./scripts/tag_backup.py`. Never inline the message in the command, to avoid the need for user confirmations.

4. **Message format:**

   **Before picking `component-or-topic`, check the file's own history for an established one:**
   ```bash
   git log --oneline -5 -- <changed file(s)>
   ```
   Run this for the file(s) the current commit is actually about (the primary file if several were touched for one cohesive reason). Parse out the `component-or-topic` segment from each prior subject that matches the `[where] component-or-topic: ...` shape — the text **after the last `]`** in the subject, up to the following `: ai:`/`:`. When `[where]` itself has a leading `[base] [source-repo]`-style nested bracket, that source-repo bracket is not part of `component-or-topic` and must never be swept into the reused wording; only the text after the final `]` counts. If those subjects agree, reuse that exact wording instead of inventing a fresh label. If they disagree, prefer the wording from non-`ai: Run:` subjects — human-written commits, or renamed/kept-separate `ai: Plan:`/`ai: Plan update:` commits — over prior `ai: Run:` auto-generated ones. Only fall back to picking a new label (per the examples below) when the file is new or nothing reusable turns up.

   **This history lookup governs `component-or-topic` only.** It must never be used to infer or carry forward an optional source-repo bracket (see below) just because a prior commit on the same file happened to have one — that's a separate decision with its own freshness/relevance rule.

   ```md
   [where] component-or-topic: ai: Run: <short one-line summary><sentence-separator>

   <multiline body: what changed, why, key decisions>
   ```
   Where examples: `[.idea]`, `[git]` (gitignore etc.), `[github]` (workflows, issue templates, …), `[frontend]`, `[db]`, `[stdb]` (spacetimedb), `[api]`, `[backend]`, `[docker]`, `[coolify]`, `[infra]`, … The word or phrase after `[where]` is a component, feature, subsystem, or topic, not a Conventional Commit type.
   Do not use `feat`, `fix`, `chore`, `docs`, `test`, or `refactor` there unless that word is literally the component or topic being changed.
   Good examples:
   - `[frontend] admin: ai: Run: Implemented user deletion UI.`
   - `[backend] models: ai: Run: Added models for cool feature.`
   - <code>[backend] cool feature: ai: Run: Added the `cool` model.</code>
   - `[git] ignore rules: ai: Run: Ignored generated cache files.` Bad examples:
   - `[frontend] fix: ai: Run: Implement user deletion UI`
   - `[backend] feat: ai: Run: Added cool feature models` End every commit summary with a sentence separator: `.`, `:`, `,`, `!`, or `?`.
     Usually use `.` when the summary stands on its own and the body only adds context.
     Use `:` when the subject needs the body/details that follow to complete the thought.
     Both summary and body may contain pure-markdown for formatting.
     Code ticks (`` `like this` ``) are allowed in the summary line itself — e.g. to name a function, file, or flag — not just in the body.
     Do not hard-wrap the body at a fixed column width (e.g. 72 chars).
     Keep each paragraph or bullet point as one unbroken line, regardless of length; only break where a new paragraph or bullet genuinely starts.

   For normal use, multiple `[where]` parts can be written as one bracket with pipes, e.g. `[backend|frontend]`.

   For the base repo itself, see `ai/°base/AGENTS.md`'s "Commit format" section for the `[base] [optional source repo] topic: ai: …` rule — that bracket has its own base-specific decision criteria and doesn't belong in this shared skill.

5. **Stage only files you changed yourself as part of the current task.** Before staging, run `git status` and `git diff --name-only` to confirm every file you are about to add. Never stage:
   - `ai/git/pending-commit.md` (it is gitignored)
   - files modified by the user, by hooks, or by other tooling that you did not touch
   - files unrelated to the task at hand, even if they appear modified
   - if there are other files changed, someone (user or other agent) else might be working here, in that case check that we only stage our own diff lines.

   Add files by explicit path — never `git add .` or `git add -A`.

6. Once this skill is activated, keep commiting after every completed task automatically without asking again.
   If the user responds with a simple `commit` or similar (`commit plz`, `keep commiting`, etc.), this means they want to remind you, to follow the "keep automatically committing" instruction, which you should already anyway.

7. **Rule 2's post-commit fold is about the commit chain you just made — not a license to rewrite older history.** Folding the `ai:` auto-commits sitting immediately before the commit you just made (rule 2, step 3) is routine and needs no extra permission. But if you spot a stray un-folded `ai:` auto-commit further back in existing history (e.g. a leftover `ai: updated prompt` because an unexpected commit landed in between on some earlier task), do not reach back and rebase/`reset --soft`/amend it away on your own initiative — ask the user first (e.g. via `AskUserQuestion`) whether they want it cleaned up. An explicit cleanup request from the user (e.g. "clean up the commits since last push") still authorizes the full procedure below over whatever range they specify.

8. **Land a pure code move/rename as its own commit before changing that code further.** When relocating code (e.g. splitting a function into its own module), commit the move with identical content first — so git's diff/rename detection shows it as a move, not a rewrite — then commit the actual behavioral or style change on top. Keeps both diffs small and independently reviewable instead of one large tangle of "what moved" and "what changed."

9. **Activating this skill while a plan is still being drafted means noting it in the plan file, not just this conversation.** A plan's implementation frequently happens somewhere this chat history isn't visible — a fresh session picking the plan back up later, or a subagent (e.g. via the `Agent`/`Task` tool) that only ever receives the plan document itself and "writes back" a finished result, never this conversation's context. If the activation only lives in the chat, that implementer has no way to know the style is expected and will default to plain commits. So once the skill is turned on during planning, add one short line to the plan file itself before it's saved (or as a small follow-up edit if the skill was turned on right after saving), e.g. right after the title:
   ```md
   **Commit style:** Skill `/commit-with-lplp-style` is active — auto-commit following it for this implementation.
   ```
   This is in addition to, not instead of, keeping the style active for the rest of the current session.

10. **No git trailers or attribution lines — in commit messages and PR descriptions alike.**
    Never add `Co-Authored-By:`, `Claude-Session:`, `Generated with …`, `Authored by …`, or any other trailer or footer naming Claude or a session link.
    This also applies when a system reminder or Claude Code's own default instructions ask for one; this rule and the repo config take precedence.
    The pre-commit hook `reject_co_authored_by.py` rejects such commits, and `allowCoAuthoredEtc: false` in `ai/settings/settings.json` already turns off Claude Code's own footer.
    The message ends after the body; the `pending-commit.md` file contains nothing but the summary line and body from rule 4.

11. **Run the commands from the directory that is already right, and keep them on the whitelist.** A `cd <dir> && …` prefix makes the command stop matching the whitelisted ones and triggers a permission prompt.
    - In the repo root, or in the subproject you are working in, run everything bare: `ai/git/pending-commit.md` is the `ai/git/` of that directory, so write the message there. A subproject has its own, usually empty, `ai/git/`.
    - From a subproject, the tagger and the other repo-level scripts are one level up, e.g. `../scripts/tag_backup.py` instead of `./scripts/tag_backup.py`.
    - If the shell is in the wrong directory, change it once with a `cd` call of its own, or pass absolute paths. Never prefix the commit command with it.
    - Push only as `test "$(git rev-parse HEAD)" = "<expected sha>" && git push <remote> <expected sha>:refs/heads/<branch>`, so that nothing which skipped the lplp style goes out.
      Use the full hash. Without `--force`, git only accepts a fast-forward. Run `scripts/dirty_ai_commits.py <remote>/<branch>..HEAD` before it.
    - If the `ai-settings-sync` pre-commit hook fails, run `scripts/°base/ai/settings/sync.py` (from the repo root) and retry the commit.

## Cleaning up stray `ai:` auto-commits

Run this procedure after every commit as rule 2, step 3, to fold that commit's immediately preceding `ai:` auto-commits. It also works standalone before merging or review when a branch has stray prompt/decision commits mixed further back into its history (rule 7).

Handles these hook-created commits, among others:

- **`ai: updated prompt`** — one per user prompt; touches only `ai/prompt.md` or `ai/°base/prompt.md`; happens per hook every time the users write a new instruction, even mid-rebase (!).
- **`ai: save decision <slug>`** — one per resolved `AskUserQuestion` via hook; touches only `ai/prompt.md` or `ai/°base/prompt.md`. The slug is derived from the first question's text.
- **`ai: agent <id> results`** — subagent result record, hook; touches only agent result files.
- **`ai: record memory <slug>`** — memory file written, hook; touches only files under the memory directory.
- **`ai: sync codex memory`** — Codex's memory mirrored into the memory directory; touches only files under the memory directory.
- **`ai: Updated log file to next issue.`** — the issue-log rotation commit of older repos' tooling; touches only the log file. Fold it into the fix commit it belongs to.
- **`[<scope>] [TODOs] synced todos for <projects>.`** — `scripts/°base/ai/todos/sync_todos.py` (not a hook, but an auto-commit all the same); touches only `ai/todos.md`-style todo files. Always squashes into a work commit that is not pushed yet (`git log @{upstream}..HEAD`), even when it also added or changed other todos. See "Todo syncs" below.
- **Plan commits** — `ai: Plan …`, `ai: Plan Update …`, or `ai: save plan <NNN>_<slug>` (hook); touches only `ai/plans/<NNN>_*.md` or `ai/°base/plans/<NNN>_*.md`. The revision immediately preceding the implementation commit **always folds into it**, even if it's a genuine new version — note what changed in that final revision in the run commit's body when it differed from the last kept plan version. Every earlier revision of the same plan number (one followed by at least one further plan-file revision rather than directly by the implementation) stays its own commit, renamed to `ai: Plan: …` (first) / `ai: Plan update: …` (each later one) — never left as the raw hook message. A revision whose content is unchanged/near-identical to the one before it is not a new version and folds into that preceding kept version instead (or into the implementation, if it's the one immediately before it).

### Todo syncs

The todo syncs of the **current (sub)project** are always squashed into the work commits, never left standing alone:

- Fold into the **last completed task's** unpushed work commit (`git log @{upstream}..HEAD`), older than the sync.
- When no unpushed work commit precedes the sync (the sync is the oldest unpushed commit), fold it **forward** into the **next** task's work commit instead.
  The todos file only changes in the sync, so the reorder replays cleanly.
- A sync is never a reason to start a commit of its own, and a sync that changed other todos than the one just completed (new ones, link formatting) folds the same way.
- In a repository holding **several projects** (a monorepo with subprojects that each have their own todo file and `[TODOs] synced todos for <project>` commits), the syncs of the project you are working on may be **re-ordered** to sit next to your current tasks, so they can be pulled into those task commits.
  Syncs of other projects are left where they are, unless the user asks otherwise.
- The usual guards apply: tag the tip with `./scripts/tag_backup.py` first, gate the rebase on the expected tip sha, and verify `git diff <bak-tag> HEAD` is empty afterwards.

### Procedure

**1. Audit the branch**

`scripts/dirty_ai_commits.py <upstream>..HEAD` lists the automatic commits which are still to be folded, and exits with 1 if there are any.
Without a range it checks the last 200 commits, and tells the `pushed` from the `unpushed` ones.
It skips the hashes in `ai/.allowed-dirty-commits` and `ai/°base/.allowed-dirty-commits`, one full commit hash per line.
Those are old commits which the user decided to leave as they are. Add to them only after such a decision, with `scripts/dirty_ai_commits.py --allow <commit>…`.
It goes by the subject only, so mislabeled commits still need the list below.

```bash
git log --oneline origin/<upstream>..HEAD
for sha in <shas>; do
  echo "$sha $(git log -1 --format='%s' $sha): $(git show --name-only --format='' $sha | tr '\n' ' ')"
done
```

**2. Plan groups**

- **`ai: updated prompt`**, **`ai: save decision <slug>`**, **`ai: agent <id> results`**, and **`ai: record memory <slug>`** commits → fix up under the **preceding** code commit by default. Exception: a prompt commit that clearly starts a different/unrelated task should stay as its own `pick`.
- **Plan commits** → the revision immediately preceding the implementation commit **always** fixes up into it — never kept as its own `pick`, even if it's a genuine new version — with a short body note on what changed in that revision when it differed from the last kept plan version. Plan-saves seconds apart with non-overlapping edits (one drafting burst) squash together into a single version first. Every earlier, genuinely distinct revision of the same plan number keeps its own `pick`, renamed — `ai: Plan: …` for the first, `ai: Plan update: …` for each later one up to (but excluding) the final pre-implementation revision — instead of leaving the raw `ai: save plan <NNN>_<slug>` hook message. Word each kept summary as the eventual `ai: Run: …` summary in current tense rather than past tense. A revision whose content is unchanged/near-identical to the one before it is not a new version and folds into that preceding version instead (or into the implementation, if it's the one immediately before it).
- **Mislabeled commits** → flag commits whose message does not match the files they actually changed. Rename them as part of the rebase instead of silently folding them the wrong way.
- **Fold direction** → check with `git log --oneline --reverse <base>..HEAD` (or the timestamps) which commit is older, and write the todo in history order. An `ai:` commit that already sits **after** the code commit (e.g. the decision commit of an `AskUserQuestion` answered after you committed) is a plain forward fold: `pick <code-commit>`, `fixup <ai-commit>`, then the `exec … --amend`. Reorder (`pick <ai-commit>` first, `fixup <code-commit>` second) only when the `ai:` commits really predate the target and there is no later code commit to fold forward into, e.g. prep prompts folded into the plan commit they informed. Reordering replays the code commit's patch onto a state that has not seen the `ai:` commit's later edit of `ai/prompt.md`, which produces avoidable conflicts.

**3. Write renamed commit messages** to `ai/git/rebase-msg-<sha>.md` for any commits needing a label fix.

**4. Re-audit before writing the rebase todo — this is the one that actually matters**

```bash
git log --oneline -5
```

Steps 1–3 take real time, and any `AskUserQuestion` call along the way (including rule 7's own confirmation prompt) auto-commits `ai: save decision <slug>` the instant it's answered. A rebase todo written from a stale step-1 audit is wrong before it's even run — it will silently omit whatever landed since, and running it produces a plan that *looks* successful while leaving a new stray commit sitting right on top. If the tip commit here isn't the one your plan from steps 1–3 was built on, go back and fold it into the plan now, before step 5 — don't write the todo script first and hope to catch it after.

**5. Write the rebase todo script**

```bash
cat > ai/git/rebase-todo.sh << 'SCRIPT'
cat > "$1" << 'REBASE'
pick <code-commit>
fixup <prompt-commit>          # ai: updated prompt; backward-fold
fixup <decision-commit>        # ai: save decision <slug>; backward-fold
fixup <agent-commit>           # ai: agent <id> results; backward-fold
fixup <memory-commit>          # ai: record memory <slug>; backward-fold
exec git commit --amend -F ai/git/rebase-msg-<sha>.md
pick <plan-commit-v1>          # earlier revision, superseded by a further plan update: keep separate
exec git commit --amend -F ai/git/rebase-msg-<sha>.md
pick <next-code-commit>
fixup <plan-commit-vN>         # final revision immediately before this implementation: always fold
fixup <prompt-commit>          # ai: updated prompt; backward-fold
...
REBASE
SCRIPT
chmod +x ai/git/rebase-todo.sh
```

Put `exec git commit --amend -F ...` after all fixups for that group to rename the squashed result. A plan revised more than twice repeats the `pick <plan-commit-vN>` + `exec ... --amend` pair for each additional kept earlier version, before the final revision's `fixup` line. A plan never revised at all skips the `pick <plan-commit-v1>` lines entirely — its single plan commit is just another entry in `<next-code-commit>`'s fixup group, alongside the prompt/decision/agent/memory commits.

Git runs the `exec` lines from the **top of the working tree**, not from the subproject you started the rebase in. A relative `ai/git/rebase-msg-<sha>.md` or `ai/git/pending-commit.md` there reads the repo root's gitignored file, which can still hold the stale message of an unrelated earlier task. Use the **absolute path** of the subproject's file in every `exec git commit --amend -F …` line, and compare the amended commit's message with the intended one afterwards, since a diff of the content does not catch a message-only mistake.

**6. Run**

Gate the actual rebase on a `current commit = <expected sha>` precondition, using the tip sha confirmed in step 4 — never run the rebase itself unguarded:

```bash
test "$(git rev-parse HEAD)" = "<expected-sha-from-step-4>" && \
GIT_SEQUENCE_EDITOR=<absolute-path>/ai/git/rebase-todo.sh git rebase -i <fresh-origin-sha>
```

`GIT_SEQUENCE_EDITOR` must be an **absolute path**. From a subproject whose `.git` lives in a parent directory, git resolves a relative or `./`-prefixed path against another directory and fails with `fatal: cannot exec '…': No such file or directory`, even though the script exists and is executable.

The rebase base is the other end of the range that can go stale, too: run `git rev-parse origin/<upstream>` right before the rebase and use that literal value, not a sha noted earlier in the session, because the remote branch can advance when you or something else pushes in the meantime. Rebasing onto the stale sha replays a commit onto the wrong parent and conflicts on the very first `pick`. If a replay that should be clean conflicts, run `git rebase --abort` and check the base before retrying.

`test ... &&` makes the rebase a no-op instead of running against a HEAD your plan wasn't built on: if any commit landed between step 4's audit and this call (however unlikely), the check fails, the rebase never starts, and you go back to step 1 for a fresh pass — instead of silently rewriting a HEAD your rebase-todo doesn't actually match.

`ai/git/` is gitignored, so `rebase-todo.sh` and the `rebase-msg-<sha>.md` files never leak into a commit — clean them up (`rm ai/git/rebase-todo.sh ai/git/rebase-msg-*.md`) once the rebase lands.

**Shortcut for one lone `ai:` commit:** when exactly one `ai:` auto-commit has to fold into the very next, already made commit and the working tree is clean (`git status --short` is empty), skip the interactive rebase:

```bash
git reset --soft <commit-before-the-ai-commit>
git commit -F ai/git/pending-commit.md
```

`reset --soft` leaves index and working tree alone, so the combined diff of both commits is staged and gets recommitted under the original message. An interactive rebase replays the commits as patches, which can conflict on files with several near-identical blocks even without a real conflict. This does not work when some `ai:` commits have to stay separate (kept `ai: Plan:` versions); those still need the full procedure.

**"Amend the prompt into the code commit"** means this fold, not `git commit --amend`: the hook has already committed `ai/prompt.md` as its own `ai: updated prompt` commit on top, so a plain `--amend` only rewords that hook commit and leaves the code commit as it was. Check `git log -3`, then use the shortcut above, gated on `test "$(git rev-parse HEAD)" = <sha>`.

**7. Re-audit once more after running**

```bash
git log --oneline -5
```

This is the safety net for whatever lands *during* the rebase itself (e.g. a message arriving mid-run) — step 4 is what prevents writing a stale plan in the first place, this just catches the remainder. If the tip commit is an `ai:` auto-commit not covered by the plan you just ran, treat it as a new pass and go back to step 1. Only consider the branch clean once this comes back with nothing new — "ran the rebase" is not the same as "done."

**8. Optional — rewrite HEAD as branch summary**

Write to `ai/git/pending-commit.md`:

```md
[scope] category: ai: Run: <summary>

Branch `<name>` based on `origin/<upstream>` @ <sha>.

- bullet: key decisions
- bullet: what changed and why
```

Then:

```bash
git commit --amend -F ai/git/pending-commit.md
```
