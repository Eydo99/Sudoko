"""Debugger-style step playback bar for time-traveling through AC-3 and Backtracking."""

from PySide6.QtCore import Qt, QTimer, Signal
from PySide6.QtWidgets import (
    QComboBox,
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QSlider,
    QVBoxLayout,
    QWidget,
)

from solver.diagnostics import TimelineStep


class PlaybackBar(QFrame):
    """Transport controls, scrubber slider, speed selector, and step granularity filter."""

    step_changed = Signal(object)  # Emits TimelineStep

    SPEED_INTERVALS_MS: dict[str, int] = {
        "0.5x": 850,
        "1x": 420,
        "2x": 200,
        "5x": 80,
        "15x": 28,
        "50x": 10,
    }

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("Card")

        self._timeline: tuple[TimelineStep, ...] = ()
        self._filtered_indices: list[int] = []
        self._raw_index: int = 0

        self._timer = QTimer(self)
        self._timer.timeout.connect(self._on_timer_tick)

        self._build_ui()
        self._sync_controls()

    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(12, 10, 12, 10)
        root.setSpacing(8)

        # Top row: Current step badge + title + detail
        banner_row = QHBoxLayout()
        banner_row.setSpacing(8)

        self._badge_lbl = QLabel("IDLE")
        self._badge_lbl.setFixedWidth(92)
        self._badge_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._set_badge_style("#334155", "#CBD5E1")

        self._title_lbl = QLabel("Run AI Solver to record AC-3 & Backtracking steps")
        self._title_lbl.setStyleSheet("font-weight: 700; color: #F8FAFC; background: transparent;")

        self._counter_lbl = QLabel("Step 0 / 0")
        self._counter_lbl.setStyleSheet("color: #93C5FD; font-weight: 700; background: transparent;")

        banner_row.addWidget(self._badge_lbl)
        banner_row.addWidget(self._title_lbl, 1)
        banner_row.addWidget(self._counter_lbl)
        root.addLayout(banner_row)

        self._detail_lbl = QLabel(
            "Select a puzzle in Mode 1 or Mode 2 and click 'Solve & Visualize AC-3' to inspect every arc check."
        )
        self._detail_lbl.setWordWrap(True)
        self._detail_lbl.setObjectName("MutedLabel")
        root.addWidget(self._detail_lbl)

        # Middle row: Scrubber slider
        self._slider = QSlider(Qt.Orientation.Horizontal)
        self._slider.setMinimum(0)
        self._slider.setMaximum(0)
        self._slider.valueChanged.connect(self._on_slider_moved)
        root.addWidget(self._slider)

        # Bottom row: Transport buttons + Granularity + Speed
        ctrl_row = QHBoxLayout()
        ctrl_row.setSpacing(6)

        self._btn_start = QPushButton("⏮")
        self._btn_start.setToolTip("Jump to Initial Board")
        self._btn_start.setFixedWidth(38)
        self._btn_start.clicked.connect(self.jump_to_start)

        self._btn_prev = QPushButton("⏪ Prev")
        self._btn_prev.setToolTip("Step Backward")
        self._btn_prev.clicked.connect(self.step_backward)

        self._btn_play = QPushButton("▶ Play")
        self._btn_play.setObjectName("PrimaryBtn")
        self._btn_play.setMinimumWidth(88)
        self._btn_play.clicked.connect(self.toggle_play)

        self._btn_next = QPushButton("Next ⏩")
        self._btn_next.setToolTip("Step Forward")
        self._btn_next.clicked.connect(self.step_forward)

        self._btn_end = QPushButton("⏭")
        self._btn_end.setToolTip("Jump to Final Solution")
        self._btn_end.setFixedWidth(38)
        self._btn_end.clicked.connect(self.jump_to_end)

        ctrl_row.addWidget(self._btn_start)
        ctrl_row.addWidget(self._btn_prev)
        ctrl_row.addWidget(self._btn_play)
        ctrl_row.addWidget(self._btn_next)
        ctrl_row.addWidget(self._btn_end)
        ctrl_row.addSpacing(8)

        gran_lbl = QLabel("Step Mode:")
        gran_lbl.setObjectName("MutedLabel")
        self._granularity_combo = QComboBox()
        self._granularity_combo.addItem("Revisions & Branches", "revisions")
        self._granularity_combo.addItem("All Checked Arcs (Every Pop)", "all_arcs")
        self._granularity_combo.addItem("Digits & Branches Only", "macro")
        self._granularity_combo.currentIndexChanged.connect(self._rebuild_filter)

        speed_lbl = QLabel("Speed:")
        speed_lbl.setObjectName("MutedLabel")
        self._speed_combo = QComboBox()
        for label in self.SPEED_INTERVALS_MS:
            self._speed_combo.addItem(label)
        self._speed_combo.setCurrentText("2x")
        self._speed_combo.currentTextChanged.connect(self._on_speed_changed)

        ctrl_row.addWidget(gran_lbl)
        ctrl_row.addWidget(self._granularity_combo, 1)
        ctrl_row.addWidget(speed_lbl)
        ctrl_row.addWidget(self._speed_combo)

        root.addLayout(ctrl_row)

    # ---- Public API ----

    def clear_timeline(self) -> None:
        self.pause()
        self._timeline = ()
        self._filtered_indices = []
        self._raw_index = 0
        self._badge_lbl.setText("READY")
        self._set_badge_style("#334155", "#CBD5E1")
        self._title_lbl.setText("Interactive Board Active")
        self._detail_lbl.setText("Click 'Solve & Visualize AC-3' anytime to record and play back CSP steps.")
        self._counter_lbl.setText("Step 0 / 0")
        self._sync_controls()

    def set_timeline(self, timeline: tuple[TimelineStep, ...], *, auto_play: bool = False) -> None:
        self.pause()
        self._timeline = timeline
        self._raw_index = 0
        self._rebuild_filter()
        if timeline:
            self._emit_current()
            if auto_play:
                self.play()

    def jump_to_timeline_index(self, raw_index: int) -> None:
        """Jump directly to an exact raw TimelineStep index (e.g. from TA Log or Search Tree)."""
        if not self._timeline:
            return
        self.pause()
        self._raw_index = max(0, min(len(self._timeline) - 1, raw_index))
        self._sync_slider_to_raw()
        self._emit_current()

    def play(self) -> None:
        if not self._timeline:
            return
        if self._raw_index >= len(self._timeline) - 1:
            self._raw_index = 0
            self._sync_slider_to_raw()
            self._emit_current()
        interval = self.SPEED_INTERVALS_MS.get(self._speed_combo.currentText(), 200)
        self._timer.start(interval)
        self._btn_play.setText("⏸ Pause")

    def pause(self) -> None:
        if self._timer.isActive():
            self._timer.stop()
        self._btn_play.setText("▶ Play")

    def toggle_play(self) -> None:
        if self._timer.isActive():
            self.pause()
        else:
            self.play()

    def step_forward(self) -> None:
        self.pause()
        self._advance_one()

    def step_backward(self) -> None:
        self.pause()
        if not self._filtered_indices:
            return
        # Find previous filtered index strictly less than _raw_index
        prev_candidates = [idx for idx in self._filtered_indices if idx < self._raw_index]
        self._raw_index = prev_candidates[-1] if prev_candidates else self._filtered_indices[0]
        self._sync_slider_to_raw()
        self._emit_current()

    def jump_to_start(self) -> None:
        if not self._timeline:
            return
        self.pause()
        self._raw_index = 0
        self._sync_slider_to_raw()
        self._emit_current()

    def jump_to_end(self) -> None:
        if not self._timeline:
            return
        self.pause()
        self._raw_index = len(self._timeline) - 1
        self._sync_slider_to_raw()
        self._emit_current()

    # ---- Internals ----

    def _rebuild_filter(self) -> None:
        if not self._timeline:
            self._filtered_indices = []
            self._sync_controls()
            return

        mode = self._granularity_combo.currentData()
        if mode == "all_arcs":
            self._filtered_indices = list(range(len(self._timeline)))
        elif mode == "macro":
            macro_kinds = {"start", "forced", "guess", "contradiction", "backtrack", "finished"}
            self._filtered_indices = [
                s.index for s in self._timeline if s.kind in macro_kinds
            ]
        else:
            self._filtered_indices = [
                s.index for s in self._timeline if s.kind != "arc_no_change"
            ]

        if not self._filtered_indices:
            self._filtered_indices = [0]

        self._slider.blockSignals(True)
        self._slider.setMinimum(0)
        self._slider.setMaximum(len(self._filtered_indices) - 1)
        self._slider.blockSignals(False)
        self._sync_slider_to_raw()
        self._sync_controls()
        self._update_banner_labels()

    def _sync_slider_to_raw(self) -> None:
        if not self._filtered_indices:
            return
        # Find closest filtered position <= _raw_index
        pos = 0
        for i, idx in enumerate(self._filtered_indices):
            if idx <= self._raw_index:
                pos = i
            else:
                break
        self._slider.blockSignals(True)
        self._slider.setValue(pos)
        self._slider.blockSignals(False)

    def _on_slider_moved(self, slider_pos: int) -> None:
        if not self._filtered_indices:
            return
        self.pause()
        pos = max(0, min(len(self._filtered_indices) - 1, slider_pos))
        self._raw_index = self._filtered_indices[pos]
        self._emit_current()

    def _on_speed_changed(self, speed_text: str) -> None:
        if self._timer.isActive():
            self._timer.setInterval(self.SPEED_INTERVALS_MS.get(speed_text, 200))

    def _on_timer_tick(self) -> None:
        if not self._advance_one():
            self.pause()

    def _advance_one(self) -> bool:
        if not self._filtered_indices:
            return False
        next_candidates = [idx for idx in self._filtered_indices if idx > self._raw_index]
        if not next_candidates:
            return False
        self._raw_index = next_candidates[0]
        self._sync_slider_to_raw()
        self._emit_current()
        return self._raw_index < self._filtered_indices[-1]

    def _emit_current(self) -> None:
        if not self._timeline:
            return
        step = self._timeline[self._raw_index]
        self._update_banner_labels()
        self._sync_controls()
        self.step_changed.emit(step)

    def _update_banner_labels(self) -> None:
        if not self._timeline:
            return
        step = self._timeline[self._raw_index]
        self._title_lbl.setText(step.title)
        self._detail_lbl.setText(step.detail)
        self._counter_lbl.setText(f"Frame {step.index + 1:,} / {len(self._timeline):,}")

        badge_map = {
            "start": ("START", "#1E3A8A", "#93C5FD"),
            "arc_no_change": ("ARC OK", "#1E293B", "#94A3B8"),
            "arc_revised": ("REVISED", "#064E3B", "#6EE7B7"),
            "forced": ("FORCED", "#065F46", "#34D399"),
            "guess": ("GUESS", "#78350F", "#FCD34D"),
            "contradiction": ("CONFLICT", "#881337", "#FDA4AF"),
            "backtrack": ("BACKTRACK", "#4C1D95", "#DDD6FE"),
            "finished": ("DONE", "#0369A1", "#E0F2FE"),
        }
        text, bg, fg = badge_map.get(step.kind, ("STEP", "#334155", "#E2E8F0"))
        self._badge_lbl.setText(text)
        self._set_badge_style(bg, fg)

    def _set_badge_style(self, bg: str, fg: str) -> None:
        self._badge_lbl.setStyleSheet(
            f"background-color: {bg}; color: {fg}; border-radius: 5px; "
            f"padding: 3px 6px; font-weight: 800; font-size: 11px;"
        )

    def _sync_controls(self) -> None:
        has_steps = bool(self._timeline)
        self._slider.setEnabled(has_steps)
        self._btn_start.setEnabled(has_steps and self._raw_index > 0)
        self._btn_prev.setEnabled(has_steps and self._raw_index > 0)
        self._btn_play.setEnabled(has_steps)
        self._btn_next.setEnabled(has_steps and self._raw_index < len(self._timeline) - 1)
        self._btn_end.setEnabled(has_steps and self._raw_index < len(self._timeline) - 1)
