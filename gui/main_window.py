"""Main PySide6 Studio Window integrating Mode 1, Mode 2, Mode 3 (Bonus), Playback, and TA Logs."""

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import (
    QButtonGroup,
    QCheckBox,
    QComboBox,
    QFileDialog,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QMainWindow,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QSpinBox,
    QSplitter,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from game.session import GameMode, GameSession, MoveOutcome
from model.board import Board
from model.constraints import Cell, has_conflicts
from puzzles.generator import generate_puzzle
from puzzles.presets import (
    SAMPLE_PUZZLES,
    Difficulty,
    format_board_text,
    generate_puzzle_by_difficulty,
    parse_board_text,
)
from puzzles.validation import PuzzleStatus
from solver.diagnostics import (
    SolveDiagnostics,
    SolverAlgorithm,
    TimelineStep,
    run_solver_with_diagnostics,
)
from solver.trace import ContradictionFound
from solver.trace_view import cell_label

from .benchmark_panel import BenchmarkPanel
from .board_widget import SudokuBoardWidget
from .inspector_panel import InspectorPanel
from .playback_bar import PlaybackBar
from .theme import APP_STYLESHEET


class MainWindow(QMainWindow):
    """Unified Sudoku CSP & Arc-Consistency Studio Window."""

    def __init__(self) -> None:
        super().__init__()
        self.setWindowTitle("Sudoku CSP & Arc-Consistency Studio — Assignment 2 Part B")
        self.resize(1420, 880)
        self.setStyleSheet(APP_STYLESHEET)

        # Core state
        default_board = SAMPLE_PUZZLES[0].to_board()
        self.session = GameSession(default_board, mode=GameMode.AI_SOLVER)
        self.diagnostics: SolveDiagnostics | None = None
        self._in_playback: bool = False
        self._elapsed_play_seconds: int = 0

        self._play_timer = QTimer(self)
        self._play_timer.setInterval(1000)
        self._play_timer.timeout.connect(self._tick_game_clock)

        self._build_ui()
        self._refresh_board_from_session()
        self._update_metrics_bar_idle()

    # =========================================================================
    # UI Layout Construction
    # =========================================================================

    def _build_ui(self) -> None:
        central = QWidget()
        self.setCentralWidget(central)
        root = QVBoxLayout(central)
        root.setContentsMargins(12, 10, 12, 10)
        root.setSpacing(10)

        root.addWidget(self._build_header_card())

        splitter = QSplitter(Qt.Orientation.Horizontal)
        splitter.setChildrenCollapsible(False)

        # Left column: Mode Switcher + Mode-specific Controls
        left_panel = self._build_left_deck()
        left_panel.setMinimumWidth(340)
        left_panel.setMaximumWidth(385)
        splitter.addWidget(left_panel)

        # Center column: 9x9 Sudoku Canvas + Debugger Playback Bar
        center_widget = QWidget()
        center_layout = QVBoxLayout(center_widget)
        center_layout.setContentsMargins(0, 0, 0, 0)
        center_layout.setSpacing(10)

        board_card = QFrame()
        board_card.setObjectName("Card")
        board_card_layout = QVBoxLayout(board_card)
        board_card_layout.setContentsMargins(12, 10, 12, 10)
        board_card_layout.setSpacing(6)

        legend_row = QHBoxLayout()
        legend_lbl = QLabel(
            "Legend:  <span style='color:#F1F5F9;font-weight:700;'>■ Given</span>   "
            "<span style='color:#34D399;font-weight:700;'>■ AC-3 Forced</span>   "
            "<span style='color:#FBBF24;font-weight:700;'>■ BT Guess</span>   "
            "<span style='color:#38BDF8;font-weight:700;'>■ User</span>   "
            "<span style='color:#FB7185;font-weight:700;'>■ Conflict / ∅</span>"
        )
        legend_lbl.setTextFormat(Qt.TextFormat.RichText)
        legend_lbl.setStyleSheet("font-size: 11.5px; background: transparent;")
        legend_row.addWidget(legend_lbl)
        legend_row.addStretch()
        board_card_layout.addLayout(legend_row)

        self.board_widget = SudokuBoardWidget()
        self.board_widget.interactive_editable = False
        self.board_widget.cell_selected.connect(self._on_cell_selected)
        self.board_widget.digit_entered.connect(self._on_board_digit_entered)
        self.board_widget.note_toggled.connect(self._on_board_note_toggled)
        self.board_widget.pencil_toggle_requested.connect(self._toggle_pencil_from_board)
        board_card_layout.addWidget(self.board_widget, 1)

        self._btn_cell_hints = QPushButton("Hide Cell Hints")
        self._btn_cell_hints.setCheckable(True)
        self._btn_cell_hints.setChecked(True)
        self._btn_cell_hints.setToolTip("Show or hide the small candidate numbers and pencil notes in blank cells.")
        self._btn_cell_hints.toggled.connect(self._set_cell_hints_visible)
        board_card_layout.addWidget(self._btn_cell_hints, 0, Qt.AlignmentFlag.AlignRight)

        center_layout.addWidget(board_card, 1)

        self.playback_bar = PlaybackBar()
        self.playback_bar.step_changed.connect(self._on_playback_step_changed)
        center_layout.addWidget(self.playback_bar)

        splitter.addWidget(center_widget)

        # Right column: TA AC-3 Log + Search Tree + Cell Inspector + Benchmark Lab
        self.inspector = InspectorPanel()
        self.inspector.timeline_index_requested.connect(self.playback_bar.jump_to_timeline_index)

        self.benchmark_panel = BenchmarkPanel()
        self.benchmark_panel.board_load_requested.connect(self._on_benchmark_board_loaded)
        self._bench_tab_index = self.inspector.add_custom_tab(
            self.benchmark_panel, "Benchmark Lab"
        )

        splitter.addWidget(self.inspector)
        splitter.setStretchFactor(0, 0)
        splitter.setStretchFactor(1, 5)
        splitter.setStretchFactor(2, 6)
        splitter.setSizes([335, 520, 560])

        root.addWidget(splitter, 1)

    def closeEvent(self, event) -> None:
        self.benchmark_panel.stop_benchmarks()
        super().closeEvent(event)

    def _build_header_card(self) -> QFrame:
        header = QFrame()
        header.setObjectName("HeaderCard")
        layout = QHBoxLayout(header)
        layout.setContentsMargins(14, 10, 14, 10)
        layout.setSpacing(12)

        title_col = QVBoxLayout()
        title_col.setSpacing(2)
        title = QLabel("Sudoku CSP & Arc-Consistency Studio")
        title.setObjectName("AppTitle")
        sub = QLabel("AC-3 Propagation • MRV/LCV Backtracking • Live Domain Rays • Interactive Bonus")
        sub.setObjectName("AppSubtitle")
        title_col.addWidget(title)
        title_col.addWidget(sub)
        layout.addLayout(title_col)

        layout.addStretch()

        # KPI Metric Chips
        self._metric_labels: dict[str, QLabel] = {}
        metrics_spec = [
            ("clues", "Clues", "38"),
            ("arcs", "Arcs Checked", "—"),
            ("revisions", "Revisions", "—"),
            ("forced", "AC-3 Forced", "—"),
            ("guesses", "Guesses", "—"),
            ("backtracks", "Backtracks", "—"),
            ("time", "Solve Time", "—"),
        ]
        for key, caption, initial in metrics_spec:
            chip = QFrame()
            chip.setObjectName("MetricChip")
            c_lay = QVBoxLayout(chip)
            c_lay.setContentsMargins(9, 4, 9, 4)
            c_lay.setSpacing(1)
            cap = QLabel(caption)
            cap.setStyleSheet("color: #94A3B8; font-size: 10px; font-weight: 600; background: transparent;")
            val = QLabel(initial)
            val.setStyleSheet("color: #F8FAFC; font-size: 13px; font-weight: 800; background: transparent;")
            c_lay.addWidget(cap, 0, Qt.AlignmentFlag.AlignCenter)
            c_lay.addWidget(val, 0, Qt.AlignmentFlag.AlignCenter)
            self._metric_labels[key] = val
            layout.addWidget(chip)

        # Visual Toggles
        toggles_col = QVBoxLayout()
        toggles_col.setSpacing(3)
        self._chk_domains = QCheckBox("Live {1..9} Domains")
        self._chk_domains.setChecked(True)
        self._chk_domains.toggled.connect(self._on_visual_toggles_changed)

        self._chk_rays = QCheckBox("Directed Arc Rays")
        self._chk_rays.setChecked(True)
        self._chk_rays.toggled.connect(self._on_visual_toggles_changed)

        toggles_col.addWidget(self._chk_domains)
        toggles_col.addWidget(self._chk_rays)
        layout.addLayout(toggles_col)

        return header

    def _build_left_deck(self) -> QFrame:
        deck = QFrame()
        deck.setObjectName("Card")
        layout = QVBoxLayout(deck)
        layout.setContentsMargins(12, 12, 12, 12)
        layout.setSpacing(10)

        lbl = QLabel("GAME & LAB MODES")
        lbl.setObjectName("SectionTitle")
        layout.addWidget(lbl)

        # 2x2 Mode Selector Grid
        mode_grid = QGridLayout()
        mode_grid.setSpacing(6)
        self._mode_group = QButtonGroup(self)
        self._mode_group.setExclusive(True)

        mode_specs = [
            (0, "1. AI Solver"),
            (1, "2. Custom Board"),
            (2, "3. Play (Bonus)"),
            (3, "4. Benchmarks"),
        ]
        for idx, text in mode_specs:
            btn = QPushButton(text)
            btn.setObjectName("ModeTab")
            btn.setCheckable(True)
            if idx == 0:
                btn.setChecked(True)
            self._mode_group.addButton(btn, idx)
            mode_grid.addWidget(btn, idx // 2, idx % 2)

        self._mode_group.idClicked.connect(self._on_mode_switched)
        layout.addLayout(mode_grid)

        self._mode_stack = QStackedWidget()
        self._mode_stack.addWidget(self._build_mode1_panel())
        self._mode_stack.addWidget(self._build_mode2_panel())
        self._mode_stack.addWidget(self._build_mode3_panel())
        self._mode_stack.addWidget(self._build_mode4_panel())
        layout.addWidget(self._mode_stack, 1)

        # Persistent Status Banner at bottom of Left Deck
        self._status_banner = QLabel("Ready — Assignment PDF Cover Puzzle loaded.")
        self._status_banner.setWordWrap(True)
        self._set_status_banner("Ready — Assignment PDF Cover Puzzle loaded.", kind="info")
        layout.addWidget(self._status_banner)

        return deck

    # ---- Mode 1: AI Solver Arena ----

    def _build_mode1_panel(self) -> QWidget:
        page = QWidget()
        lay = QVBoxLayout(page)
        lay.setContentsMargins(0, 4, 0, 0)
        lay.setSpacing(9)

        t1 = QLabel("1. Curated Puzzle Presets")
        t1.setObjectName("SectionTitle")
        lay.addWidget(t1)

        self._preset_combo = QComboBox()
        for sample in SAMPLE_PUZZLES:
            self._preset_combo.addItem(f"{sample.name} ({sample.difficulty.value})", sample.key)
        self._preset_combo.currentIndexChanged.connect(self._on_preset_changed)
        lay.addWidget(self._preset_combo)

        self._preset_desc = QLabel(SAMPLE_PUZZLES[0].description)
        self._preset_desc.setWordWrap(True)
        self._preset_desc.setObjectName("MutedLabel")
        lay.addWidget(self._preset_desc)

        btn_load_preset = QPushButton("Load Selected Preset")
        btn_load_preset.clicked.connect(self._load_selected_preset)
        lay.addWidget(btn_load_preset)

        t2 = QLabel("2. Random Generator (Backtracking)")
        t2.setObjectName("SectionTitle")
        lay.addWidget(t2)

        gen_row = QHBoxLayout()
        self._diff_combo = QComboBox()
        for d in Difficulty:
            self._diff_combo.addItem(f"{d.value} (~{d.clue_count} clues)", d)
        self._clue_spin = QSpinBox()
        self._clue_spin.setRange(0, 81)
        self._clue_spin.setValue(Difficulty.EASY.clue_count)
        self._clue_spin.setSuffix(" clues")
        self._clue_spin.setToolTip("Exact clue count, from 0 to 81. A puzzle may have multiple solutions.")
        gen_row.addWidget(self._diff_combo, 1)
        gen_row.addWidget(self._clue_spin)
        lay.addLayout(gen_row)

        gen_btns = QHBoxLayout()
        btn_gen_diff = QPushButton("🎲 Generate by Tier")
        btn_gen_diff.clicked.connect(self._generate_by_difficulty)
        btn_gen_clues = QPushButton("Generate Exact Clues")
        btn_gen_clues.clicked.connect(self._generate_by_clue_count)
        gen_btns.addWidget(btn_gen_diff)
        gen_btns.addWidget(btn_gen_clues)
        lay.addLayout(gen_btns)

        t3 = QLabel("3. CSP Solver Execution")
        t3.setObjectName("SectionTitle")
        lay.addWidget(t3)

        self._alg_combo = QComboBox()
        for alg in SolverAlgorithm:
            self._alg_combo.addItem(alg.value, alg)
        lay.addWidget(self._alg_combo)

        btn_solve_play = QPushButton("▶ Solve && Play AC-3 Steps")
        btn_solve_play.setObjectName("PrimaryBtn")
        btn_solve_play.clicked.connect(lambda: self.run_ai_solver(auto_play=True))
        lay.addWidget(btn_solve_play)

        solve_row = QHBoxLayout()
        btn_solve_instant = QPushButton("⚡ Instant Solve")
        btn_solve_instant.setObjectName("SuccessBtn")
        btn_solve_instant.clicked.connect(lambda: self.run_ai_solver(auto_play=False, jump_end=True))

        btn_reset = QPushButton("↺ Reset Board")
        btn_reset.clicked.connect(self._reset_to_initial_givens)
        solve_row.addWidget(btn_solve_instant)
        solve_row.addWidget(btn_reset)
        lay.addLayout(solve_row)

        lay.addStretch()
        return page

    # ---- Mode 2: Custom Board Input & Backtracking Validator ----

    def _build_mode2_panel(self) -> QWidget:
        page = QWidget()
        lay = QVBoxLayout(page)
        lay.setContentsMargins(0, 4, 0, 0)
        lay.setSpacing(8)

        info = QLabel(
            "Click any cell on the 9×9 grid and type 1–9 (0/Backspace to erase), "
            "or paste an 81-char / 9-line board below:"
        )
        info.setWordWrap(True)
        info.setObjectName("MutedLabel")
        lay.addWidget(info)

        self._custom_text = QPlainTextEdit()
        self._custom_text.setPlaceholderText(
            "Paste 9 rows or 81 digits (use 0 or . for empty cells)..."
        )
        self._custom_text.setMaximumHeight(135)
        self._custom_text.setStyleSheet("font-family: 'Consolas', monospace; font-size: 12px;")
        lay.addWidget(self._custom_text)

        io_row1 = QHBoxLayout()
        btn_apply_text = QPushButton("Apply Text → Grid")
        btn_apply_text.clicked.connect(self._apply_custom_text_to_board)
        btn_sync_text = QPushButton("Grid → Text")
        btn_sync_text.clicked.connect(self._sync_board_to_custom_text)
        io_row1.addWidget(btn_apply_text)
        io_row1.addWidget(btn_sync_text)
        lay.addLayout(io_row1)

        io_row2 = QHBoxLayout()
        btn_import = QPushButton("📂 Load File")
        btn_import.clicked.connect(self._import_board_file)
        btn_export = QPushButton("💾 Save File")
        btn_export.clicked.connect(self._export_board_file)
        btn_clear = QPushButton("Clear All")
        btn_clear.setObjectName("DangerBtn")
        btn_clear.clicked.connect(self._clear_custom_board)
        io_row2.addWidget(btn_import)
        io_row2.addWidget(btn_export)
        io_row2.addWidget(btn_clear)
        lay.addLayout(io_row2)

        btn_validate = QPushButton("✓ Validate Input via Backtracking")
        btn_validate.clicked.connect(self._validate_custom_board)
        lay.addWidget(btn_validate)

        btn_solve_custom = QPushButton("▶ Validate && Solve with AC-3 Agent")
        btn_solve_custom.setObjectName("PrimaryBtn")
        btn_solve_custom.clicked.connect(self._solve_custom_board)
        lay.addWidget(btn_solve_custom)

        self._btn_edit_custom = QPushButton("Return to Editing")
        self._btn_edit_custom.setEnabled(False)
        self._btn_edit_custom.clicked.connect(self._return_to_custom_editing)
        lay.addWidget(self._btn_edit_custom)

        btn_play_custom = QPushButton("🎮 Lock Givens && Play Interactively")
        btn_play_custom.setObjectName("SuccessBtn")
        btn_play_custom.clicked.connect(self._play_custom_board_interactively)
        lay.addWidget(btn_play_custom)

        lay.addStretch()
        return page

    # ---- Mode 3: Interactive Play (Bonus §3.2) ----

    def _build_mode3_panel(self) -> QWidget:
        page = QWidget()
        lay = QVBoxLayout(page)
        lay.setContentsMargins(0, 4, 0, 0)
        lay.setSpacing(8)

        # Live Clock & Mistakes strip
        stats_row = QHBoxLayout()
        self._lbl_clock = QLabel("⏱ 00:00")
        self._lbl_clock.setStyleSheet("font-size: 14px; font-weight: 800; color: #38BDF8;")
        self._lbl_mistakes = QLabel("❌ Mistakes: 0")
        self._lbl_mistakes.setStyleSheet("font-size: 13px; font-weight: 700; color: #FB7185;")
        self._lbl_hints = QLabel("💡 Hints: 0")
        self._lbl_hints.setStyleSheet("font-size: 13px; font-weight: 700; color: #FBBF24;")
        stats_row.addWidget(self._lbl_clock)
        stats_row.addStretch()
        stats_row.addWidget(self._lbl_mistakes)
        stats_row.addStretch()
        stats_row.addWidget(self._lbl_hints)
        lay.addLayout(stats_row)

        self._chk_strict_bonus = QCheckBox("Verify Solvability && Constraints per Number")
        self._chk_strict_bonus.setChecked(True)
        self._chk_strict_bonus.toggled.connect(self._on_strict_check_toggled)
        lay.addWidget(self._chk_strict_bonus)

        notes_row = QHBoxLayout()
        self._btn_pencil = QPushButton("✏ Pencil Notes: OFF (N)")
        self._btn_pencil.setCheckable(True)
        self._btn_pencil.toggled.connect(self._on_pencil_toggled)

        btn_auto_notes = QPushButton("Auto AC-3 Notes")
        btn_auto_notes.setToolTip("Fill blank cells with AC-3 pruned candidate domains")
        btn_auto_notes.clicked.connect(self._auto_fill_notes)
        notes_row.addWidget(self._btn_pencil, 1)
        notes_row.addWidget(btn_auto_notes)
        lay.addLayout(notes_row)

        # 3x3 On-screen Numpad + Erase
        pad_grid = QGridLayout()
        pad_grid.setSpacing(5)
        for d in range(1, 10):
            b = QPushButton(str(d))
            b.setObjectName("NumpadBtn")
            b.clicked.connect(lambda _checked=False, digit=d: self._handle_player_digit(digit))
            pad_grid.addWidget(b, (d - 1) // 3, (d - 1) % 3)
        lay.addLayout(pad_grid)

        erase_undo_row = QHBoxLayout()
        btn_erase = QPushButton("⌫ Erase")
        btn_erase.clicked.connect(lambda: self._handle_player_digit(0))
        btn_undo = QPushButton("↶ Undo")
        btn_undo.clicked.connect(self._undo_move)
        btn_redo = QPushButton("↷ Redo")
        btn_redo.clicked.connect(self._redo_move)
        erase_undo_row.addWidget(btn_erase)
        erase_undo_row.addWidget(btn_undo)
        erase_undo_row.addWidget(btn_redo)
        lay.addLayout(erase_undo_row)

        btn_hint = QPushButton("💡 Smart AC-3 Hint (Explain && Place)")
        btn_hint.setObjectName("PrimaryBtn")
        btn_hint.clicked.connect(self._apply_smart_hint)
        lay.addWidget(btn_hint)

        btn_ai_takeover = QPushButton("🤖 Let AI Finish From Current Board")
        btn_ai_takeover.setObjectName("SuccessBtn")
        btn_ai_takeover.clicked.connect(self._ai_finish_interactive_board)
        lay.addWidget(btn_ai_takeover)

        btn_new_game = QPushButton("🎲 New Interactive Puzzle")
        btn_new_game.clicked.connect(self._new_interactive_puzzle)
        lay.addWidget(btn_new_game)

        lay.addStretch()
        return page

    # ---- Mode 4: Benchmark Shortcut Deck ----

    def _build_mode4_panel(self) -> QWidget:
        page = QWidget()
        lay = QVBoxLayout(page)
        lay.setContentsMargins(0, 8, 0, 0)
        lay.setSpacing(10)

        lbl = QLabel(
            "Deliverable §3.1 Benchmark Lab is open in the right-hand dock!\n\n"
            "• Compares Easy, Intermediate, and Hard initial boards.\n"
            "• Measures solve time (ms), arcs checked, domain revisions, forced digits, "
            "guesses, and backtracks across AC-3 + MAC, Pure AC-3, and Backtracking Only.\n"
            "• Double-click any benchmark row to load that board onto the 9×9 canvas."
        )
        lbl.setWordWrap(True)
        lbl.setObjectName("MutedLabel")
        lay.addWidget(lbl)

        btn_run_bench = QPushButton("▶ Run Full Benchmark Suite Now")
        btn_run_bench.setObjectName("PrimaryBtn")
        btn_run_bench.clicked.connect(lambda: self.benchmark_panel.run_benchmarks())
        lay.addWidget(btn_run_bench)

        lay.addStretch()
        return page

    # =========================================================================
    # Mode & Board Coordination
    # =========================================================================

    def _on_mode_switched(self, mode_idx: int) -> None:
        self._mode_stack.setCurrentIndex(mode_idx)
        self.playback_bar.pause()

        if mode_idx == 0:
            self.session.mode = GameMode.AI_SOLVER
            self._play_timer.stop()
            self.board_widget.interactive_editable = False
            self._btn_pencil.setChecked(False)
            self._chk_domains.setChecked(True)
            if not self._in_playback:
                self._refresh_board_from_session()
            self.inspector.select_tab(0)
            self._set_status_banner("Mode 1 (AI Solver): Load or generate a puzzle and run AC-3.", "info")

        elif mode_idx == 1:
            self._exit_playback_to_session()
            self.session.mode = GameMode.CUSTOM_INPUT
            self._play_timer.stop()
            # Unlock cells so user can freely edit custom input representation
            self.session.load_puzzle(self.session.board, lock_givens=False)
            self.board_widget.interactive_editable = True
            self._btn_pencil.setChecked(False)
            self._sync_board_to_custom_text()
            self._refresh_board_from_session()
            self._set_status_banner("Mode 2 (Custom Input): Edit cells or paste a board, then validate/solve.", "info")

        elif mode_idx == 2:
            self._exit_playback_to_session()
            self.session.mode = GameMode.INTERACTIVE_PLAY
            # Ensure givens are locked; if board is empty or solved, load initial board
            current = self.session.initial_board
            if all(all(v == 0 for v in row) for row in current):
                current = SAMPLE_PUZZLES[0].to_board()
            self.session.load_puzzle(current, lock_givens=True)
            self.board_widget.interactive_editable = True
            # In interactive play, hide solver domains by default so player pencil notes shine!
            self._chk_domains.setChecked(False)
            self._elapsed_play_seconds = 0
            self._update_interactive_counters()
            self._play_timer.start()
            self._refresh_board_from_session()
            self._set_status_banner(
                "Mode 3 (Interactive Bonus): Click any empty cell and type 1–9! Every move is verified.",
                "ok",
            )

        elif mode_idx == 3:
            self._play_timer.stop()
            self.inspector.select_tab(self._bench_tab_index)
            self._set_status_banner("Benchmark Lab: Run Easy / Intermediate / Hard timing comparisons.", "info")

    def _exit_playback_to_session(self) -> None:
        if self._in_playback:
            self._in_playback = False
            self.playback_bar.clear_timeline()
            self.inspector.clear_diagnostics()
            self.diagnostics = None
            self._btn_edit_custom.setEnabled(False)
            self._update_metrics_bar_idle()

    def _refresh_board_from_session(self) -> None:
        notes_map = {
            (r, c): self.session.cell_notes((r, c))
            for r in range(9)
            for c in range(9)
        }
        conflicts = self.session.all_conflicting_cells()
        unsolvable = self.session.unsolvable_user_cells()
        self.board_widget.set_session_state(
            self.session.board,
            self.session.givens,
            notes=notes_map,
            conflicts=conflicts,
            unsolvable_cells=unsolvable,
        )
        self._refresh_cell_inspector()
        clues = sum(v != 0 for row in self.session.board for v in row)
        self._metric_labels["clues"].setText(str(clues))

    def _refresh_cell_inspector(self) -> None:
        cell = self.board_widget.selected_cell
        self.inspector.update_cell_inspector(
            cell,
            self.board_widget._board,
            self.board_widget.current_cell_domain(cell),
            self.board_widget.current_cell_origin(cell),
        )

    # =========================================================================
    # Solver & Playback Handlers
    # =========================================================================

    def run_ai_solver(
        self, *, auto_play: bool = True, jump_end: bool = False, algorithm: SolverAlgorithm | None = None
    ) -> None:
        board_to_solve = (
            self.session.initial_board
            if self.session.mode is GameMode.AI_SOLVER and self.session.givens
            else self.session.board
        )

        alg = algorithm if algorithm is not None else self._alg_combo.currentData()
        if alg is SolverAlgorithm.BACKTRACKING_ONLY and has_conflicts(board_to_solve):
            self._exit_playback_to_session()
            self._refresh_board_from_session()
            self._set_status_banner("Backtracking requires a board without conflicting givens.", "error")
            return

        self.diagnostics = run_solver_with_diagnostics(board_to_solve, alg, record_all_arcs=True)
        self._in_playback = True
        self._btn_edit_custom.setEnabled(self.session.mode is GameMode.CUSTOM_INPUT)

        self._chk_domains.setChecked(True)
        self.inspector.set_diagnostics(self.diagnostics)
        self.inspector.select_tab(0)
        self._update_metrics_from_diagnostics(self.diagnostics)

        self.playback_bar.set_timeline(self.diagnostics.timeline, auto_play=auto_play)
        if jump_end:
            self.playback_bar.jump_to_end()

        m = self.diagnostics.metrics
        if m.solved:
            self._set_status_banner(
                f"Solved via {alg.value} in {m.elapsed_ms:.2f} ms "
                f"({m.arcs_checked:,} arcs checked, {m.effective_revisions:,} revisions, "
                f"{m.forced_digits} forced, {m.guesses_made} guesses).",
                "ok",
            )
        else:
            self._set_status_banner(
                f"{alg.value} finished without full completion "
                f"(filled {m.filled_cells}/81 cells; {m.arcs_checked:,} arcs checked).",
                "warn",
            )

    def _on_playback_step_changed(self, step: TimelineStep) -> None:
        self._in_playback = True
        arc_changed = bool(step.arc_entry.changed) if step.arc_entry is not None else (step.kind == "arc_revised")
        contradiction_cell = (
            step.focus_cell if isinstance(step.trace_event, ContradictionFound) else None
        )
        self.board_widget.set_playback_frame(
            step.board,
            step.domains,
            step.origins,
            active_arc=step.active_arc,
            arc_changed=arc_changed,
            added_arcs=step.added_arcs,
            focus_cell=step.focus_cell,
            contradiction_cell=contradiction_cell,
        )
        self.inspector.highlight_timeline_step(step)
        self._refresh_cell_inspector()

    def _update_metrics_bar_idle(self) -> None:
        clues = sum(v != 0 for row in self.session.board for v in row)
        self._metric_labels["clues"].setText(str(clues))
        for k in ("arcs", "revisions", "forced", "guesses", "backtracks", "time"):
            self._metric_labels[k].setText("—")

    def _update_metrics_from_diagnostics(self, diag: SolveDiagnostics) -> None:
        m = diag.metrics
        self._metric_labels["clues"].setText(str(m.initial_clues))
        self._metric_labels["arcs"].setText(f"{m.arcs_checked:,}")
        self._metric_labels["revisions"].setText(f"{m.effective_revisions:,}")
        self._metric_labels["forced"].setText(str(m.forced_digits))
        self._metric_labels["guesses"].setText(str(m.guesses_made))
        self._metric_labels["backtracks"].setText(str(m.backtracks))
        self._metric_labels["time"].setText(f"{m.elapsed_ms:.2f} ms")

    # =========================================================================
    # Mode 1 Actions
    # =========================================================================

    def _on_preset_changed(self) -> None:
        key = self._preset_combo.currentData()
        for sample in SAMPLE_PUZZLES:
            if sample.key == key:
                self._preset_desc.setText(sample.description)
                break

    def _load_selected_preset(self) -> None:
        key = self._preset_combo.currentData()
        for sample in SAMPLE_PUZZLES:
            if sample.key == key:
                self._load_new_board(sample.to_board(), f"Loaded preset: {sample.name}")
                break

    def _generate_by_difficulty(self) -> None:
        diff: Difficulty = self._diff_combo.currentData()
        puzzle = generate_puzzle_by_difficulty(diff)
        self._load_new_board(
            puzzle,
            f"Generated random solvable {diff.value} puzzle via Backtracking.",
        )

    def _generate_by_clue_count(self) -> None:
        clues = self._clue_spin.value()
        puzzle = generate_puzzle(clues)
        self._load_new_board(
            puzzle,
            f"Generated random solvable puzzle with {clues} clues via Backtracking.",
        )

    def _reset_to_initial_givens(self) -> None:
        self._exit_playback_to_session()
        self.inspector.clear_diagnostics()
        self.session.reset_to_givens()
        self._refresh_board_from_session()
        self._update_metrics_bar_idle()
        self._set_status_banner("Reset board to initial puzzle givens.", "info")

    def _load_new_board(self, board: Board, message: str) -> None:
        self._exit_playback_to_session()
        self.inspector.clear_diagnostics()
        lock = self.session.mode is not GameMode.CUSTOM_INPUT
        self.session.load_puzzle(board, lock_givens=lock)
        self._refresh_board_from_session()
        self._update_metrics_bar_idle()
        self._set_status_banner(message, "info")

    # =========================================================================
    # Mode 2 (Custom Input) Actions
    # =========================================================================

    def _apply_custom_text_to_board(self) -> None:
        try:
            board = parse_board_text(self._custom_text.toPlainText())
        except ValueError as exc:
            self._set_status_banner(str(exc), "error")
            QMessageBox.warning(self, "Invalid Board Input", str(exc))
            return

        self._exit_playback_to_session()
        self.session.load_puzzle(board, lock_givens=False)
        self._validate_custom_board()

    def _sync_board_to_custom_text(self) -> None:
        self._custom_text.setPlainText(format_board_text(self.session.board, pretty=True))

    def _import_board_file(self) -> None:
        path, _ = QFileDialog.getOpenFileName(
            self,
            "Import Sudoku Board",
            "",
            "Board Files (*.txt *.json *.sdk);;All Files (*)",
        )
        if not path:
            return
        try:
            with open(path, encoding="utf-8") as fh:
                raw = fh.read()
            board = parse_board_text(raw)
        except Exception as exc:
            QMessageBox.warning(self, "Import Failed", str(exc))
            return

        self._exit_playback_to_session()
        self.session.load_puzzle(board, lock_givens=False)
        self._sync_board_to_custom_text()
        self._validate_custom_board()

    def _export_board_file(self) -> None:
        path, _ = QFileDialog.getSaveFileName(
            self,
            "Save Sudoku Board",
            "custom_board.txt",
            "Text Files (*.txt);;All Files (*)",
        )
        if not path:
            return
        with open(path, "w", encoding="utf-8") as fh:
            fh.write(format_board_text(self.session.board) + "\n")
        self._set_status_banner(f"Saved custom board to {path}.", "ok")

    def _clear_custom_board(self) -> None:
        self._exit_playback_to_session()
        self.inspector.clear_diagnostics()
        self.session.clear_all()
        self._sync_board_to_custom_text()
        self._refresh_board_from_session()
        self._update_metrics_bar_idle()
        self._set_status_banner("Cleared custom board to 81 blank cells.", "info")

    def _validate_custom_board(self) -> PuzzleStatus:
        status = self.session.validate_current_board()
        self._refresh_board_from_session()
        if status is PuzzleStatus.SOLVABLE:
            self._set_status_banner(
                "Backtracking Validation: SOLVABLE! Board satisfies Sudoku rules and has a valid completion.",
                "ok",
            )
        elif status is PuzzleStatus.CONFLICTING_GIVENS:
            self._set_status_banner(
                "Validation Failed: CONFLICTING GIVENS! Highlighted cells repeat a digit in a row, col, or box.",
                "error",
            )
        elif status is PuzzleStatus.UNSOLVABLE:
            self._set_status_banner(
                "Backtracking Validation: UNSOLVABLE! No direct peer duplicates, but zero valid completions exist.",
                "error",
            )
        else:
            self._set_status_banner("Validation Failed: Invalid board structure.", "error")
        return status

    def _solve_custom_board(self) -> None:
        status = self._validate_custom_board()
        if status is not PuzzleStatus.SOLVABLE:
            # Even if unsolvable/conflicting, let AC-3 demonstrate contradiction if user wants!
            reply = QMessageBox.question(
                self,
                "Unsolvable / Conflicting Board",
                f"Backtracking reports {status.name}.\nRun AC-3 anyway to visualize the contradiction?",
            )
            if reply != QMessageBox.StandardButton.Yes:
                return
            self.run_ai_solver(auto_play=True, algorithm=SolverAlgorithm.PURE_AC3)
            return

        self.run_ai_solver(auto_play=True)

    def _return_to_custom_editing(self) -> None:
        self._exit_playback_to_session()
        self._refresh_board_from_session()
        self._set_status_banner("Custom board ready to edit.", "info")

    def _play_custom_board_interactively(self) -> None:
        status = self._validate_custom_board()
        if status is not PuzzleStatus.SOLVABLE:
            QMessageBox.warning(
                self,
                "Board Not Solvable",
                f"Cannot start interactive play: Backtracking validation returned {status.name}.",
            )
            return
        self.session.lock_current_as_givens()
        self._mode_group.button(2).setChecked(True)
        self._on_mode_switched(2)

    # =========================================================================
    # Mode 3 (Interactive Bonus) Actions
    # =========================================================================

    def _on_cell_selected(self, _cell: Cell) -> None:
        self._refresh_cell_inspector()

    def _on_board_digit_entered(self, cell: Cell, digit: int) -> None:
        if self._in_playback:
            return
        if self.session.mode is GameMode.AI_SOLVER:
            return

        evaluation = self.session.place_digit(cell, digit)
        if self.session.mode is GameMode.CUSTOM_INPUT:
            self._sync_board_to_custom_text()
        self._refresh_board_from_session()
        self._update_interactive_counters()

        if evaluation.outcome in (MoveOutcome.CONSTRAINT_VIOLATION, MoveOutcome.UNSOLVABLE_MOVE):
            self._set_status_banner(evaluation.message, "error")
        elif evaluation.outcome is MoveOutcome.LOCKED_GIVEN:
            self._set_status_banner(evaluation.message, "warn")
        elif evaluation.outcome is MoveOutcome.PUZZLE_COMPLETED:
            self._play_timer.stop()
            self._set_status_banner(evaluation.message, "ok")
            QMessageBox.information(
                self,
                "Sudoku Solved!",
                f"{evaluation.message}\n\n"
                f"Time: {self._lbl_clock.text()}  |  Mistakes: {self.session.mistakes}  |  Hints: {self.session.hints_used}",
            )
        else:
            self._set_status_banner(evaluation.message, "ok" if digit != 0 else "info")

    def _on_board_note_toggled(self, cell: Cell, digit: int) -> None:
        if self._in_playback or self.session.mode is not GameMode.INTERACTIVE_PLAY:
            return
        notes = self.session.toggle_note(cell, digit)
        self._refresh_board_from_session()
        notes_str = "{" + ", ".join(map(str, sorted(notes))) + "}" if notes else "{}"
        self._set_status_banner(f"Updated pencil notes at {cell_label(cell)}: {notes_str}", "info")

    def _handle_player_digit(self, digit: int) -> None:
        cell = self.board_widget.selected_cell
        if digit != 0 and self.board_widget.pencil_mode:
            self._on_board_note_toggled(cell, digit)
        else:
            self._on_board_digit_entered(cell, digit)

    def _on_pencil_toggled(self, checked: bool) -> None:
        self.board_widget.pencil_mode = checked
        self._btn_pencil.setText(f"✏ Pencil Notes: {'ON' if checked else 'OFF'} (N)")
        self.board_widget.update()

    def _toggle_pencil_from_board(self) -> None:
        if self.session.mode is GameMode.INTERACTIVE_PLAY and not self._in_playback:
            self._btn_pencil.toggle()

    def _on_strict_check_toggled(self, checked: bool) -> None:
        self.session.strict_solvability_check = checked
        self._refresh_board_from_session()

    def _auto_fill_notes(self) -> None:
        if self.session.auto_fill_domain_notes():
            self._chk_domains.setChecked(False)
            self._refresh_board_from_session()
            self._set_status_banner("Populated blank cells with AC-3 pruned candidate notes.", "ok")
        else:
            self._set_status_banner(
                "Cannot compute AC-3 notes while the board contains conflicts or dead-ends.",
                "error",
            )

    def _apply_smart_hint(self) -> None:
        hint = self.session.get_smart_hint(apply_move=True)
        if hint is None:
            self._set_status_banner(
                "No valid hint from current state — undo conflicting or dead-end digits first!",
                "error",
            )
            return
        self.board_widget.select_cell(hint.cell)
        self._refresh_board_from_session()
        self._update_interactive_counters()
        self._set_status_banner(f"Hint placed: {hint.explanation}", "ok")

    def _undo_move(self) -> None:
        if self.session.undo():
            self._refresh_board_from_session()
            self._set_status_banner("Undid last edit.", "info")

    def _redo_move(self) -> None:
        if self.session.redo():
            self._refresh_board_from_session()
            self._set_status_banner("Re-applied edit.", "info")

    def _ai_finish_interactive_board(self) -> None:
        status = self.session.validate_current_board()
        if status is not PuzzleStatus.SOLVABLE:
            QMessageBox.warning(
                self,
                "Current State Unsolvable",
                "Your current entries contain a conflict or dead-end. Undo mistakes or reset to givens first!",
            )
            return
        self._play_timer.stop()
        self.run_ai_solver(auto_play=True)

    def _new_interactive_puzzle(self) -> None:
        diff: Difficulty = self._diff_combo.currentData()
        puzzle = generate_puzzle_by_difficulty(diff)
        self._exit_playback_to_session()
        self.session.load_puzzle(puzzle, lock_givens=True)
        self._elapsed_play_seconds = 0
        self._update_interactive_counters()
        self._play_timer.start()
        self._refresh_board_from_session()
        self._set_status_banner(f"Started new interactive {diff.value} Sudoku!", "ok")

    def _tick_game_clock(self) -> None:
        self._elapsed_play_seconds += 1
        mins, secs = divmod(self._elapsed_play_seconds, 60)
        self._lbl_clock.setText(f"⏱ {mins:02d}:{secs:02d}")

    def _update_interactive_counters(self) -> None:
        self._lbl_mistakes.setText(f"❌ Mistakes: {self.session.mistakes}")
        self._lbl_hints.setText(f"💡 Hints: {self.session.hints_used}")

    # =========================================================================
    # Visual Toggles & Benchmark Callback
    # =========================================================================

    def _on_visual_toggles_changed(self) -> None:
        self.board_widget.show_domains = self._chk_domains.isChecked()
        self.board_widget.show_arc_rays = self._chk_rays.isChecked()
        self.board_widget.update()

    def _set_cell_hints_visible(self, visible: bool) -> None:
        self.board_widget.show_cell_hints = visible
        self._btn_cell_hints.setText("Hide Cell Hints" if visible else "Show Cell Hints")
        self.board_widget.update()

    def _on_benchmark_board_loaded(self, board: Board, name: str) -> None:
        self._mode_group.button(0).setChecked(True)
        self._on_mode_switched(0)
        self._load_new_board(board, f"Loaded benchmark board '{name}' onto the canvas.")

    def _set_status_banner(self, text: str, kind: str = "info") -> None:
        styles = {
            "info": ("#13203B", "#2563EB", "#BFDBFE"),
            "ok": ("#063729", "#10B981", "#A7F3D0"),
            "warn": ("#452709", "#F59E0B", "#FDE68A"),
            "error": ("#4C1124", "#F43F5E", "#FECDD3"),
        }
        bg, border, fg = styles.get(kind, styles["info"])
        self._status_banner.setText(text)
        self._status_banner.setStyleSheet(
            f"background-color: {bg}; border: 1px solid {border}; color: {fg}; "
            f"border-radius: 8px; padding: 8px 10px; font-size: 12px; font-weight: 600;"
        )
