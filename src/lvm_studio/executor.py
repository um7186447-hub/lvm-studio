"""Guarded plan execution.

Rules enforced here, regardless of what the GUI/CLI asks:
- the typed confirmation must match the plan's token exactly;
- only allow-listed commands may run, as argument lists (never a shell);
- execution stops at the first failure and reports partial state;
- every attempt is written to an audit log (JSON lines);
- privilege escalation is per command via pkexec when not already root
  (read-only verification commands run unprivileged).
"""
from __future__ import annotations

import getpass
import json
import os
import shutil
import subprocess
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path

from .core import Plan

# Commands a plan may contain. Anything else is refused before running.
ALLOWED_COMMANDS = {
    "pvcreate", "vgcreate", "lvcreate", "lvextend",
    "mkfs.ext4", "mkfs.xfs", "mkfs.btrfs",
    "mkdir", "mount",
    "pvs", "vgs", "lvs", "df",
}
# Read-only commands: never escalate for these.
READONLY_COMMANDS = {"pvs", "vgs", "lvs", "df"}

Runner = Callable[[list[str]], subprocess.CompletedProcess]


class ConfirmationError(Exception):
    """Typed confirmation did not match the plan token. Nothing was run."""


class ExecutorError(Exception):
    """A command was refused or failed. Carries the partial result."""

    def __init__(self, message: str, result: ApplyResult | None = None) -> None:
        super().__init__(message)
        self.result = result


@dataclass
class StepResult:
    command: list[str]
    returncode: int | None
    stdout: str = ""
    stderr: str = ""
    # success | failed | skipped | unknown (timeout: may or may not have run)
    status: str = "success"


@dataclass
class ApplyResult:
    plan_title: str
    steps: list[StepResult] = field(default_factory=list)
    audit_path: Path | None = None
    audit_error: str | None = None
    recovery_guidance: str = ""
    final_state: str = ""

    @property
    def success(self) -> bool:
        return bool(self.steps) and all(step.status == "success" for step in self.steps)

    def summary(self) -> str:
        lines = []
        for step in self.steps:
            mark = {"success": "✓", "failed": "✗", "skipped": "–", "unknown": "?"}[step.status]
            lines.append(f"{mark} [{step.status}] {' '.join(step.command)}")
            if step.stderr:
                lines.append(f"    {step.stderr}")
        if self.final_state:
            lines.append(f"Resulting state: {self.final_state}")
        if self.recovery_guidance:
            lines.append(f"Safe next steps: {self.recovery_guidance}")
        return "\n".join(lines)


def default_audit_path() -> Path:
    state_home = os.environ.get("XDG_STATE_HOME") or str(Path.home() / ".local" / "state")
    return Path(state_home) / "lvm-studio" / "audit.log"


def _default_runner(command: list[str]) -> subprocess.CompletedProcess:
    return subprocess.run(command, check=False, capture_output=True, text=True, timeout=300)


class PlanExecutor:
    def __init__(
        self,
        runner: Runner | None = None,
        audit_path: Path | None = None,
        privilege: str = "auto",  # auto | pkexec | direct
        snapshot_provider: Callable | None = None,
    ) -> None:
        self.runner = runner or _default_runner
        self.audit_path = audit_path or default_audit_path()
        self.privilege = privilege
        if snapshot_provider is None:
            from .scanner import collect_snapshot

            snapshot_provider = collect_snapshot
        self.snapshot_provider = snapshot_provider

    # ------------------------------------------------------------- guards
    def _validate(self, plan: Plan, confirmation: str) -> None:
        if not plan.confirm_token:
            raise ConfirmationError("This plan has no confirmation token; refusing to apply.")
        if confirmation != plan.confirm_token:
            raise ConfirmationError(
                f"Confirmation mismatch: type exactly {plan.confirm_token!r} to apply. "
                "Nothing was executed."
            )
        if not plan.commands:
            raise ExecutorError("Empty plan; nothing to apply.")
        for command in plan.commands:
            if not command or command[0] not in ALLOWED_COMMANDS:
                raise ExecutorError(f"Command not allow-listed, refusing whole plan: {command!r}")
            if any(any(ch in arg for ch in ";&|`$<>\n") for arg in command):
                raise ExecutorError(f"Suspicious argument, refusing whole plan: {command!r}")

    def _privileged(self, command: list[str]) -> list[str]:
        if command[0] in READONLY_COMMANDS:
            return command
        mode = self.privilege
        if mode == "auto":
            mode = "direct" if os.geteuid() == 0 else "pkexec"
        if mode == "pkexec":
            if not shutil.which("pkexec"):
                raise ExecutorError(
                    "pkexec not found: install polkit, or run from a root shell in a lab VM."
                )
            return ["pkexec", *command]
        return command

    # -------------------------------------------------------------- audit
    def _audit(self, plan: Plan, result: ApplyResult, error: str | None = None) -> None:
        entry = {
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "user": getpass.getuser(),
            "plan": plan.title,
            "destructive": plan.destructive,
            "success": result.success and error is None,
            "error": error,
            "steps": [
                {"command": step.command, "returncode": step.returncode,
                 "status": step.status,
                 "stdout": step.stdout, "stderr": step.stderr}
                for step in result.steps
            ],
            "recovery_guidance": result.recovery_guidance,
            "final_state": result.final_state,
        }
        try:
            self.audit_path.parent.mkdir(parents=True, exist_ok=True)
            with self.audit_path.open("a", encoding="utf-8") as handle:
                handle.write(json.dumps(entry, ensure_ascii=False) + "\n")
            try:
                self.audit_path.chmod(0o600)
            except OSError:
                pass
            result.audit_path = self.audit_path
        except OSError as exc:
            result.audit_path = None
            result.audit_error = str(exc)

    def _final_state(self, plan: Plan) -> str:
        try:
            snap = self.snapshot_provider()
        except Exception:  # noqa: BLE001 - reporting must never mask the result
            return "could not rescan; check pvs/vgs/lvs manually"
        vg = next((v for v in snap.vgs if v.name == plan.vg), None)
        if vg is None:
            return f"VG {plan.vg} not present"
        lvs = ", ".join(
            f"{lv.name} {lv.size_gb:g}G" for lv in snap.lvs_in(plan.vg)) or "no LVs"
        return f"{plan.vg}: {vg.free_gb:g}G free of {vg.size_gb:g}G; LVs: {lvs}"

    @staticmethod
    def _recovery(plan: Plan, failed: list[str] | None) -> str:
        done = "Earlier steps may have taken effect; nothing was rolled back. "
        if failed and failed[0].startswith("mkfs"):
            return (done + f"The LV {plan.vg}/{plan.lv} likely exists without a "
                    "filesystem. Inspect with lvs, then either format it manually "
                    "or remove it with lvremove if you are sure it is the new LV.")
        if plan.kind == "init":
            return (done + "Check pvs/vgs: a PV may exist without its VG. "
                    "Finish with vgcreate manually or pvremove the new PV only "
                    "after verifying it holds no data.")
        if plan.kind == "extend_lv":
            return (done + "Check lvs and df -h: the LV may be larger than its "
                    "filesystem. Grow the filesystem manually (resize2fs/xfs_growfs) "
                    "once you confirm the LV size.")
        return done + "Inspect pvs/vgs/lvs and the audit log, then fix forward manually."

    # -------------------------------------------------------------- apply
    def apply(
        self,
        plan: Plan,
        confirmation: str,
        on_step: Callable[[int, int, list[str]], None] | None = None,
    ) -> ApplyResult:
        self._validate(plan, confirmation)
        result = ApplyResult(plan_title=plan.title)
        from .safety import preflight

        # Final revalidation immediately before execution. This narrows but
        # cannot eliminate the TOCTOU window (see docs/PRIVILEGE_MODEL.md).
        problems = preflight(plan, self.snapshot_provider())
        if problems:
            result.steps = [StepResult(c, None, status="skipped") for c in plan.commands]
            result.recovery_guidance = "Nothing ran. Re-preview against the current state."
            error = ExecutorError(
                "Preflight revalidation failed; nothing was executed:\n- "
                + "\n- ".join(problems),
                result=result,
            )
            self._audit(plan, result, error=str(error))
            raise error

        total = len(plan.commands)
        for index, command in enumerate(plan.commands):
            if on_step is not None:
                on_step(index + 1, total, command)
            try:
                argv = self._privileged(command)
                proc = self.runner(argv)
            except subprocess.TimeoutExpired:
                result.steps.append(StepResult(
                    command, None, status="unknown",
                    stderr="timed out; the command may or may not have completed"))
                result.steps.extend(
                    StepResult(c, None, status="skipped") for c in plan.commands[index + 1:])
                result.recovery_guidance = self._recovery(plan, command)
                result.final_state = self._final_state(plan)
                error = ExecutorError(
                    f"Command timed out: {' '.join(command)}. Its effect is unknown; "
                    "verify the storage state before retrying.", result=result)
                self._audit(plan, result, error=str(error))
                raise error
            except (OSError, ExecutorError) as exc:
                result.steps.append(StepResult(command, None, status="failed",
                                               stderr=str(exc)))
                result.steps.extend(
                    StepResult(c, None, status="skipped") for c in plan.commands[index + 1:])
                result.recovery_guidance = self._recovery(plan, command)
                result.final_state = self._final_state(plan)
                error = ExecutorError(f"Execution error: {exc}", result=result)
                self._audit(plan, result, error=str(error))
                raise error from exc

            status = "success" if proc.returncode == 0 else "failed"
            result.steps.append(StepResult(
                command=command, returncode=proc.returncode, status=status,
                stdout=(proc.stdout or "").strip(),
                stderr=(proc.stderr or "").strip()))
            if proc.returncode != 0:
                result.steps.extend(
                    StepResult(c, None, status="skipped") for c in plan.commands[index + 1:])
                result.recovery_guidance = self._recovery(plan, command)
                result.final_state = self._final_state(plan)
                if argv[0] == "pkexec" and proc.returncode in (126, 127):
                    message = ("Authentication was cancelled or denied; "
                               f"step not executed: {' '.join(command)}")
                else:
                    message = (f"Command failed ({proc.returncode}): {' '.join(command)}"
                               + (f" — {result.steps[index].stderr}"
                                  if result.steps[index].stderr else ""))
                error = ExecutorError(message + ". Stopped at first failure.",
                                      result=result)
                self._audit(plan, result, error=str(error))
                raise error

        result.final_state = self._final_state(plan)
        self._audit(plan, result)
        return result
