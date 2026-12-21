"""LVM Studio desktop GUI (PySide6).

Bound to the real read-only scan by default; ``--demo`` uses labelled sample
data and disables applying. Applying a plan requires typed confirmation in a
dialog and goes through the guarded executor (allow-list, preflight
revalidation, audit log) on a worker thread.
"""
from __future__ import annotations

import argparse
import sys

from PySide6.QtCore import Qt, QThread, Signal
from PySide6.QtGui import QColor, QFont, QPainter
from PySide6.QtWidgets import (
    QApplication,
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFormLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMainWindow,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QSpinBox,
    QSplitter,
    QTabWidget,
    QTreeWidget,
    QTreeWidgetItem,
    QVBoxLayout,
    QWidget,
)

from . import __version__
from .core import Plan, plan_create_lv, plan_extend_lv, plan_init, plan_snapshot
from .executor import ConfirmationError, ExecutorError, PlanExecutor
from .models import StorageSnapshot, VolumeGroup
from .scanner import collect_snapshot, collect_snapshot_privileged, sample_snapshot

SEGMENT_COLORS = ["#f2a7c3", "#b9a7e8", "#e8b45a", "#7fd6a4", "#8ecae6", "#ffb4a2"]

STYLE = """
QMainWindow, QWidget { background: #0e1424; color: #f4f1ea; font-size: 14px; }
QGroupBox { border: 1px solid #2a3552; border-radius: 14px; margin-top: 14px; padding: 14px; }
QGroupBox::title { subcontrol-origin: margin; left: 14px; padding: 0 6px; color: #e8b45a; font-weight: 700; }
QLineEdit, QComboBox, QSpinBox { background: #070b16; border: 1px solid #2a3552; border-radius: 9px; padding: 7px 9px; }
QLineEdit:focus, QComboBox:focus, QSpinBox:focus { border-color: #b9a7e8; }
QListWidget, QTreeWidget, QPlainTextEdit { background: #070b16; border: 1px solid #2a3552; border-radius: 12px; padding: 6px; }
QPushButton { background: #1b2542; border: 1px solid #2a3552; border-radius: 10px; padding: 8px 14px; }
QPushButton:hover { border-color: #b9a7e8; }
QPushButton#primary { background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 #e8b45a, stop:1 #f2a7c3);
                      color: #141021; font-weight: 800; border: none; padding: 11px 14px; }
QTabWidget::pane { border: 1px solid #2a3552; border-radius: 12px; }
QTabBar::tab { background: #141c33; padding: 8px 16px; border-radius: 9px; margin-right: 4px; }
QTabBar::tab:selected { background: #b9a7e8; color: #141021; font-weight: 700; }
QLabel#title { font-size: 27px; font-weight: 800; }
QLabel#subtitle { color: #a9b2c8; }
QLabel#badge { color: #7fd6a4; border: 1px solid #2a3552; border-radius: 999px; padding: 6px 12px; }
QListWidget::indicator { width: 17px; height: 17px; border: 1px solid #5a6a94; border-radius: 5px; background: #141c33; }
QListWidget::indicator:checked { background: #b9a7e8; border-color: #b9a7e8; }
"""


class PoolBar(QWidget):
    """VG pool visualisation: one segment per LV, plus free space."""

    def __init__(self) -> None:
        super().__init__()
        self.setMinimumHeight(46)
        self._vg: VolumeGroup | None = None
        self._lvs: list = []

    def set_pool(self, vg: VolumeGroup | None, lvs: list) -> None:
        self._vg, self._lvs = vg, lvs
        self.update()

    def paintEvent(self, _event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        rect = self.rect().adjusted(1, 6, -1, -6)
        painter.setPen(QColor("#2a3552"))
        painter.setBrush(QColor("#141c33"))
        painter.drawRoundedRect(rect, 10, 10)
        if not self._vg or self._vg.size_gb <= 0:
            painter.setPen(QColor("#a9b2c8"))
            painter.drawText(rect, Qt.AlignmentFlag.AlignCenter, "No volume group selected")
            return
        x = rect.x()
        font = QFont()
        font.setPointSize(9)
        font.setBold(True)
        painter.setFont(font)
        for index, lv in enumerate(self._lvs):
            width = rect.width() * lv.size_gb / self._vg.size_gb
            segment = rect.adjusted(int(x - rect.x()), 0, int(x - rect.x() + width) - rect.width(), 0)
            painter.setBrush(QColor(SEGMENT_COLORS[index % len(SEGMENT_COLORS)]))
            painter.setPen(Qt.PenStyle.NoPen)
            painter.drawRect(segment)
            painter.setPen(QColor("#141021"))
            if width > 70:
                painter.drawText(segment, Qt.AlignmentFlag.AlignCenter,
                                 f"{lv.name} {lv.size_gb:g}G")
            x += width
        if self._vg.free_gb > 0:
            free_rect = rect.adjusted(int(x - rect.x()), 0, 0, 0)
            painter.setPen(QColor("#a9b2c8"))
            if free_rect.width() > 60:
                painter.drawText(free_rect, Qt.AlignmentFlag.AlignCenter,
                                 f"free {self._vg.free_gb:g}G")


class ApplyWorker(QThread):
    """Runs the guarded executor off the UI thread."""

    succeeded = Signal(object)
    failed = Signal(object)  # (message, ApplyResult | None)
    progress = Signal(int, int, str)

    def __init__(self, plan: Plan, confirmation: str) -> None:
        super().__init__()
        self._plan = plan
        self._confirmation = confirmation

    def run(self) -> None:
        try:
            result = PlanExecutor().apply(
                self._plan,
                confirmation=self._confirmation,
                on_step=lambda i, total, cmd: self.progress.emit(i, total, " ".join(cmd)),
            )
        except (ConfirmationError, ExecutorError) as exc:
            self.failed.emit((str(exc), getattr(exc, "result", None)))
        except Exception as exc:  # noqa: BLE001 - propagate, never die silently
            self.failed.emit((f"Unexpected worker error: {exc}", None))
        else:
            self.succeeded.emit(result)


class PrivilegedScanWorker(QThread):
    """Runs the pkexec read-only scan off the UI thread."""

    succeeded = Signal(object)
    failed = Signal(str)

    def run(self) -> None:
        try:
            snapshot = collect_snapshot_privileged()
        except Exception as exc:  # noqa: BLE001 - propagate, never die silently
            self.failed.emit(f"Privileged scan failed: {exc}")
        else:
            self.succeeded.emit(snapshot)


class MainWindow(QMainWindow):
    def __init__(self, snapshot: StorageSnapshot) -> None:
        super().__init__()
        self.snapshot = snapshot
        self.current_plan: Plan | None = None
        self._worker: ApplyWorker | None = None
        self._scan_worker: PrivilegedScanWorker | None = None
        self.setWindowTitle(f"LVM Studio {__version__} — Linux LVM manager")
        self.resize(1180, 760)
        self.setStyleSheet(STYLE)
        self._build_ui()
        self._load_snapshot()
        self._refresh_plan()

    # ------------------------------------------------------------------ UI
    def _build_ui(self) -> None:
        central = QWidget()
        root = QVBoxLayout(central)
        root.setContentsMargins(22, 18, 22, 18)
        root.setSpacing(14)

        header = QHBoxLayout()
        titles = QVBoxLayout()
        title = QLabel("LVM Studio")
        title.setObjectName("title")
        subtitle = QLabel("Disk → PV → VG → LV · plan, preview, then apply")
        subtitle.setObjectName("subtitle")
        titles.addWidget(title)
        titles.addWidget(subtitle)
        header.addLayout(titles)
        header.addStretch()
        self.badge = QLabel()
        self.badge.setObjectName("badge")
        header.addWidget(self.badge, alignment=Qt.AlignmentFlag.AlignVCenter)
        self.privileged_scan_button = QPushButton("🔑 Scan with privileges")
        self.privileged_scan_button.setToolTip(
            "List PV/VG/LV via pkexec (read-only pvs/vgs/lvs only)")
        self.privileged_scan_button.clicked.connect(self._privileged_rescan)
        self.privileged_scan_button.hide()
        header.addWidget(self.privileged_scan_button,
                         alignment=Qt.AlignmentFlag.AlignVCenter)
        refresh = QPushButton("↻ Rescan")
        refresh.clicked.connect(self._rescan)
        header.addWidget(refresh, alignment=Qt.AlignmentFlag.AlignVCenter)
        root.addLayout(header)
        self.summary = QLabel()
        self.summary.setStyleSheet(
            "background:#141c33;border:1px solid #2a3552;border-radius:12px;padding:10px 14px;color:#a9b2c8"
        )
        root.addWidget(self.summary)

        splitter = QSplitter(Qt.Orientation.Horizontal)
        splitter.addWidget(self._build_storage_panel())
        splitter.addWidget(self._build_operation_panel())
        splitter.setSizes([560, 560])
        root.addWidget(splitter, stretch=1)
        self.setCentralWidget(central)
        self.statusBar().showMessage(
            "Demo data — applying is disabled." if self.snapshot.source == "demo data"
            else "Preview first: applying requires typed confirmation."
        )

    def _build_storage_panel(self) -> QWidget:
        panel = QWidget()
        layout = QVBoxLayout(panel)
        layout.setContentsMargins(0, 0, 6, 0)

        disks_box = QGroupBox("Disks — tick candidates for a new VG")
        disks_layout = QVBoxLayout(disks_box)
        self.disk_list = QListWidget()
        self.disk_list.itemChanged.connect(self._refresh_plan)
        disks_layout.addWidget(self.disk_list)
        layout.addWidget(disks_box)

        tree_box = QGroupBox("Storage hierarchy — PVs → VGs → LVs")
        tree_layout = QVBoxLayout(tree_box)
        self.tree = QTreeWidget()
        self.tree.setHeaderLabels(["Name", "Size", "Free / detail"])
        self.tree.setColumnWidth(0, 220)
        tree_layout.addWidget(self.tree)
        self.pool_bar = PoolBar()
        tree_layout.addWidget(self.pool_bar)
        self.pool_label = QLabel()
        self.pool_label.setStyleSheet("color:#a9b2c8")
        tree_layout.addWidget(self.pool_label)
        layout.addWidget(tree_box)
        return panel

    def _build_operation_panel(self) -> QWidget:
        panel = QWidget()
        layout = QVBoxLayout(panel)
        layout.setContentsMargins(6, 0, 0, 0)

        vg_row = QHBoxLayout()
        vg_row.addWidget(QLabel("Volume group"))
        self.vg_combo = QComboBox()
        self.vg_combo.currentTextChanged.connect(self._on_vg_changed)
        vg_row.addWidget(self.vg_combo, stretch=1)
        self.new_vg_button = QPushButton("+ New VG")
        self.new_vg_button.setToolTip(
            "Create a new volume group from the disks ticked on the left")
        self.new_vg_button.clicked.connect(self._open_new_vg_tab)
        vg_row.addWidget(self.new_vg_button)
        layout.addLayout(vg_row)

        self.tabs = QTabWidget()
        self.tabs.currentChanged.connect(self._refresh_plan)
        self.tabs.addTab(self._create_tab(), "Create LV")
        self.tabs.addTab(self._extend_tab(), "Extend LV")
        self.tabs.addTab(self._snapshot_tab(), "Snapshot")
        self.tabs.addTab(self._init_tab(), "New VG")
        layout.addWidget(self.tabs)

        plan_box = QGroupBox("Preview — exact commands · nothing runs until you Apply")
        plan_layout = QVBoxLayout(plan_box)
        self.plan_view = QPlainTextEdit()
        self.plan_view.setReadOnly(True)
        mono = QFont("monospace")
        mono.setPointSize(11)
        self.plan_view.setFont(mono)
        plan_layout.addWidget(self.plan_view)
        copy_button = QPushButton("Copy commands")
        copy_button.clicked.connect(self._copy_plan)
        plan_layout.addWidget(copy_button)
        self.apply_button = QPushButton("Apply plan…")
        self.apply_button.setObjectName("primary")
        self.apply_button.clicked.connect(self._apply_plan)
        plan_layout.addWidget(self.apply_button)
        layout.addWidget(plan_box, stretch=1)
        return panel

    def _spin(self, value: int, maximum: int = 4096) -> QSpinBox:
        spin = QSpinBox()
        spin.setRange(1, maximum)
        spin.setValue(value)
        spin.setSuffix(" G")
        spin.valueChanged.connect(self._refresh_plan)
        return spin

    def _line(self, text: str) -> QLineEdit:
        line = QLineEdit(text)
        line.textChanged.connect(self._refresh_plan)
        return line

    def _create_tab(self) -> QWidget:
        tab = QWidget()
        form = QFormLayout(tab)
        self.new_lv_name = self._line("lv_projects")
        self.new_lv_size = self._spin(4)
        self.new_lv_fs = QComboBox()
        self.new_lv_fs.addItems(["ext4", "xfs", "btrfs", "none"])
        self.new_lv_fs.currentTextChanged.connect(self._refresh_plan)
        self.new_lv_mount = self._line("/mnt/projects")
        form.addRow("LV name", self.new_lv_name)
        form.addRow("Size", self.new_lv_size)
        form.addRow("Filesystem", self.new_lv_fs)
        form.addRow("Mount point (optional)", self.new_lv_mount)
        return tab

    def _extend_tab(self) -> QWidget:
        tab = QWidget()
        form = QFormLayout(tab)
        self.extend_lv = QComboBox()
        self.extend_lv.currentTextChanged.connect(self._refresh_plan)
        self.extend_size = self._spin(5)
        form.addRow("Logical volume", self.extend_lv)
        form.addRow("Add", self.extend_size)
        return tab

    def _snapshot_tab(self) -> QWidget:
        tab = QWidget()
        form = QFormLayout(tab)
        self.snap_lv = QComboBox()
        self.snap_lv.currentTextChanged.connect(self._refresh_plan)
        self.snap_size = self._spin(2)
        form.addRow("Logical volume", self.snap_lv)
        form.addRow("Snapshot size", self.snap_size)
        return tab

    def _init_tab(self) -> QWidget:
        tab = QWidget()
        form = QFormLayout(tab)
        self.new_vg_name = self._line("vg_data")
        form.addRow("New VG name", self.new_vg_name)
        note = QLabel(
            "Uses the disks ticked on the left. pvcreate wipes existing "
            "signatures — the system disk can never be ticked."
        )
        note.setWordWrap(True)
        note.setStyleSheet("color:#ff9a9a")
        form.addRow(note)
        return tab

    def _open_new_vg_tab(self) -> None:
        self.tabs.setCurrentIndex(3)  # New VG tab
        self.new_vg_name.setFocus()
        self.new_vg_name.selectAll()
        self.statusBar().showMessage(
            "Tick free disks on the left, name the new VG, then review the plan.",
            5000)

    # -------------------------------------------------------------- data
    def _load_snapshot(self) -> None:
        snap = self.snapshot
        lvm_note = {
            "ok": "",
            "missing": " · LVM tools not installed",
            "permission": " · LVM needs privileges to list PV/VG/LV",
            "error": " · LVM scan failed",
        }[snap.lvm_status]
        self.badge.setText(f"● {snap.source}{lvm_note}")
        self.privileged_scan_button.setVisible(
            snap.lvm_status == "permission" and snap.source != "demo data")
        self.disk_list.blockSignals(True)
        self.disk_list.clear()
        candidates = {disk.path for disk in snap.pv_candidates()}
        for disk in snap.disks:
            for node in disk.walk():
                if node.type in {"loop", "rom"}:
                    continue
                reason = node.lock_reason
                label = f"{node.path} · {node.size} · {node.type}"
                if node.fstype:
                    label += f" · {node.fstype}"
                if node.mountpoints:
                    label += f" · {', '.join(node.mountpoints)}"
                if reason:
                    label += f"   🔒 {reason}"
                item = QListWidgetItem(label)
                item.setData(Qt.ItemDataRole.UserRole, node.path)
                if node.path in candidates:
                    item.setFlags(item.flags() | Qt.ItemFlag.ItemIsUserCheckable)
                    item.setCheckState(Qt.CheckState.Unchecked)
                else:
                    item.setFlags(item.flags() & ~Qt.ItemFlag.ItemIsEnabled)
                self.disk_list.addItem(item)
        self.disk_list.blockSignals(False)

        self.tree.clear()
        for vg in snap.vgs:
            vg_item = QTreeWidgetItem(
                [vg.name, f"{vg.size_gb:g}G",
                 f"{vg.free_gb:g}G free · {vg.pv_count} PV · {vg.lv_count} LV"]
            )
            for pv in snap.pvs:
                if pv.vg_name == vg.name:
                    vg_item.addChild(QTreeWidgetItem(
                        [f"PV {pv.name}", f"{pv.size_gb:g}G", f"{pv.free_gb:g}G free"]))
            for lv in snap.lvs_in(vg.name):
                detail = f"snapshot of {lv.origin}" if lv.is_snapshot else lv.path
                vg_item.addChild(QTreeWidgetItem([lv.name, f"{lv.size_gb:g}G", detail]))
            self.tree.addTopLevelItem(vg_item)
            vg_item.setExpanded(True)
        if not snap.vgs:
            self.tree.addTopLevelItem(
                QTreeWidgetItem(["No volume group found", "", "Create one from the New VG tab"])
            )

        total_free = sum(vg.free_gb for vg in snap.vgs)
        self.summary.setText(
            f"Disks: {len(snap.disks)}    ·    PVs: {len(snap.pvs)}    ·    "
            f"VGs: {len(snap.vgs)}    ·    LVs: {len(snap.lvs)}    ·    "
            f"VG free space: {total_free:g}G"
            + ("" if snap.lvm_available else
               "    ·    " + {
                   "missing": "install lvm2 to see PV/VG/LV",
                   "permission": "run with privileges to see PV/VG/LV",
                   "error": "LVM scan failed",
               }.get(snap.lvm_status, "LVM unavailable"))
        )
        self.vg_combo.blockSignals(True)
        self.vg_combo.clear()
        self.vg_combo.addItems([vg.name for vg in snap.vgs])
        self.vg_combo.blockSignals(False)
        self._on_vg_changed()

    def _current_vg(self) -> VolumeGroup | None:
        name = self.vg_combo.currentText()
        return next((vg for vg in self.snapshot.vgs if vg.name == name), None)

    def _on_vg_changed(self, *_args) -> None:
        vg = self._current_vg()
        lv_names = [lv.name for lv in self.snapshot.lvs_in(vg.name)] if vg else []
        for combo in (self.extend_lv, self.snap_lv):
            combo.blockSignals(True)
            combo.clear()
            combo.addItems(lv_names)
            combo.blockSignals(False)
        self.pool_bar.set_pool(vg, self.snapshot.lvs_in(vg.name) if vg else [])
        self.pool_label.setText(
            f"{vg.name}: {vg.used_gb:g}G used · {vg.free_gb:g}G free · {vg.size_gb:g}G total"
            if vg else "No VG selected."
        )
        self._refresh_plan()

    def _privileged_rescan(self) -> None:
        self.privileged_scan_button.setEnabled(False)
        self.statusBar().showMessage(
            "Waiting for authentication — read-only pvs/vgs/lvs via pkexec…")
        self._scan_worker = PrivilegedScanWorker()
        self._scan_worker.succeeded.connect(self._on_privileged_scan)
        self._scan_worker.failed.connect(self._on_privileged_scan_failed)
        self._scan_worker.start()

    def _on_privileged_scan(self, snapshot) -> None:
        self.privileged_scan_button.setEnabled(True)
        if snapshot.lvm_available:
            self.snapshot = snapshot
            self._load_snapshot()
            self._refresh_plan()
            self.statusBar().showMessage("Privileged scan complete (read-only).", 4000)
        else:
            self.statusBar().showMessage(
                "Privileged scan did not return LVM state "
                "(authentication cancelled or denied?).", 6000)

    def _on_privileged_scan_failed(self, error: str) -> None:
        self.privileged_scan_button.setEnabled(True)
        QMessageBox.warning(self, "Privileged scan", error)

    def _rescan(self) -> None:
        if self.snapshot.source == "demo data":
            self.snapshot = sample_snapshot()
        else:
            self.snapshot = collect_snapshot()
        self._load_snapshot()
        self._refresh_plan()
        self.statusBar().showMessage("Rescan complete (read-only).", 4000)

    # -------------------------------------------------------------- plan
    def _checked_pvs(self) -> list[str]:
        return [
            self.disk_list.item(i).data(Qt.ItemDataRole.UserRole)
            for i in range(self.disk_list.count())
            if self.disk_list.item(i).checkState() == Qt.CheckState.Checked
        ]

    def _refresh_plan(self, *_args) -> None:
        if not hasattr(self, "plan_view"):
            return
        vg_name = self.vg_combo.currentText()
        operation = self.tabs.currentIndex()
        try:
            if operation == 0:
                if not vg_name:
                    raise ValueError("No volume group exists yet — start with the New VG tab.")
                plan = plan_create_lv(
                    vg_name, self.new_lv_name.text().strip(),
                    f"{self.new_lv_size.value()}G", self.new_lv_fs.currentText(),
                    self.new_lv_mount.text().strip() or None,
                )
            elif operation == 1:
                if not self.extend_lv.currentText():
                    raise ValueError("No logical volume to extend in this VG.")
                plan = plan_extend_lv(vg_name, self.extend_lv.currentText(),
                                      f"{self.extend_size.value()}G")
            elif operation == 2:
                if not self.snap_lv.currentText():
                    raise ValueError("No logical volume to snapshot in this VG.")
                plan = plan_snapshot(vg_name, self.snap_lv.currentText(),
                                     f"{self.snap_size.value()}G")
            else:
                pvs = self._checked_pvs()
                if not pvs:
                    raise ValueError("Tick at least one candidate disk on the left.")
                plan = plan_init(pvs, self.new_vg_name.text().strip())
            if plan.kind == "init":
                nodes = {node.path: node for disk in self.snapshot.disks for node in disk.walk()}
                plan.expected_devices = {
                    path: (nodes[path].size, nodes[path].type, nodes[path].fstype or "",
                           nodes[path].maj_min, nodes[path].serial)
                    for path in plan.devices if path in nodes
                }
            self.current_plan = plan
            self.plan_view.setPlainText(plan.render())
        except ValueError as exc:
            self.current_plan = None
            self.plan_view.setPlainText(f"# {exc}")
        self.apply_button.setEnabled(
            self.current_plan is not None and self.snapshot.source != "demo data"
        )
        self.apply_button.setText(
            "Apply plan…" if self.snapshot.source != "demo data"
            else "Apply disabled in demo mode"
        )

    def _apply_plan(self) -> None:
        plan = self.current_plan
        if plan is None or self.snapshot.source == "demo data":
            return
        dialog = QDialog(self)
        dialog.setWindowTitle("Confirm applying this plan")
        layout = QVBoxLayout(dialog)
        intro = QLabel(
            f"<b>{plan.title}</b><br><br>"
            "These exact commands will run (privileged steps via pkexec). "
            "This cannot be undone automatically."
        )
        intro.setWordWrap(True)
        layout.addWidget(intro)
        commands = QPlainTextEdit(plan.render())
        commands.setReadOnly(True)
        layout.addWidget(commands)
        layout.addWidget(QLabel(f"Type exactly:  {plan.confirm_token}"))
        typed = QLineEdit()
        layout.addWidget(typed)
        understood = QCheckBox("I checked the target disk/VG/LV and have a backup")
        layout.addWidget(understood)
        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Cancel | QDialogButtonBox.StandardButton.Ok
        )
        buttons.button(QDialogButtonBox.StandardButton.Ok).setText("Apply")
        buttons.accepted.connect(dialog.accept)
        buttons.rejected.connect(dialog.reject)
        layout.addWidget(buttons)
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return
        if not understood.isChecked():
            QMessageBox.warning(self, "Not applied",
                                "Tick the backup/target check before applying.")
            return
        self.apply_button.setEnabled(False)
        self.apply_button.setText("Applying… do not close the window")
        self.statusBar().showMessage(
            "Applying plan — privileged steps may ask for authentication…")
        self._worker = ApplyWorker(plan, typed.text())
        self._worker.succeeded.connect(self._on_apply_succeeded)
        self._worker.failed.connect(self._on_apply_failed)
        self._worker.progress.connect(self._on_apply_progress)
        self._worker.start()

    def _on_apply_progress(self, step: int, total: int, command: str) -> None:
        # Step counts are real; no invented percentages.
        self.statusBar().showMessage(f"Applying — step {step}/{total}: {command}")
        self.apply_button.setText(f"Applying… step {step}/{total}")

    def _on_apply_succeeded(self, result) -> None:
        message = f"{result.plan_title}\n\n{result.summary()}\n\nAudit log: {result.audit_path}"
        if result.audit_error:
            message += f"\nWarning: audit log could not be written: {result.audit_error}"
        QMessageBox.information(self, "Applied and verified", message)
        self._rescan()

    def _on_apply_failed(self, payload) -> None:
        error, result = payload
        detail = error
        if result is not None and result.steps:
            detail += "\n\n" + result.summary()
        QMessageBox.critical(self, "Not applied / failed", detail)
        self._rescan()

    def closeEvent(self, event) -> None:
        if self._worker is not None and self._worker.isRunning():
            QMessageBox.warning(
                self, "Apply in progress",
                "A plan is being applied. Wait for it to finish before closing — "
                "closing now would not stop the privileged commands.")
            event.ignore()
            return
        super().closeEvent(event)

    def _copy_plan(self) -> None:
        QApplication.clipboard().setText(self.plan_view.toPlainText())
        self.statusBar().showMessage("Commands copied to clipboard.", 3000)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="LVM Studio desktop GUI (preview only).")
    parser.add_argument("--demo", action="store_true",
                        help="Use clearly-labelled sample data instead of scanning this machine")
    parser.add_argument("--screenshot", metavar="PATH",
                        help="Render the window, save a PNG screenshot, and exit (for docs)")
    args = parser.parse_args(argv)

    app = QApplication(sys.argv[:1])
    app.setApplicationName("LVM Studio")
    snapshot = sample_snapshot() if args.demo else collect_snapshot()
    window = MainWindow(snapshot)
    window.show()
    if args.screenshot:
        app.processEvents()
        window.grab().save(args.screenshot)
        return 0
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
