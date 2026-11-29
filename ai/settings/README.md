# AI Tool Settings

`ai/settings/settings.json` is the tracked, human-editable settings file shared by Claude and Codex.
`scripts/°base/ai/settings/sync.py` reads it, preserves non-native metadata there, and renders the native files
under `.claude/` and `.codex/`.

Other programs run the sync through `sync(root, apply=…)` in `scripts/°base/ai/settings/°settings_lib/api.py`, which reports what each file would lose or get back.
Gait does this for commits that touch a settings file.

`sync_todos.json` is the tracked tag to project mapping of `scripts/°base/ai/todos/sync_todos.py`.
The committed `sync_todos.repo.json` (created empty by the script, schema `sync_todos-repo.schema.json`) layers over it and can set everything the tracked and the local file can; its project `path`s must be `.` or start with `./` and never contain `..`.
The ignored `sync_todos.local.json` holds each project's `path` on this machine (relative paths are relative to the git root) and an optional `commit_prefix` override; it wins over the repo file, and a `null` there falls through to the repo value, a project without any path is skipped.
The script adds missing projects to the local file with `null` values, except those that already have a repo path.
`--migrate-local-paths` moves the local paths that lie inside the repository into the repo file; without it a hint lists them, and `"no-add-to-repo-hint": true` in a project's entry in any of the three files silences it for that project.

Which file wins, when two of them disagree about a value (a hook, plugin, MCP server or skill override):

- A file with uncommitted changes beats a committed one; between two such files the later modification time wins.
- Between committed files the later commit time wins.
- A tie goes to `settings.json`. Native files that rank below it only add entries it does not have.
- Gitignored files, like the whole `.local` layer, rank by modification time.

Permissions are the union of all files, so a permission has to be removed from each of them.

Core keys:

- `$schema`: IDE-visible JSON Schema for this settings layer
- `version`: settings format version
- `hooks`: hook definitions shared across tools
- `permissions`: allow/deny command lists for Claude-style configuration
- `skillOverrides`: Claude skill toggles like `{"my-skill": "off"}`, rendered verbatim into `.claude/settings*.json`
- `mcp.servers.<name>`: besides full definitions, an enable-only entry (`{"enabled": false}`) toggles a server defined elsewhere (e.g. `.mcp.json`) and is rendered only into Claude's `enabledMcpjsonServers`/`disabledMcpjsonServers`
- `pre_commit.yarn@4.enabled`: shared, enabled-by-default Yarn 4 repository policy

Downloader settings:

- `download_link.ide`: default IDE command used by `scripts/°base/ai/references/download-link.py`

Recommended values for `download_link.ide` are executable names that accept a file path as their final argument,
such as `pycharm`, `rustrover`, `codium`, or `code`.

Backup tag settings (`scripts/bak_push.py`):

- `backup_tags.repo`: the repo the `bak/*` tags are pushed to
- `backup_tags.delete_tags.local` / `.origin`: delete the pushed tags locally / on `origin` afterwards (both default to `false`)

They are read from `settings.json`, then the optional committed `settings.repo.json`, then `settings.local.json`, then the env vars `BACKUP_TAGS_REPO`, `BACKUP_TAGS_DELETE_TAGS_LOCAL` and `BACKUP_TAGS_DELETE_TAGS_ORIGIN`.
Each layer only overrides the keys it sets.
A tag is deleted on `origin` only if origin has it at the same commit and origin is not the backup repo itself (compared without `user@` and `.git`).

`settings.local.json` is the ignored machine-local overlay for per-machine overrides. Keep shared defaults in
`settings.json` and machine-specific preferences in `settings.local.json`.

The Yarn 4 commit policy is deliberately repository-wide. Other `pre_commit` settings may be added to
`settings.local.json`, but `pre_commit.yarn@4` must only appear in tracked `settings.json`; putting it in the
local overlay is an error. The settings sync adds `./settings-local.schema.json` to local settings so IDEs flag
that mistake immediately. Legacy Node projects can opt out with tracked configuration:

```json
{
  "pre_commit": {
    "yarn@4": {
      "enabled": false
    }
  }
}
```
