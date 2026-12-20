# Security Policy

LVM Studio can run privileged storage commands. Treat security reports
about it with the same seriousness as the tool treats your disks.

## Reporting a vulnerability

Please report suspected vulnerabilities privately to the maintainer
(via GitHub Security Advisories once the repository is published) rather
than opening a public issue. Include:

- the operation and plan involved,
- what you expected the guardrails to refuse,
- what actually happened (audit log excerpt if available),
- your distribution, Python version, and LVM Studio version.

## Scope

In scope: bypasses of typed confirmation, preflight revalidation,
system-disk locking, the command allow-list, privilege handling, or audit
logging; any path that executes a command not shown in the preview.

Out of scope: operations a user explicitly confirmed against the correct
target after an accurate preview — that is the tool working as designed.
Always keep backups; no storage tool replaces them.

## Supported versions

Alpha software: only the latest release receives fixes.

Known limitation: a TOCTOU window remains between preflight revalidation and privileged execution (including the authentication prompt). See docs/PRIVILEGE_MODEL.md.
