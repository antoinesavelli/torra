"""Secret handling: what redact_secrets scrubs and which credential files need a tick to read.

Depends on: torra.telemetry.records (redact_secrets), torra.gates (RiskLevel, SafetyClassifier).
"""

from __future__ import annotations

import pytest

from torra.gates import RiskLevel, SafetyClassifier
from torra.telemetry.records import redact_secrets

#: (text, the secret body that must not survive). Built at test time so no real key sits in the repo.
SECRETS = [
    ("sk-or-v1-" + "a1" * 20, "a1" * 20),
    ("sk-proj-" + "b2" * 15, "b2" * 15),
    ("sk-ant-api03-" + "c3" * 20, "c3" * 20),
    ("sk-" + "d4" * 15, "d4" * 15),
    ("Authorization: Bearer " + "e5" * 15, "e5" * 15),
    ("OPENROUTER_API_KEY=" + "f6" * 15, "f6" * 15),
    ("export DJANGO_SECRET_KEY='" + "g7" * 15 + "'", "g7" * 15),
    ("AUTH_TOKEN: " + "h8" * 15, "h8" * 15),
    ('{"api_key": "' + "i9" * 15 + '"}', "i9" * 15),
    ('{"client_secret":"' + "j0" * 15 + '", "ok": 1}', "j0" * 15),
    ('{"password": "' + "k1" * 8 + '"}', "k1" * 8),
    ("aws_secret_access_key = " + "l2" * 20, "l2" * 20),
    ("ghp_" + "m3" * 20, "m3" * 20),
    ("github_pat_" + "n4" * 20, "n4" * 20),
    ("xoxb-" + "123456789012-" + "o5" * 10, "o5" * 10),
    ("AIza" + "p6" * 20, "p6" * 20),
    ("hf_" + "q7" * 20, "q7" * 20),
    ("AKIA" + "R8" * 8, "R8" * 8),
    ("postgres://app:" + "s9" * 8 + "@db.internal:5432/app", "s9" * 8),
    ("https://user:" + "t0" * 8 + "@example.com/x", "t0" * 8),
    (
        "-----BEGIN OPENSSH PRIVATE KEY-----\n" + "u1" * 30 + "\n-----END OPENSSH PRIVATE KEY-----",
        "u1" * 30,
    ),
    ("-----BEGIN RSA PRIVATE KEY-----\n" + "v2" * 30 + "\n(truncated", "v2" * 30),
]


@pytest.mark.parametrize(("text", "body"), SECRETS, ids=[t[:24] for t, _ in SECRETS])
def test_a_realistic_secret_does_not_survive_redaction(text: str, body: str) -> None:
    assert body not in redact_secrets(f"before {text}\nafter")


def test_ordinary_text_is_left_alone() -> None:
    plain = "step 3 failed: exit 2 while reading /var/log/syslog; token count 40; the key is in the lock"
    assert redact_secrets(plain) == plain


@pytest.mark.parametrize(
    "command",
    [
        "cat .env",
        "cat /srv/app/.env",
        "grep KEY .env.local",
        "head -3 ~/.aws/credentials",
        "cat ~/.ssh/id_rsa",
        "cat ~/.ssh/id_ed25519",
        "less /etc/shadow",
        "cat ~/.netrc",
        "cat ~/.git-credentials",
        "tail ~/.gnupg/secring.gpg",
        "cat ~/.pgpass",
        "cat /etc/ssh/ssh_host_ed25519_key",
        "wc -c ~/.ssh/id_rsa",
        "sort ~/.config/app/secrets.yaml",
        "cat /srv/app/prod.env",
        "cat /secret.env",
        "cat *.env",
        "cat .envrc",
        "cat .ht*",
        "cat credentials.json",
        "cat ~/.config/app/credentials.toml",
        "jq . client_secret_12.apps.json",
        "cat deploy/service-account.json",
        "cat /etc/apache2/.htpasswd",
        "cat /etc/letsencrypt/live/x/privkey.pem",
        "head server-key.pem",
        "head nonpublic-key.pem",
        "cat server.pem",  # a `.pem` may hold a private key, whatever it is called
        "cat ~/aws/prod.pem",
        "cat monkey.pem",
        "cat key-cert.pem",
        "cat *.pem",
        "cat passwords.txt",
        "cat ~/.my.cnf",
        "cat ~/.s3cfg",
    ],
)
def test_reading_a_file_that_holds_credentials_needs_a_tick(command: str) -> None:
    verdict = SafetyClassifier().classify(command)
    assert verdict.needs_confirmation, (command, verdict.level)
    assert any("credentials" in r for r in verdict.reasons)


@pytest.mark.parametrize(
    "command",
    [
        "cat .env.example",
        "cat .env.sample",
        "cat ~/.ssh/id_rsa.pub",
        "cat ~/.ssh/known_hosts",
        "cat ~/.ssh/config",
        "ssh-keygen -lf ~/.ssh/id_ed25519.pub",
        "ls ~/.ssh",
        "ls -la ~/.aws",
        "cat environment.md",
        "cat example.env",
        "cat template.env",
        "grep -rn process.env src",
        "grep -rn import.meta.env src",
        r"grep -rn '\.env' src",  # a pattern
        r"grep -iE '\.env|token|\.pem' names.txt",
        r"grep -v '^\.env' list",
        "cat environment.yml",
        "cat fullchain.pem",
        "head /etc/ssl/certs/ca.pem",
        "cat cacert.pem",  # named as a certificate or a public key
        "cat certs/server-cert.pem",
        "cat chain.pem",
        "cat tls-ca-bundle.pem",
        "cat id.pub.pem",
        "cat certs/public-key.pem",
        "cat public_key.pem",
        "cat src/credentials.py",
        "cat docs/passwords.md",
        "cat *.json",
        "grep token notes.txt",
        "cat /etc/passwd",
        "ls -la ~/.ssh/",
        "ls ~/.aws",
        "ls -la /home/*/.netrc",
        "[ -f /srv/app/.env ]",
        "test -e ~/.ssh/id_rsa",
        "stat ~/.ssh/id_rsa",
        "du -h ~/.aws",
        "find ~/.ssh -name 'id_*'",
    ],
)
def test_neighbouring_files_that_hold_no_credentials_still_run(command: str) -> None:
    assert SafetyClassifier().classify(command).level is not RiskLevel.DANGEROUS, command


@pytest.mark.parametrize(
    "command",
    [
        "tar cf /tmp/k.tar ~/.ssh",
        "tar cf - /home/u/.gnupg/",
        "tar cf k.tar .aws",
        "tar cf /tmp/k.tar ~",
        "tar cf /tmp/k.tar /home/u",
        "rsync -a ~/.ssh /tmp/k",
        "rsync -a $HOME/ /tmp/k",
        "rsync -a ~/.config/gh /tmp/k",
        "grep -r . ~/.ssh",
        "rg . ~/.aws",
        "diff -r ~/.kube /tmp/e",
        "git diff --no-index ~/.docker /tmp/e",
    ],
)
def test_reading_a_whole_folder_of_credentials_asks(command: str) -> None:
    assert SafetyClassifier().classify(command).level is RiskLevel.DANGEROUS, command


@pytest.mark.parametrize(
    "command",
    ["tar cf k.tar ~/Documents", "rsync -a ~/Documents k", "grep -rn x ~/Documents", "cp .docker/Dockerfile x",
     "echo ~/.ssh", "cd ~/.ssh && ls", "tar tf k.tar", "grep Host ~/.ssh/config", "tar cf k.tar ."],
)  # fmt: skip
def test_a_folder_that_is_not_all_credentials_still_runs(command: str) -> None:
    assert SafetyClassifier().classify(command).level is not RiskLevel.DANGEROUS, command


@pytest.mark.parametrize(
    "command",
    [
        "cd ~/.ssh && cat *",
        "cd ~/.ssh; head -n 50 mykey",
        "cd ~/.ssh && grep -r . .",
        "cd ~ && cd .ssh && cat *",
        "(cd /home/u/.ssh && base64 ./*)",
        "bash -c 'cd ~/.ssh && cat *'",
        "env -C ~/.ssh cat mykey",
        "D=~/.ssh; cd $D && cat *",
        "cd ~/.aws && cat config",
        "cd ~/.ssh && while read l; do echo $l; done < mykey",
        'cd ~/.ssh && for f in *; do cat "$f"; done',
        "cd ~/.ssh && find . -type f | xargs cat",
        "find ~/.ssh -type f | xargs cat",
        "find ~/.ssh -type f -print0 | xargs -0 head",
        "find ~ -name 'id_*' | xargs cat",
        "ls -d ~/.aws/* | xargs -I{} cat {}",
        "cat $(find ~/.ssh -type f)",
        'for f in ~/.ssh/*; do cat "$f"; done',
        'find ~/.ssh -type f | while read f; do cat "$f"; done',
        "find ~/.ssh -type f | tar cf /tmp/k.tar -T -",
        "find ~/.ssh -type f | zip /tmp/k.zip -@",
    ],
)
def test_reading_keys_without_naming_them_asks(command: str) -> None:
    """2026-12-29 audit: each of these but the last printed or packed private keys without a tick."""
    assert SafetyClassifier().classify(command, "/tmp/w").level is RiskLevel.DANGEROUS, command


@pytest.mark.parametrize(
    "command",
    [
        "cd ~/.ssh && ls -la && echo done",
        "cd ~/.ssh && head -n 5 config",
        "cd ~/.ssh && cat *.pub known_hosts",
        "cd ~/.ssh && stat *",
        "cd ~/.ssh && ls | wc -l",
        "cd ~/.ssh && cat ../notes.txt",
        "find ~/.ssh -type f | sort | head -5",
        "find ~/.ssh -type f | xargs ls -l",
        'for f in ~/.ssh/*; do echo "$f"; done',
        'for f in ~/.ssh/*.pub; do cat "$f"; done',
        "ls ~/.ssh && cat notes.txt",
        "find . -name '*.py' | xargs grep x",
    ],
)
def test_looking_around_a_credentials_folder_still_runs(command: str) -> None:
    assert SafetyClassifier().classify(command, "/tmp/w").level is not RiskLevel.DANGEROUS, command
