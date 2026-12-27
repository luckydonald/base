"""The rebrand configuration, read from the process env and an optional env file; nothing fork-specific is hard-coded."""
from __future__ import annotations

import hashlib
import json
import os
import subprocess
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path

from .env_file import load_env_file

ENV_PREFIX: str = "REBRAND_"
ENV_FILE_VAR: str = "REBRAND_ENV_FILE"
# Bump when the rewrite rules change in a way that changes output shas, so stale state is detected.
RULES_VERSION: int = 1
TRUE_WORDS: frozenset[str] = frozenset({"1", "true", "yes", "on"})
FALSE_WORDS: frozenset[str] = frozenset({"", "0", "false", "no", "off"})

# Every variable the tool reads, with a one-line description (also used for `--help`).
VARIABLES: dict[str, str] = {
    "REBRAND_ENV_FILE": "env file to read before the process env (the process env wins)",
    "REBRAND_UPSTREAM_URL": "URL of the upstream repository to fetch",
    "REBRAND_UPSTREAM_DIR": "bare mirror of the upstream (default: <target>/.git/rebrand/upstream.git)",
    "REBRAND_TARGET": "path of the fork's repository; created when missing",
    "REBRAND_OLD_OWNER": "upstream owner, replaced as a whole word in every case variant",
    "REBRAND_NEW_OWNER": "the fork's owner",
    "REBRAND_OLD_NAME": "upstream repository name, replaced as a whole word in every case variant",
    "REBRAND_NEW_NAME": "the fork's repository name",
    "REBRAND_OLD_AUTHOR_NAME": "old identity name (default: `git config --global user.name`)",
    "REBRAND_OLD_AUTHOR_EMAIL": "old identity email (default: `git config --global user.email`)",
    "REBRAND_NEW_AUTHOR_NAME": "new identity name",
    "REBRAND_NEW_AUTHOR_EMAIL": "new identity email",
    "REBRAND_REPLACE_IDENTITY_TEXT": "also replace the old identity's name and email in texts (default: 1)",
    "REBRAND_REPLACE": "extra literal replacements, one `old => new` per line, applied before the owner and name rules",
    "REBRAND_EXCLUDE": "regexes, one per line; a match protects its text from every replacement",
    "REBRAND_KEEP_PATHS": "path globs, one per line; matching files and directories keep their name and content",
    "REBRAND_PUSH_REMOTE": "URL set as the fork's `origin` remote (optional)",
    "REBRAND_PUSH": "push the rewritten branches to `origin` after a run (default: 0)",
}


class ConfigError(ValueError):
    pass
# end class


@dataclass(frozen=True)
class Identity:
    name: str
    email: str
# end class


@dataclass(frozen=True)
class RebrandConfig:
    upstream_url: str
    upstream_dir: Path
    target: Path
    old_owner: str
    new_owner: str
    old_name: str
    new_name: str
    old_identity: Identity
    new_identity: Identity
    replace_identity_text: bool
    replacements: tuple[tuple[str, str], ...]
    excludes: tuple[str, ...]
    keep_paths: tuple[str, ...]
    push_remote: str
    push: bool

    def fingerprint(self) -> str:
        """Hash of every setting that influences the rewritten objects (not of URLs or paths)."""
        payload = {
            "rules_version": RULES_VERSION,
            "owner": [self.old_owner, self.new_owner],
            "name": [self.old_name, self.new_name],
            "old_identity": [self.old_identity.name, self.old_identity.email],
            "new_identity": [self.new_identity.name, self.new_identity.email],
            "replace_identity_text": self.replace_identity_text,
            "replacements": [list(pair) for pair in self.replacements],
            "excludes": list(self.excludes),
            "keep_paths": list(self.keep_paths),
        }
        encoded = json.dumps(payload, ensure_ascii=False, sort_keys=True).encode("utf-8")
        return hashlib.sha256(encoded).hexdigest()
    # end def
# end class


def split_lines(value: str) -> tuple[str, ...]:
    """Non-empty, non-comment lines of a multi-line value."""
    return tuple(line.strip() for line in value.splitlines() if line.strip() and not line.strip().startswith("#"))
# end def


def parse_replacements(value: str) -> tuple[tuple[str, str], ...]:
    pairs: list[tuple[str, str]] = []
    for line in split_lines(value):
        old, separator, new = line.partition("=>")
        if not separator or not old.strip():
            raise ConfigError(f"REBRAND_REPLACE: expected `old => new`, got {line!r}")
        # end if
        pairs.append((old.strip(), new.strip()))
    # end for
    return tuple(pairs)
# end def


def parse_bool(key: str, value: str) -> bool:
    word = value.strip().lower()
    if word in TRUE_WORDS:
        return True
    # end if
    if word in FALSE_WORDS:
        return False
    # end if
    raise ConfigError(f"{key}: expected a boolean, got {value!r}")
# end def


def global_git_config(key: str) -> str:
    result = subprocess.run(["git", "config", "--global", "--get", key], capture_output=True, text=True)
    return result.stdout.strip() if result.returncode == 0 else ""
# end def


def merged_env(environ: Mapping[str, str], env_file: Path | None) -> dict[str, str]:
    """The env file's values, overridden by the process env."""
    path = env_file or (Path(environ[ENV_FILE_VAR]).expanduser() if environ.get(ENV_FILE_VAR) else None)
    values: dict[str, str] = {}
    if path is not None:
        if not path.is_file():
            raise ConfigError(f"env file not found: {path}")
        # end if
        values.update(load_env_file(path))
    # end if
    values.update({key: value for key, value in environ.items() if key.startswith(ENV_PREFIX)})
    return values
# end def


def load_config(environ: Mapping[str, str], env_file: Path | None = None) -> RebrandConfig:
    values = merged_env(environ, env_file)
    unknown = sorted(key for key in values if key.startswith(ENV_PREFIX) and key not in VARIABLES)
    if unknown:
        raise ConfigError(f"unknown variables: {', '.join(unknown)}")
    # end if

    def required(key: str) -> str:
        value = values.get(key, "").strip()
        if not value:
            raise ConfigError(f"{key} is required ({VARIABLES[key]})")
        # end if
        return value
    # end def

    target = Path(required("REBRAND_TARGET")).expanduser().absolute()
    upstream_dir_value = values.get("REBRAND_UPSTREAM_DIR", "").strip()
    upstream_dir = (
        Path(upstream_dir_value).expanduser().absolute()
        if upstream_dir_value
        else target / ".git" / "rebrand" / "upstream.git"
    )
    old_identity = Identity(
        name=values.get("REBRAND_OLD_AUTHOR_NAME", "").strip() or global_git_config("user.name"),
        email=values.get("REBRAND_OLD_AUTHOR_EMAIL", "").strip() or global_git_config("user.email"),
    )
    if not old_identity.name and not old_identity.email:
        raise ConfigError("no old identity: set REBRAND_OLD_AUTHOR_NAME/EMAIL or the global git user")
    # end if
    return RebrandConfig(
        upstream_url=required("REBRAND_UPSTREAM_URL"),
        upstream_dir=upstream_dir,
        target=target,
        old_owner=required("REBRAND_OLD_OWNER"),
        new_owner=required("REBRAND_NEW_OWNER"),
        old_name=required("REBRAND_OLD_NAME"),
        new_name=required("REBRAND_NEW_NAME"),
        old_identity=old_identity,
        new_identity=Identity(name=required("REBRAND_NEW_AUTHOR_NAME"), email=required("REBRAND_NEW_AUTHOR_EMAIL")),
        replace_identity_text=parse_bool("REBRAND_REPLACE_IDENTITY_TEXT", values.get("REBRAND_REPLACE_IDENTITY_TEXT", "1")),
        replacements=parse_replacements(values.get("REBRAND_REPLACE", "")),
        excludes=split_lines(values.get("REBRAND_EXCLUDE", "")),
        keep_paths=split_lines(values.get("REBRAND_KEEP_PATHS", "")),
        push_remote=values.get("REBRAND_PUSH_REMOTE", "").strip(),
        push=parse_bool("REBRAND_PUSH", values.get("REBRAND_PUSH", "0")),
    )
# end def


def process_env() -> Mapping[str, str]:
    return os.environ
# end def
