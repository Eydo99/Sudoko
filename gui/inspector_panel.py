"""Dual TA AC-3 Queue Log, Interactive Search Tree, and Cell CSP Variable Inspector."""

from PySide6.QtCore import QAbstractTableModel, QModelIndex, Qt, Signal
from PySide6.QtGui import QColor, QFont, QGuiApplication
from PySide6.QtWidgets import (
    QCheckBox,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QTableView,
    QTabWidget,
    QTreeWidget,
    QTreeWidgetItem,
    QVBoxLayout,
    QWidget,
)

from model.constraints import BOXES, COLUMNS, PEERS, ROWS, Cell
from solver.diagnostics import SolveDiagnostics, TimelineStep
from solver.trace import (
    ArcCheckEntry,
    Backtracked,
    CandidatesRemoved,
    ContradictionFound,
    DigitForced,
    GuessMade,
    SolveFinished,
    SolveStarted,
)
from solver.trace_view import (
    cell_label,
    describe_event,
    format_ac3_log,
    format_arc,
    format_domain,
    format_trace_tree,
)

from .theme import Palette


class _AC3LogTableModel(QAbstractTableModel):
    """Virtualized Qt table model rendering tens of thousands of AC-3 arc checks at 60 FPS."""

    HEADERS = (
        "Step",
        "Br",
        "Arc (Xi → Xj)",
        "Affected?",
        "Removed",
        "New Domain of Xi",
        "Target Xj",
        "New Arcs Added (Xk → Xi)",
    )

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._all_rows: list[tuple[ArcCheckEntry, int]] = []  # (entry, timeline_index)
        self._visible_rows: list[tuple[ArcCheckEntry, int]] = []
        self._show_all_arcs: bool = True
        self._search_query: str = ""

    def set_entries(self, rows: list[tuple[ArcCheckEntry, int]]) -> None:
        self._all_rows = rows
        self._apply_filter()

    def set_filter(self, *, show_all_arcs: bool, search_query: str) -> None:
        self._show_all_arcs = show_all_arcs
        self._search_query = search_query.strip().upper()
        self._apply_filter()

    def visible_entries(self) -> list[ArcCheckEntry]:
        return [entry for entry, _ in self._visible_rows]

    def timeline_index_for_row(self, row: int) -> int | None:
        if 0 <= row < len(self._visible_rows):
            return self._visible_rows[row][1]
        return None

    def row_for_timeline_index(self, timeline_index: int) -> int | None:
        # Binary search since timeline_index is strictly increasing!
        lo, hi = 0, len(self._visible_rows) - 1
        best = None
        while lo <= hi:
            mid = (lo + hi) // 2
            t_idx = self._visible_rows[mid][1]
            if t_idx == timeline_index:
                return mid
            if t_idx < timeline_index:
                best = mid
                lo = mid + 1
            else:
                hi = mid - 1
        return best

    def _apply_filter(self) -> None:
        self.beginResetModel()
        q = self._search_query
        filtered: list[tuple[ArcCheckEntry, int]] = []
        for entry, t_idx in self._all_rows:
            if not self._show_all_arcs and not entry.changed:
                continue
            if q:
                src, tgt = entry.arc
                label_pair = f"{cell_label(src)} {cell_label(tgt)}"
                if q not in label_pair:
                    continue
            filtered.append((entry, t_idx))
        self._visible_rows = filtered
        self.endResetModel()

    def rowCount(self, parent: QModelIndex = QModelIndex()) -> int:
        if parent.isValid():
            return 0
        return len(self._visible_rows)

    def columnCount(self, parent: QModelIndex = QModelIndex()) -> int:
        if parent.isValid():
            return 0
        return len(self.HEADERS)

    def headerData(self, section: int, orientation: Qt.Orientation, role: int = Qt.ItemDataRole.DisplayRole):
        if role == Qt.ItemDataRole.DisplayRole and orientation == Qt.Orientation.Horizontal:
            return self.HEADERS[section]
        return None

    def data(self, index: QModelIndex, role: int = Qt.ItemDataRole.DisplayRole):
        if not index.isValid():
            return None
        entry, _ = self._visible_rows[index.row()]
        col = index.column()

        if role == Qt.ItemDataRole.DisplayRole:
            src, tgt = entry.arc
            if col == 0:
                return f"#{entry.step_index:04d}"
            if col == 1:
                return f"B{entry.branch_id}"
            if col == 2:
                return f"{cell_label(src)} → {cell_label(tgt)}"
            if col == 3:
                return "YES" if entry.changed else "NO"
            if col == 4:
                return format_domain(entry.removed) if entry.changed else "—"
            if col == 5:
                return format_domain(entry.source_after)
            if col == 6:
                return format_domain(entry.target_domain)
            if col == 7:
                if not entry.changed:
                    return "0 (unchanged)"
                if not entry.added_arcs:
                    return "0 (peers already queued)"
                preview = ", ".join(format_arc(a) for a in entry.added_arcs[:4])
                more = f" +{len(entry.added_arcs) - 4} more" if len(entry.added_arcs) > 4 else ""
                return f"{len(entry.added_arcs)}: {preview}{more}"

        if role == Qt.ItemDataRole.ToolTipRole:
            src, tgt = entry.arc
            added_all = (
                ", ".join(format_arc(a) for a in entry.added_arcs)
                if entry.added_arcs
                else "none"
            )
            return (
                f"Step #{entry.step_index} (Branch {entry.branch_id})\n"
                f"Arc: ({cell_label(src)} -> {cell_label(tgt)})\n"
                f"Domain Before: {format_domain(entry.source_before)}\n"
                f"Target {cell_label(tgt)} Domain: {format_domain(entry.target_domain)}\n"
                f"Affected: {'YES — removed ' + format_domain(entry.removed) if entry.changed else 'NO'}\n"
                f"New Domain of {cell_label(src)}: {format_domain(entry.source_after)}\n"
                f"New Neighbor Arcs Added ({len(entry.added_arcs)}): {added_all}\n"
                f"Queue Size After Pop: {entry.queue_size_after}"
            )

        if role == Qt.ItemDataRole.ForegroundRole:
            if not entry.source_after:
                return Palette.DIGIT_CONFLICT
            if col == 3:
                return Palette.DIGIT_FORCED if entry.changed else Palette.TEXT_MUTED
            if entry.changed and col in (2, 4, 5):
                return Palette.DIGIT_FORCED if len(entry.source_after) == 1 else QColor("#E2E8F0")
            if not entry.changed:
                return Palette.TEXT_SECONDARY

        if role == Qt.ItemDataRole.FontRole and col == 3 and entry.changed:
            f = QFont("Segoe UI", 10)
            f.setBold(True)
            return f

        return None


class InspectorPanel(QFrame):
    """Right-hand dock containing TA AC-3 Queue Log, Search Tree, and Cell CSP Inspector."""

    timeline_index_requested = Signal(int)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("Card")
        self._diagnostics: SolveDiagnostics | None = None
        self._tree_items_by_step: dict[int, QTreeWidgetItem] = {}
        self._tree_branches: dict[int, QTreeWidgetItem] = {}
        self._suppress_selection_signal: bool = False

        self._build_ui()

    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(10, 10, 10, 10)
        root.setSpacing(8)

        self._tabs = QTabWidget()
        self._tabs.addTab(self._build_ac3_log_tab(), "TA AC-3 Step Log")
        self._tabs.addTab(self._build_tree_tab(), "Search && Inference Tree")
        self._tabs.addTab(self._build_cell_inspector_tab(), "Cell CSP Inspector")
        root.addWidget(self._tabs)

    def add_custom_tab(self, widget: QWidget, title: str) -> int:
        return self._tabs.addTab(widget, title)

    def select_tab(self, index: int) -> None:
        if 0 <= index < self._tabs.count():
            self._tabs.setCurrentIndex(index)

    def _build_ac3_log_tab(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(8, 8, 8, 8)
        layout.setSpacing(8)

        info = QLabel(
            "Every popped arc (Xi → Xj): shows domain impact (YES/NO), updated domain D(Xi), "
            "and newly queued neighbor arcs (Xk → Xi). Click any row to jump on the board."
        )
        info.setWordWrap(True)
        info.setObjectName("MutedLabel")
        layout.addWidget(info)

        filter_row = QHBoxLayout()
        filter_row.setSpacing(8)

        self._chk_all_arcs = QCheckBox("Show Unchanged Arcs (NO)")
        self._chk_all_arcs.setChecked(True)
        self._chk_all_arcs.toggled.connect(self._on_log_filter_changed)

        self._search_edit = QLineEdit()
        self._search_edit.setPlaceholderText("Filter cell (e.g. R1C3)...")
        self._search_edit.textChanged.connect(self._on_log_filter_changed)

        self._log_count_lbl = QLabel("0 arcs")
        self._log_count_lbl.setObjectName("MutedLabel")

        filter_row.addWidget(self._chk_all_arcs)
        filter_row.addWidget(self._search_edit, 1)
        filter_row.addWidget(self._log_count_lbl)
        layout.addLayout(filter_row)

        self._log_model = _AC3LogTableModel(self)
        self._log_table = QTableView()
        self._log_table.setModel(self._log_model)
        self._log_table.setAlternatingRowColors(True)
        self._log_table.setSelectionBehavior(QTableView.SelectionBehavior.SelectRows)
        self._log_table.setSelectionMode(QTableView.SelectionMode.SingleSelection)
        self._log_table.verticalHeader().setVisible(False)
        self._log_table.verticalHeader().setDefaultSectionSize(26)

        hdr = self._log_table.horizontalHeader()
        hdr.setSectionResizeMode(QHeaderView.ResizeMode.Interactive)
        hdr.setStretchLastSection(True)
        self._log_table.setColumnWidth(0, 62)
        self._log_table.setColumnWidth(1, 40)
        self._log_table.setColumnWidth(2, 108)
        self._log_table.setColumnWidth(3, 72)
        self._log_table.setColumnWidth(4, 68)
        self._log_table.setColumnWidth(5, 130)
        self._log_table.setColumnWidth(6, 80)

        self._log_table.clicked.connect(self._on_log_row_clicked)
        layout.addWidget(self._log_table, 1)

        btn_row = QHBoxLayout()
        btn_copy = QPushButton("Copy Filtered Log")
        btn_copy.clicked.connect(self._copy_ac3_log)
        btn_export = QPushButton("Export Full TA AC-3 Log (.txt)")
        btn_export.clicked.connect(self._export_ac3_log)
        btn_row.addWidget(btn_copy)
        btn_row.addWidget(btn_export)
        layout.addLayout(btn_row)

        return page

    def _build_tree_tab(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(8, 8, 8, 8)
        layout.setSpacing(8)

        info = QLabel("Expand a branch to see its outcome and deductions. Click a step to replay it.")
        info.setWordWrap(True)
        info.setObjectName("MutedLabel")
        layout.addWidget(info)

        self._tree = QTreeWidget()
        self._tree.setHeaderLabels(["Search & Inference", "Branch", "Step"])
        self._tree.header().setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        self._tree.setColumnWidth(1, 64)
        self._tree.setColumnWidth(2, 68)
        self._tree.itemClicked.connect(self._on_tree_item_clicked)
        layout.addWidget(self._tree, 1)

        btn_row = QHBoxLayout()
        btn_expand = QPushButton("Expand Branches")
        btn_expand.clicked.connect(self._expand_tree_branches)
        btn_collapse = QPushButton("Collapse Branches")
        btn_collapse.clicked.connect(self._tree.collapseAll)
        btn_export_tree = QPushButton("Export Search Tree (.txt)")
        btn_export_tree.clicked.connect(self._export_tree)
        btn_row.addWidget(btn_expand)
        btn_row.addWidget(btn_collapse)
        btn_row.addWidget(btn_export_tree)
        layout.addLayout(btn_row)
        return page

    def _build_cell_inspector_tab(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(10, 10, 10, 10)
        layout.setSpacing(8)

        self._cell_header_lbl = QLabel("Variable X(1,1) — R1C1")
        self._cell_header_lbl.setObjectName("SectionTitle")
        layout.addWidget(self._cell_header_lbl)

        self._cell_details_box = QPlainTextEdit()
        self._cell_details_box.setReadOnly(True)
        self._cell_details_box.setStyleSheet(
            "font-family: 'Consolas', monospace; font-size: 12.5px; line-height: 1.4;"
        )
        layout.addWidget(self._cell_details_box, 1)
        return page

    # ---- Data Binding ----

    def clear_diagnostics(self) -> None:
        self._diagnostics = None
        self._log_model.set_entries([])
        self._log_count_lbl.setText("0 arcs")
        self._tree.clear()
        self._tree_items_by_step.clear()
        self._tree_branches.clear()

    def set_diagnostics(self, diagnostics: SolveDiagnostics) -> None:
        self._diagnostics = diagnostics

        # Build (ArcCheckEntry, timeline_index) pairs from timeline
        arc_rows: list[tuple[ArcCheckEntry, int]] = []
        seen_steps: set[int] = set()
        for step in diagnostics.timeline:
            if step.arc_entry is not None and step.arc_entry.step_index not in seen_steps:
                seen_steps.add(step.arc_entry.step_index)
                arc_rows.append((step.arc_entry, step.index))

        self._log_model.set_entries(arc_rows)
        self._update_log_count()

        self._rebuild_tree()

    def highlight_timeline_step(self, step: TimelineStep) -> None:
        """Synchronize log selection and tree highlight to the current playback step."""
        self._suppress_selection_signal = True
        try:
            row = self._log_model.row_for_timeline_index(step.index)
            if row is not None:
                idx = self._log_model.index(row, 0)
                self._log_table.selectRow(row)
                self._log_table.scrollTo(idx)

            item = self._tree_items_by_step.get(step.index)
            if item is not None:
                if isinstance(step.trace_event, (CandidatesRemoved, DigitForced)) and not item.parent().isExpanded():
                    return
                self._tree.setCurrentItem(item)
                self._tree.scrollToItem(item)
        finally:
            self._suppress_selection_signal = False

    def update_cell_inspector(
        self,
        cell: Cell,
        board: list[list[int]],
        domain: tuple[int, ...],
        origin: str,
    ) -> None:
        """Refresh Tab 3 with live variable, domain, unit, and 20-peer details for `cell`."""
        r, c = cell
        lbl = cell_label(cell)
        val = board[r][c]
        box_idx = (r // 3) * 3 + (c // 3)

        origin_desc = {
            "given": "Initial Clue (Locked Given)",
            "forced": "Forced Singleton via AC-3",
            "guess": "Assigned Guess via MRV/LCV Backtracking",
            "player": "User Input",
            "": "Unassigned Blank Variable",
        }.get(origin, "Unassigned")

        row_peers = [p for p in ROWS[r] if p != cell]
        col_peers = [p for p in COLUMNS[c] if p != cell]
        box_peers = [p for p in BOXES[box_idx] if p != cell and p[0] != r and p[1] != c]

        def fmt_peers(peers: list[Cell]) -> str:
            parts = []
            for pr, pc in peers:
                pv = board[pr][pc]
                parts.append(f"{cell_label((pr, pc))}={pv if pv else '.'}")
            return ", ".join(parts)

        self._cell_header_lbl.setText(f"CSP Variable {lbl}  —  Row {r + 1}, Col {c + 1}, Box {box_idx + 1}")
        text = (
            f"Variable ID      : {lbl}  (0-based tuple: {cell})\n"
            f"Assigned Value   : {val if val != 0 else 'None (Blank)'}\n"
            f"Assignment Source: {origin_desc}\n"
            f"Current Domain   : {format_domain(domain)}   (|D| = {len(domain)})\n"
            f"Binary Arcs      : 20 outgoing ({lbl} -> Xj) + 20 incoming (Xk -> {lbl})\n"
            f"{'-' * 58}\n"
            f"Row {r + 1} Peers (8) :\n  {fmt_peers(row_peers)}\n\n"
            f"Col {c + 1} Peers (8) :\n  {fmt_peers(col_peers)}\n\n"
            f"Extra Box {box_idx + 1} Peers (4):\n  {fmt_peers(box_peers)}\n"
            f"{'-' * 58}\n"
            f"Total Unique Peer Variables: {len(PEERS[cell])}"
        )
        self._cell_details_box.setPlainText(text)

    # ---- Tree Builder ----

    def _rebuild_tree(self) -> None:
        self._tree.clear()
        self._tree_items_by_step.clear()
        self._tree_branches.clear()
        if self._diagnostics is None:
            return

        inference_groups: dict[tuple[int, str], QTreeWidgetItem] = {}

        for step in self._diagnostics.timeline:
            ev = step.trace_event
            if ev is None:
                continue

            parent_branch = ev.parent_branch_id if isinstance(ev, GuessMade) else step.branch_id
            branch_item = self._tree_branches.get(parent_branch)
            parent_item = branch_item
            label = describe_event(ev)
            if isinstance(ev, SolveStarted):
                label = "Initial puzzle"
            elif isinstance(ev, GuessMade):
                label = f"Try {cell_label(ev.cell)} = {ev.digit}"
            elif isinstance(ev, (CandidatesRemoved, DigitForced)) and branch_item is not None:
                group_label = "Domain reductions" if isinstance(ev, CandidatesRemoved) else "Forced digits"
                group_key = (step.branch_id, group_label)
                if group_key not in inference_groups:
                    group = QTreeWidgetItem([group_label])
                    branch_item.addChild(group)
                    inference_groups[group_key] = group
                parent_item = inference_groups[group_key]

            item = QTreeWidgetItem([label, f"B{step.branch_id}", f"#{step.index + 1}"])
            item.setData(0, Qt.ItemDataRole.UserRole, step.index)
            item.setToolTip(0, describe_event(ev))

            if isinstance(ev, SolveStarted):
                item.setForeground(0, QColor("#93C5FD"))
            elif isinstance(ev, GuessMade):
                item.setForeground(0, Palette.DIGIT_GUESS)
            elif isinstance(ev, DigitForced):
                item.setForeground(0, Palette.DIGIT_FORCED)
            elif isinstance(ev, ContradictionFound):
                item.setForeground(0, Palette.DIGIT_CONFLICT)
            elif isinstance(ev, Backtracked):
                item.setForeground(0, QColor("#C4B5FD"))
            elif isinstance(ev, SolveFinished):
                item.setForeground(
                    0,
                    Palette.DIGIT_FORCED if ev.solution is not None else Palette.DIGIT_CONFLICT,
                )
            else:
                item.setForeground(0, Palette.TEXT_SECONDARY)

            if branch_item is not None:
                if isinstance(ev, Backtracked):
                    branch_item.setText(0, f"{branch_item.text(0)} · Backtracked")
                elif isinstance(ev, SolveFinished):
                    branch_item.setText(0, f"{branch_item.text(0)} · {label}")

            if parent_item is not None:
                parent_item.addChild(item)
            else:
                self._tree.addTopLevelItem(item)
            self._tree_items_by_step[step.index] = item
            if isinstance(ev, (SolveStarted, GuessMade)):
                self._tree_branches[step.branch_id] = item
                item.setExpanded(isinstance(ev, SolveStarted))

        for (_, label), group in inference_groups.items():
            group.setText(0, f"{label} ({group.childCount():,})")

    def _expand_tree_branches(self) -> None:
        for branch in self._tree_branches.values():
            branch.setExpanded(True)

    # ---- Slots & Export Actions ----

    def _on_log_filter_changed(self) -> None:
        self._log_model.set_filter(
            show_all_arcs=self._chk_all_arcs.isChecked(),
            search_query=self._search_edit.text(),
        )
        self._update_log_count()

    def _update_log_count(self) -> None:
        shown = self._log_model.rowCount()
        metrics = self._diagnostics.metrics if self._diagnostics else None
        total = metrics.arcs_checked if metrics else 0
        omitted = metrics.unchanged_arcs_omitted if metrics else 0
        count = f"{shown:,} / {total:,} arcs" if total is not None else f"{shown:,} arcs recorded"
        if omitted:
            count += f" · {omitted:,} unchanged checks omitted"
        self._log_count_lbl.setText(count)

    def _on_log_row_clicked(self, index: QModelIndex) -> None:
        if self._suppress_selection_signal:
            return
        t_idx = self._log_model.timeline_index_for_row(index.row())
        if t_idx is not None:
            self.timeline_index_requested.emit(t_idx)

    def _on_tree_item_clicked(self, item: QTreeWidgetItem, _col: int) -> None:
        if self._suppress_selection_signal:
            return
        t_idx = item.data(0, Qt.ItemDataRole.UserRole)
        if isinstance(t_idx, int):
            self.timeline_index_requested.emit(t_idx)

    def _copy_ac3_log(self) -> None:
        entries = self._log_model.visible_entries()
        if self._diagnostics is None or not entries:
            return
        text = format_ac3_log(
            entries, unchanged_arcs_omitted=self._diagnostics.metrics.unchanged_arcs_omitted
        )
        QGuiApplication.clipboard().setText(text)
        QMessageBox.information(
            self,
            "Copied to Clipboard",
            f"Copied {len(entries):,} formatted AC-3 log entries to the clipboard.",
        )

    def _export_ac3_log(self) -> None:
        if self._diagnostics is None or not self._diagnostics.arc_log:
            QMessageBox.information(self, "No Log Available", "Run an AC-3 solve first to export its log.")
            return
        path, _ = QFileDialog.getSaveFileName(
            self,
            "Export TA Arc-Consistency Log",
            "ac3_step_log.txt",
            "Text Files (*.txt);;All Files (*)",
        )
        if not path:
            return
        full_text = format_ac3_log(
            self._diagnostics.arc_log,
            changed_only=not self._chk_all_arcs.isChecked(),
            unchanged_arcs_omitted=self._diagnostics.metrics.unchanged_arcs_omitted,
        )
        with open(path, "w", encoding="utf-8") as fh:
            fh.write(full_text + "\n")
        QMessageBox.information(self, "Export Complete", f"Saved AC-3 step log to:\n{path}")

    def _export_tree(self) -> None:
        if self._diagnostics is None or not self._diagnostics.events:
            QMessageBox.information(self, "No Tree Available", "Run a solve first to export its search tree.")
            return
        path, _ = QFileDialog.getSaveFileName(
            self,
            "Export Search & Inference Tree",
            "ac3_search_tree.txt",
            "Text Files (*.txt);;All Files (*)",
        )
        if not path:
            return
        tree_text = format_trace_tree(self._diagnostics.events)
        with open(path, "w", encoding="utf-8") as fh:
            fh.write(tree_text + "\n")
        QMessageBox.information(self, "Export Complete", f"Saved search tree to:\n{path}")
