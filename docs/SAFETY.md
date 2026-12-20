# Safety model

Storage tools can destroy data in one command. LVM Studio is designed so
that the dangerous moment is explicit, reviewed, and confirmed.

## Rules

1. **Preview by default.** Nothing executes until the user explicitly applies a plan with typed confirmation. Demo mode can never apply.
2. **System disk protection.** The disk holding `/` or `/boot` is never offered
   as a PV candidate in the GUI.
3. **Exact preview.** Before execution, the user sees every command verbatim,
   plus operation-specific warnings (e.g. `pvcreate` wipes signatures).
4. **Typed confirmation.** Destructive operations require typing the target
   device/VG name — a stray click cannot confirm them.
5. **Least privilege.** Scanning runs as the user. Execution goes
   through polkit per action; the GUI itself never runs as root.
6. **Verification.** After applying, the tool re-reads `lvs`/`df -h` and reports
   the real resulting state, not just "success".
7. **Audit log.** Every applied plan is logged with timestamp, commands and result.
8. **Lab first.** Execution features are tested on loop devices / VM disks only.

## What the tool will never do

- Run a command that was not shown in the preview.
- Accept shell strings from user input (argument lists only).
- Hide a destructive step inside a "wizard" without naming it.

See also [PRIVILEGE_MODEL.md](PRIVILEGE_MODEL.md) for the TOCTOU analysis and remaining race windows.
