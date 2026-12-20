# Privilege Model & TOCTOU Analysis

## Current model (v0.5.1)

- GUI and CLI run unprivileged. Scanning is read-only and unprivileged.
- Each privileged step runs via `pkexec <command> <args…>` (argument list,
  never a shell). Read-only verification steps are never escalated.
- The executor allow-lists commands and revalidates state (preflight)
  immediately before the first step.

Costs of this model: one authentication prompt per privileged step
(polkit may cache briefly depending on policy), and a race window while
the user authenticates.

## TOCTOU analysis

Sequence: preview (scan A) → user confirms → **preflight (scan B)** →
pkexec prompt → command 1 → … → command N.

Remaining race windows, honestly:

1. **Between preflight and command 1** — includes the authentication
   prompt, which can take seconds. A local actor with sufficient privilege
   could mount/swap/replace the target device in that window. Mitigations
   in place: device identity fingerprint (size/type/fstype/maj:min/serial)
   checked at preflight; typed confirmation naming the exact target.
   Not eliminated: identity is not re-checked *inside* the privileged step.
2. **Between commands** — intermediate state is expected to change
   (e.g. the device becomes a PV), so naive re-preflight would false-fail.
   Each LVM command itself validates its target to a degree, but that is
   LVM's guarantee, not ours.
3. Linux LVM provides no transaction spanning pvcreate→vgcreate→lvcreate,
   and no compare-and-swap on device identity. **Atomicity cannot be
   claimed** with this architecture, and we do not claim it.

Threat model note: exploiting window 1 requires local code execution with
enough privilege to alter block devices — at which point the machine is
already compromised. The realistic risk is accidental change (user mounts
the disk in another window), which preflight + typed confirmation +
identity fingerprint address.

## Proposed restricted helper (design only — not implemented)

A small root helper invoked once per plan via a polkit action
(`org.lvmstudio.apply-plan`), receiving the plan as structured JSON on
stdin. It would:

- re-run the same validation + preflight **as root, after authentication**,
  closing window 1 almost entirely;
- accept only the allow-listed operations with strictly typed arguments
  (no arbitrary commands, no shell, no paths outside `/dev` for devices);
- execute steps sequentially, stop on first failure, and stream structured
  per-step results back to the GUI;
- write the audit entry itself (root-owned log) in addition to the user's.

Attack surface added: a privileged parser for plan JSON and a polkit
policy. That is a real cost, which is why it is **not** implemented until
it can be reviewed and tested in a lab VM with the integration suite.
Implementing it merely to reduce prompts would be the wrong reason;
closing the authentication race window is the right one.
