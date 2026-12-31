"""The trust levels `trust()` returns, the credential-path check and the `.git` path check.

Depends on: the standard library only (fnmatch, re). `known_programs` re-exports the trust levels
and `reads_credentials`.
"""

from __future__ import annotations

import fnmatch
import re

READ_ONLY = "read_only"
BOUNDED_WRITE = "bounded_write"
PROTECTED_WRITE = "protected_write"

_CREDENTIAL_NAME = re.compile(
    r"^(?:\.env(?:\.(?!example$|sample$|template$|dist$)[\w.-]+)?|id_(?:rsa|dsa|ecdsa|ed25519)"
    r"|credentials|\.netrc|\.pgpass|\.git-credentials|\.npmrc|\.pypirc|g?shadow"
    r"|secrets?\.(?:ya?ml|json|toml)|ssh_host_\w+_key|.+\.(?:key|p12|pfx|kdbx)|secring\.gpg"
    r"|\.(?:bash|zsh|psql|mysql|python)_history|terraform\.tfstate(?:\.backup)?|wp-config\.php"
    r"|rclone\.conf|environ|\.envrc|\.htpasswd|\.my\.cnf|\.s3cfg"
    # A `.pem` may hold a private key (`prod.pem`), unless its name says certificate or public key.
    r"|(?!(?:(?!.*key).*[-_.])?(?:(?:full)?chain|(?:ca[-_]?)?(?:cert(?:ificate)?s?|bundle)|ca|crt"
    r"|pub(?:lic)?(?:[-_.]key)?)\.pem$)[^\\^]+\.pem"
    r"|(?!(?:example|sample|template|dist|process|import\.meta)\.env$)[^\\^]+\.env"
    r"|(?:credentials|passwords?)\.(?:ya?ml|json|toml|ini|csv|txt)"
    r"|(?:client[-_]?secret|service[-_]?account).*\.json)$",
    re.IGNORECASE,
)
_SSH_PUBLIC = re.compile(r"^(?:.+\.pub|known_hosts.*|config|authorized_keys.*)$")
_CREDENTIAL_DIRS = (
    "/.aws/",
    "/.gnupg/",
    "/.kube/",
    "/.docker/",
    "/.azure/",
    "/.config/gcloud/",
    "/.config/gh/",
    "/.config/rclone/",
    "/.password-store/",
)
#: Concrete names a glob like `.e*` or `id_*` could expand to.
_CREDENTIAL_LITERALS = (
    ".env",
    "id_rsa",
    "id_dsa",
    "id_ecdsa",
    "id_ed25519",
    "credentials",
    ".netrc",
    ".pgpass",
    ".git-credentials",
    ".npmrc",
    ".pypirc",
    "shadow",
    "gshadow",
    ".bash_history",
    ".zsh_history",
    "terraform.tfstate",
    "wp-config.php",
    "rclone.conf",
    ".htpasswd",
)


def _glob_could_match_a_credential(pattern: str) -> bool:
    """Whether a shell glob in a file name could expand to a credentials file. A pattern with fewer
    than two literal characters (`*`) is skipped, and `*`/`?` never match a leading dot."""
    if not any(c in pattern for c in "*?[") or len(re.sub(r"[*?\[\]]", "", pattern)) < 2:
        return False
    return any(
        fnmatch.fnmatchcase(name, pattern) and (pattern.startswith(".") or name[0] != ".")
        for name in _CREDENTIAL_LITERALS
    )


def reads_credentials(path: str) -> bool:
    """True when `path` names a file that holds credentials: an env file, a private key, a cloud,
    git or shell-history file, a process environment, anything under ~/.aws, ~/.kube or ~/.gnupg.
    Reading one puts the secret in front of the model, and from there possibly a remote one."""
    if "=" in path and not path.startswith(("/", "~", ".")):
        path = path.split("=", 1)[1]  # dd if=.env
    path = path.removeprefix("(").rstrip(")")  # `declare -a F=(a ~/.env)`
    name = path.rstrip("/").rsplit("/", 1)[-1]
    if any(d in path for d in _CREDENTIAL_DIRS):
        return True
    if "/.ssh/" in path and not _SSH_PUBLIC.match(name):
        return True
    return bool(_CREDENTIAL_NAME.match(name)) or _glob_could_match_a_credential(name)


_BRACE_GROUP = re.compile(r"\{([^{}]*)\}")


def _brace_words(word: str) -> list[str]:
    """The words a `{a,b}` list expands to, one group at a time as bash does; a group with no comma stays."""
    match = next((m for m in _BRACE_GROUP.finditer(word) if "," in m.group(1)), None)
    if match is None:
        return [word]
    head, tail = word[: match.start()], word[match.end() :]
    return [w for alt in match.group(1).split(",") for w in _brace_words(head + alt + tail)]


def names_git_dir(path: str) -> bool:
    """Whether a path has a `.git` component, or one a glob or brace list expands to (`.gi?`,
    `.{git,x}`): a repository's config, hooks and gitfile choose what git runs (P5.8, plan O4). Like
    bash without `dotglob`, a glob reaches `.git` only when it starts with the dot itself."""
    return any(
        part.startswith(".") and fnmatch.fnmatchcase(".git", part)
        for word in _brace_words(path)
        for part in word.split("/")
    )
