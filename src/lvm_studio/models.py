"""Storage model: disks, PVs, VGs and LVs parsed from read-only tool output.

The GUI and CLI share this model. Nothing here executes a command.
"""
from __future__ import annotations

from dataclasses import dataclass, field

SYSTEM_MOUNTPOINTS = {"/", "/boot", "/boot/efi"}
NON_CANDIDATE_TYPES = {"loop", "rom", "lvm"}


@dataclass
class Disk:
    name: str
    size: str
    type: str
    fstype: str | None = None
    mountpoints: list[str] = field(default_factory=list)
    children: list[Disk] = field(default_factory=list)
    maj_min: str = ""
    serial: str = ""

    @property
    def path(self) -> str:
        return f"/dev/{self.name}"

    def walk(self):
        yield self
        for child in self.children:
            yield from child.walk()

    @property
    def is_system(self) -> bool:
        """True if this disk (or a partition on it) hosts /, /boot or the ESP."""
        return any(
            mount in SYSTEM_MOUNTPOINTS
            for node in self.walk()
            for mount in node.mountpoints
        )

    @property
    def is_mounted(self) -> bool:
        return any(node.mountpoints for node in self.walk())

    @property
    def pv_candidate(self) -> bool:
        """A disk/partition that may be offered for pvcreate in the GUI."""
        return (
            self.type in {"disk", "part"}
            and not self.is_system
            and not self.is_mounted
            and self.fstype != "LVM2_member"
        )

    @property
    def lock_reason(self) -> str | None:
        if self.is_system:
            return "System disk — locked"
        if self.fstype == "LVM2_member":
            return "Already a PV"
        if self.is_mounted:
            return "Mounted — locked"
        if self.type in NON_CANDIDATE_TYPES:
            return "Not a physical disk"
        return None


@dataclass
class PhysicalVolume:
    name: str
    vg_name: str = ""
    size_gb: float = 0.0
    free_gb: float = 0.0


@dataclass
class VolumeGroup:
    name: str
    size_gb: float = 0.0
    free_gb: float = 0.0
    pv_count: int = 0
    lv_count: int = 0

    @property
    def used_gb(self) -> float:
        return max(0.0, self.size_gb - self.free_gb)


@dataclass
class LogicalVolume:
    name: str
    vg_name: str
    size_gb: float = 0.0
    attr: str = ""
    origin: str = ""

    @property
    def is_snapshot(self) -> bool:
        return bool(self.origin)

    @property
    def path(self) -> str:
        return f"/dev/{self.vg_name}/{self.name}"


@dataclass
class StorageSnapshot:
    disks: list[Disk] = field(default_factory=list)
    pvs: list[PhysicalVolume] = field(default_factory=list)
    vgs: list[VolumeGroup] = field(default_factory=list)
    lvs: list[LogicalVolume] = field(default_factory=list)
    lvm_available: bool = False
    # ok | missing (tools not installed) | permission (need privileges) | error
    lvm_status: str = "error"
    source: str = "real scan"

    def lvs_in(self, vg_name: str) -> list[LogicalVolume]:
        return [lv for lv in self.lvs if lv.vg_name == vg_name]

    def pv_candidates(self) -> list[Disk]:
        candidates: list[Disk] = []
        for disk in self.disks:
            for node in disk.walk():
                if node.pv_candidate:
                    # Prefer partitions over their parent disk when both qualify:
                    # offering both would invite double-use of the same space.
                    if node.type == "disk" and any(c.pv_candidate for c in node.children):
                        continue
                    candidates.append(node)
        return candidates


def _parse_disk(node: dict) -> Disk:
    return Disk(
        name=node.get("name", "?"),
        size=str(node.get("size", "")),
        type=node.get("type", ""),
        fstype=node.get("fstype"),
        mountpoints=[m for m in (node.get("mountpoints") or []) if m],
        maj_min=node.get("maj:min") or "",
        serial=node.get("serial") or node.get("wwn") or "",
        children=[_parse_disk(c) for c in (node.get("children") or [])],
    )


def parse_lsblk(data: dict) -> list[Disk]:
    return [_parse_disk(node) for node in data.get("blockdevices", [])]


def _float(value) -> float:
    try:
        return float(str(value).strip().lstrip("<>"))
    except (TypeError, ValueError):
        return 0.0


def _rows(report: dict, key: str) -> list[dict]:
    rows: list[dict] = []
    for block in report.get("report", []):
        rows.extend(block.get(key, []))
    return rows


def parse_lvm_reports(pvs: dict, vgs: dict, lvs: dict) -> tuple[
    list[PhysicalVolume], list[VolumeGroup], list[LogicalVolume]
]:
    pv_list = [
        PhysicalVolume(
            name=row.get("pv_name", ""),
            vg_name=row.get("vg_name", ""),
            size_gb=_float(row.get("pv_size")),
            free_gb=_float(row.get("pv_free")),
        )
        for row in _rows(pvs, "pv")
    ]
    vg_list = [
        VolumeGroup(
            name=row.get("vg_name", ""),
            size_gb=_float(row.get("vg_size")),
            free_gb=_float(row.get("vg_free")),
            pv_count=int(_float(row.get("pv_count"))),
            lv_count=int(_float(row.get("lv_count"))),
        )
        for row in _rows(vgs, "vg")
    ]
    lv_list = [
        LogicalVolume(
            name=row.get("lv_name", ""),
            vg_name=row.get("vg_name", ""),
            size_gb=_float(row.get("lv_size")),
            attr=row.get("lv_attr", ""),
            origin=row.get("origin", "") or "",
        )
        for row in _rows(lvs, "lv")
    ]
    return pv_list, vg_list, lv_list
