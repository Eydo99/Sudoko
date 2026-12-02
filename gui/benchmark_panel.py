"""Deliverable §3.1 Benchmark Lab comparing Easy, Intermediate, and Hard Sudoku boards."""

from dataclasses import dataclass
from random import Random

from PySide6.QtCore import QAbstractTableModel, QModelIndex, QRectF, Qt, QThread, Signal
from PySide6.QtGui import QColor, QFont, QGuiApplication, QPainter
from PySide6.QtWidgets import (
    QComboBox,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QMessageBox,
    QProgressBar,
    QPushButton,
    QTableView,
    QVBoxLayout,
    QWidget,
)

from model.board import Board
from puzzles.presets import (
    Difficulty,
    generate_puzzle_by_difficulty,
    get_sample_puzzle,
)
from solver.diagnostics import SolverAlgorithm, run_solver_with_diagnostics

from .theme import Palette


@dataclass(frozen=True)
class BenchmarkRow:
    board_name: str
    difficulty: str
    clues: int
    algorithm: str
    solved: bool
    elapsed_ms: float
    arcs_checked: int
    revisions: int
    forced: int
    guesses: int
    backtracks: int
    board: Board


class _BenchmarkWorker(QThread):
    """Background worker executing Easy / Intermediate / Hard solver comparisons."""

    progress = Signal(int, int, str)
    finished_rows = Signal(list)
    failed = Signal(str)

    def __init__(self, source_mode: str, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._source_mode = source_mode

    def run(self) -> None:
        try:
            self._run_benchmarks()
        except Exception as exc:
            self.failed.emit(str(exc))

    def _run_benchmarks(self) -> None:
        rng = Random(42)
        if self._source_mode == "random":
            boards: list[tuple[str, Difficulty, Board]] = [
                ("Random Easy", Difficulty.EASY, generate_puzzle_by_difficulty(Difficulty.EASY, rng)),
                (
                    "Random Intermediate",
                    Difficulty.INTERMEDIATE,
                    generate_puzzle_by_difficulty(Difficulty.INTERMEDIATE, rng),
                ),
                ("Random Hard", Difficulty.HARD, generate_puzzle_by_difficulty(Difficulty.HARD, rng)),
            ]
        else:
            easy = get_sample_puzzle("easy_classic")
            inter = get_sample_puzzle("intermediate_classic")
            pdf_p = get_sample_puzzle("pdf_cover")
            hard = get_sample_puzzle("hard_norvig")
            boards = [
                ("Classic Easy", Difficulty.EASY, easy.to_board()),
                ("PDF Cover Board", Difficulty.INTERMEDIATE, pdf_p.to_board()),
                ("Intermediate Challenge", Difficulty.INTERMEDIATE, inter.to_board()),
                ("Hard Branching", Difficulty.HARD, hard.to_board()),
            ]

        algorithms = [
            SolverAlgorithm.AC3_MAC,
            SolverAlgorithm.PURE_AC3,
            SolverAlgorithm.BACKTRACKING_ONLY,
        ]
        total = len(boards) * len(algorithms)
        done = 0
        rows: list[BenchmarkRow] = []

        for name, diff, board in boards:
            for alg in algorithms:
                if self.isInterruptionRequested():
                    return
                done += 1
                self.progress.emit(done, total, f"Running {alg.value} on {name}...")
                diag = run_solver_with_diagnostics(board, alg, record_all_arcs=True)
                m = diag.metrics
                rows.append(
                    BenchmarkRow(
                        board_name=name,
                        difficulty=diff.value,
                        clues=m.initial_clues,
                        algorithm=alg.value,
                        solved=m.solved,
                        elapsed_ms=m.elapsed_ms,
                        arcs_checked=m.arcs_checked,
                        revisions=m.effective_revisions,
                        forced=m.forced_digits,
                        guesses=m.guesses_made,
                        backtracks=m.backtracks,
                        board=board,
                    )
                )

        self.finished_rows.emit(rows)


class _BenchmarkTableModel(QAbstractTableModel):
    HEADERS = (
        "Board",
        "Difficulty",
        "Clues",
        "Algorithm",
        "Solved?",
        "Time (ms)",
        "Arcs",
        "Revisions",
        "Forced",
        "Guesses",
        "Backtracks",
    )

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._rows: list[BenchmarkRow] = []

    def set_rows(self, rows: list[BenchmarkRow]) -> None:
        self.beginResetModel()
        self._rows = rows
        self.endResetModel()

    @property
    def rows(self) -> list[BenchmarkRow]:
        return self._rows

    def rowCount(self, parent: QModelIndex = QModelIndex()) -> int:
        return 0 if parent.isValid() else len(self._rows)

    def columnCount(self, parent: QModelIndex = QModelIndex()) -> int:
        return 0 if parent.isValid() else len(self.HEADERS)

    def headerData(self, section: int, orientation: Qt.Orientation, role: int = Qt.ItemDataRole.DisplayRole):
        if role == Qt.ItemDataRole.DisplayRole and orientation == Qt.Orientation.Horizontal:
            return self.HEADERS[section]
        return None

    def data(self, index: QModelIndex, role: int = Qt.ItemDataRole.DisplayRole):
        if not index.isValid():
            return None
        r = self._rows[index.row()]
        c = index.column()

        if role == Qt.ItemDataRole.DisplayRole:
            vals = (
                r.board_name,
                r.difficulty,
                str(r.clues),
                r.algorithm,
                "YES" if r.solved else "PARTIAL",
                f"{r.elapsed_ms:.2f}",
                f"{r.arcs_checked:,}",
                f"{r.revisions:,}",
                str(r.forced),
                str(r.guesses),
                str(r.backtracks),
            )
            return vals[c]

        if role == Qt.ItemDataRole.ForegroundRole:
            if c == 4:
                return Palette.DIGIT_FORCED if r.solved else Palette.DIGIT_GUESS
            if c == 5:
                return QColor("#93C5FD")
        return None


class _TimingBarChart(QWidget):
    """Compact custom QPainter horizontal bar chart comparing AC-3+MAC vs Backtracking times."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setMinimumHeight(145)
        self._rows: list[BenchmarkRow] = []

    def set_rows(self, rows: list[BenchmarkRow]) -> None:
        self._rows = [r for r in rows if "Pure AC-3" not in r.algorithm]
        self.update()

    def paintEvent(self, _event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        painter.fillRect(self.rect(), QColor("#0D1426"))

        if not self._rows:
            painter.setPen(Palette.TEXT_MUTED)
            painter.drawText(
                self.rect(),
                Qt.AlignmentFlag.AlignCenter,
                "Click 'Run Easy / Intermediate / Hard Benchmark' to plot solve-time comparisons.",
            )
            return

        max_ms = max((r.elapsed_ms for r in self._rows), default=1.0) or 1.0
        pad_x, pad_y = 12.0, 10.0
        label_w = 205.0
        avail_w = max(60.0, self.width() - label_w - pad_x * 2 - 70.0)
        row_h = min(22.0, max(14.0, (self.height() - pad_y * 2) / max(1, len(self._rows))))

        font = QFont("Segoe UI", 8)
        painter.setFont(font)

        for idx, r in enumerate(self._rows):
            y = pad_y + idx * row_h
            short_alg = "AC-3+MAC" if "AC-3" in r.algorithm else "BT Only"
            lbl = f"{r.board_name} ({short_alg})"
            painter.setPen(Palette.TEXT_SECONDARY)
            painter.drawText(
                QRectF(pad_x, y, label_w - 6, row_h),
                Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft,
                lbl,
            )

            bar_w = max(4.0, (r.elapsed_ms / max_ms) * avail_w)
            bar_rect = QRectF(pad_x + label_w, y + 3, bar_w, max(6.0, row_h - 6))
            color = QColor("#10B981") if "AC-3" in r.algorithm else QColor("#F59E0B")
            painter.fillRect(bar_rect, color)

            painter.setPen(Palette.TEXT_PRIMARY)
            painter.drawText(
                QRectF(bar_rect.right() + 6, y, 68, row_h),
                Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft,
                f"{r.elapsed_ms:.2f} ms",
            )


class BenchmarkPanel(QWidget):
    """Interactive benchmark tab for comparing initial boards and solve times."""

    board_load_requested = Signal(object, str)  # (Board, board_name)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._worker: _BenchmarkWorker | None = None
        self._build_ui()

    def _build_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(8, 8, 8, 8)
        layout.setSpacing(8)

        ctrl = QHBoxLayout()
        self._source_combo = QComboBox()
        self._source_combo.addItem("Curated Easy / PDF / Intermediate / Hard", "presets")
        self._source_combo.addItem("Freshly Generated Random Boards", "random")

        self._btn_run = QPushButton("▶ Run Easy / Intermediate / Hard Benchmark")
        self._btn_run.setObjectName("PrimaryBtn")
        self._btn_run.clicked.connect(self.run_benchmarks)

        self._btn_copy_md = QPushButton("Copy Markdown Table")
        self._btn_copy_md.clicked.connect(self._copy_markdown)

        ctrl.addWidget(self._source_combo, 1)
        ctrl.addWidget(self._btn_run)
        ctrl.addWidget(self._btn_copy_md)
        layout.addLayout(ctrl)

        self._status_lbl = QLabel(
            "Compares Easy, Intermediate, and Hard boards across AC-3+MAC, Pure AC-3, and Backtracking Only."
        )
        self._status_lbl.setObjectName("MutedLabel")
        layout.addWidget(self._status_lbl)

        self._progress = QProgressBar()
        self._progress.setVisible(False)
        self._progress.setMaximumHeight(10)
        layout.addWidget(self._progress)

        self._model = _BenchmarkTableModel(self)
        self._table = QTableView()
        self._table.setModel(self._model)
        self._table.setAlternatingRowColors(True)
        self._table.setSelectionBehavior(QTableView.SelectionBehavior.SelectRows)
        self._table.verticalHeader().setVisible(False)
        self._table.verticalHeader().setDefaultSectionSize(25)
        self._table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)
        self._table.horizontalHeader().setStretchLastSection(True)
        self._table.doubleClicked.connect(self._on_row_double_clicked)
        layout.addWidget(self._table, 1)

        self._chart = _TimingBarChart(self)
        layout.addWidget(self._chart)

    def run_benchmarks(self) -> None:
        if self._worker is not None:
            return
        self._btn_run.setEnabled(False)
        self._progress.setVisible(True)
        self._progress.setValue(0)

        mode = self._source_combo.currentData()
        self._worker = _BenchmarkWorker(mode, self)
        self._worker.progress.connect(self._on_progress)
        self._worker.finished_rows.connect(self._on_finished)
        self._worker.failed.connect(self._on_failed)
        self._worker.finished.connect(self._release_worker)
        self._worker.start()

    def stop_benchmarks(self) -> None:
        if self._worker is not None:
            self._worker.requestInterruption()
            self._worker.wait()

    def _on_progress(self, done: int, total: int, msg: str) -> None:
        self._progress.setMaximum(total)
        self._progress.setValue(done)
        self._status_lbl.setText(msg)

    def _on_finished(self, rows: list[BenchmarkRow]) -> None:
        self._model.set_rows(rows)
        self._chart.set_rows(rows)
        self._status_lbl.setText(
            f"Completed {len(rows)} solver runs. Double-click any row to load that board onto the 9x9 canvas."
        )

    def _on_failed(self, message: str) -> None:
        self._status_lbl.setText(f"Benchmark failed. {message}")

    def _release_worker(self) -> None:
        if self._worker is not None:
            self._worker.deleteLater()
            self._worker = None
        self._btn_run.setEnabled(True)
        self._progress.setVisible(False)

    def _on_row_double_clicked(self, index: QModelIndex) -> None:
        rows = self._model.rows
        if 0 <= index.row() < len(rows):
            r = rows[index.row()]
            self.board_load_requested.emit(r.board, r.board_name)

    def _copy_markdown(self) -> None:
        rows = self._model.rows
        if not rows:
            QMessageBox.information(self, "No Results Yet", "Run the benchmark first to copy its Markdown table.")
            return
        lines = [
            "| Board | Difficulty | Clues | Algorithm | Solved | Time (ms) | Arcs Checked | Revisions | Forced | Guesses | Backtracks |",
            "| :--- | :--- | ---: | :--- | :---: | ---: | ---: | ---: | ---: | ---: | ---: |",
        ]
        for r in rows:
            lines.append(
                f"| {r.board_name} | {r.difficulty} | {r.clues} | {r.algorithm} | "
                f"{'Yes' if r.solved else 'Partial'} | {r.elapsed_ms:.2f} | {r.arcs_checked:,} | "
                f"{r.revisions:,} | {r.forced} | {r.guesses} | {r.backtracks} |"
            )
        QGuiApplication.clipboard().setText("\n".join(lines))
        QMessageBox.information(self, "Copied", "Copied Markdown comparison table to clipboard.")
