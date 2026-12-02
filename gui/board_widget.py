"""Custom QPainter 9x9 Sudoku & CSP Arc-Consistency visualization canvas."""

import math

from PySide6.QtCore import QPointF, QRectF, Qt, Signal
from PySide6.QtGui import (
    QColor,
    QFont,
    QKeyEvent,
    QMouseEvent,
    QPainter,
    QPainterPath,
    QPen,
    QPolygonF,
)
from PySide6.QtWidgets import QSizePolicy, QWidget

from model.board import Board, empty_board
from model.constraints import PEERS, Cell
from solver.csp import Arc, initialize_domains
from solver.trace import DomainsSnapshot

from .theme import Palette


class SudokuBoardWidget(QWidget):
    """Interactive 9x9 Sudoku canvas with live {1..9} domains and directed AC-3 arc rays."""

    cell_selected = Signal(tuple)          # Emits (row, col)
    digit_entered = Signal(tuple, int)     # Emits ((row, col), digit 0..9)
    note_toggled = Signal(tuple, int)      # Emits ((row, col), digit 1..9)
    pencil_toggle_requested = Signal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        self.setMinimumSize(460, 460)
        self.setMouseTracking(True)

        self._board: Board = empty_board()
        self._origins: list[list[str]] = [["" for _ in range(9)] for _ in range(9)]
        self._domains: list[list[tuple[int, ...]]] = [
            [tuple(range(1, 10)) for _ in range(9)] for _ in range(9)
        ]
        self._notes: dict[Cell, set[int]] = {(r, c): set() for r in range(9) for c in range(9)}

        self._selected: Cell = (0, 0)
        self._hovered: Cell | None = None
        self._focus_cell: Cell | None = None
        self._conflicts: set[Cell] = set()
        self._unsolvable_cells: set[Cell] = set()

        # AC-3 ray state
        self._active_arc: Arc | None = None
        self._arc_changed: bool = False
        self._added_arcs: tuple[Arc, ...] = ()

        # Interactive display toggles
        self.pencil_mode: bool = False
        self.interactive_editable: bool = True
        self.show_domains: bool = True
        self.show_cell_hints: bool = True
        self.show_arc_rays: bool = True
        self.show_peer_glow: bool = True

    @property
    def selected_cell(self) -> Cell:
        return self._selected

    def select_cell(self, cell: Cell) -> None:
        if cell != self._selected:
            self._selected = cell
            self.cell_selected.emit(cell)
            self.update()

    def set_session_state(
        self,
        board: Board,
        givens: frozenset[Cell],
        *,
        notes: dict[Cell, frozenset[int]] | None = None,
        conflicts: set[Cell] | None = None,
        unsolvable_cells: set[Cell] | None = None,
        live_domains: dict[Cell, set[int]] | None = None,
    ) -> None:
        """Render an interactive or custom game state (clears playback arc overlays)."""
        self._board = [row.copy() for row in board]
        self._origins = [
            [
                "given" if (r, c) in givens else ("player" if board[r][c] != 0 else "")
                for c in range(9)
            ]
            for r in range(9)
        ]
        if live_domains is not None:
            self._domains = [
                [tuple(sorted(live_domains[(r, c)])) for c in range(9)] for r in range(9)
            ]
        else:
            raw = initialize_domains(board)
            # Filter out obvious peer conflicts for visual candidate clarity
            self._domains = [
                [
                    (board[r][c],)
                    if board[r][c] != 0
                    else tuple(
                        d
                        for d in sorted(raw[(r, c)])
                        if all(board[pr][pc] != d for pr, pc in PEERS[(r, c)])
                    )
                    for c in range(9)
                ]
                for r in range(9)
            ]

        if notes is not None:
            for cell, vals in notes.items():
                self._notes[cell] = set(vals)
        else:
            for cell in self._notes:
                self._notes[cell].clear()

        self._conflicts = set(conflicts) if conflicts else set()
        self._unsolvable_cells = set(unsolvable_cells) if unsolvable_cells else set()
        self._active_arc = None
        self._added_arcs = ()
        self._focus_cell = None
        self.update()

    def set_playback_frame(
        self,
        board: tuple[tuple[int, ...], ...],
        domains: DomainsSnapshot,
        origins: tuple[tuple[str, ...], ...],
        *,
        active_arc: Arc | None = None,
        arc_changed: bool = False,
        added_arcs: tuple[Arc, ...] = (),
        focus_cell: Cell | None = None,
        contradiction_cell: Cell | None = None,
    ) -> None:
        """Render a solver playback TimelineStep with candidate domains and AC-3 rays."""
        self._board = [list(row) for row in board]
        self._domains = [list(row) for row in domains]
        self._origins = [list(row) for row in origins]
        self._active_arc = active_arc
        self._arc_changed = arc_changed
        self._added_arcs = added_arcs
        self._focus_cell = focus_cell
        self._conflicts = {contradiction_cell} if contradiction_cell is not None else set()
        self._unsolvable_cells.clear()
        self.update()

    def current_cell_domain(self, cell: Cell) -> tuple[int, ...]:
        r, c = cell
        return self._domains[r][c]

    def current_cell_origin(self, cell: Cell) -> str:
        r, c = cell
        return self._origins[r][c]

    # ---- Geometry Helpers ----

    def _grid_geometry(self) -> tuple[QRectF, float]:
        """Compute centered square 9x9 grid rectangle and cell size, reserving header margin."""
        header = 24.0
        pad = 10.0
        avail_w = self.width() - header - pad * 2
        avail_h = self.height() - header - pad * 2
        side = max(180.0, min(avail_w, avail_h))
        cell_size = side / 9.0
        side = cell_size * 9.0
        left = (self.width() - side + header) / 2.0
        top = (self.height() - side + header) / 2.0
        return QRectF(left, top, side, side), cell_size

    def _cell_rect(self, grid: QRectF, cell_size: float, row: int, col: int) -> QRectF:
        return QRectF(
            grid.left() + col * cell_size,
            grid.top() + row * cell_size,
            cell_size,
            cell_size,
        )

    def _cell_center(self, grid: QRectF, cell_size: float, cell: Cell) -> QPointF:
        r, c = cell
        return self._cell_rect(grid, cell_size, r, c).center()

    def _pos_to_cell(self, pos: QPointF) -> Cell | None:
        grid, cell_size = self._grid_geometry()
        if not grid.contains(pos):
            return None
        col = min(8, max(0, int((pos.x() - grid.left()) / cell_size)))
        row = min(8, max(0, int((pos.y() - grid.top()) / cell_size)))
        return row, col

    # ---- Painting ----

    def paintEvent(self, _event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        painter.setRenderHint(QPainter.RenderHint.TextAntialiasing, True)

        grid, cell_size = self._grid_geometry()
        sel_r, sel_c = self._selected
        selected_digit = self._board[sel_r][sel_c]
        selected_peers = PEERS[self._selected] if self.show_peer_glow else frozenset()

        # 1. Draw outer coordinate labels R1..R9 and C1..C9
        coord_font = QFont("Segoe UI", max(8, int(cell_size * 0.19)), QFont.Weight.Bold)
        painter.setFont(coord_font)
        for idx in range(9):
            col_rect = QRectF(grid.left() + idx * cell_size, grid.top() - 22, cell_size, 18)
            painter.setPen(
                Palette.DIGIT_PLAYER if idx == sel_c else Palette.TEXT_MUTED
            )
            painter.drawText(col_rect, Qt.AlignmentFlag.AlignCenter, f"C{idx + 1}")

            row_rect = QRectF(grid.left() - 26, grid.top() + idx * cell_size, 22, cell_size)
            painter.setPen(
                Palette.DIGIT_PLAYER if idx == sel_r else Palette.TEXT_MUTED
            )
            painter.drawText(row_rect, Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignRight, f"R{idx + 1}")

        # 2. Draw cell backgrounds
        for r in range(9):
            for c in range(9):
                cell = (r, c)
                rect = self._cell_rect(grid, cell_size, r, c)
                box_parity = ((r // 3) + (c // 3)) % 2

                if cell in self._conflicts:
                    bg = Palette.BG_CONFLICT
                elif cell in self._unsolvable_cells:
                    bg = Palette.BG_UNSOLVABLE
                elif cell == self._selected:
                    bg = QColor(29, 78, 216, 115)
                elif self._active_arc and cell == self._active_arc[0]:
                    bg = QColor(16, 185, 129, 75) if self._arc_changed else QColor(56, 189, 248, 55)
                elif self._active_arc and cell == self._active_arc[1]:
                    bg = QColor(251, 191, 36, 65)
                elif selected_digit != 0 and self._board[r][c] == selected_digit:
                    bg = Palette.BG_SAME_DIGIT
                elif cell in selected_peers:
                    bg = Palette.BG_PEER
                elif self._origins[r][c] == "given":
                    bg = Palette.BG_GIVEN
                else:
                    bg = Palette.BG_CELL_ALT if box_parity else Palette.BG_CELL

                painter.fillRect(rect, bg)

                if cell == self._hovered and cell != self._selected:
                    painter.fillRect(rect, QColor(255, 255, 255, 14))

        # 3. Draw thin cell lines and thick 3x3 subgrid lines
        thin_pen = QPen(Palette.GRID_THIN, 1.0)
        painter.setPen(thin_pen)
        for i in range(1, 9):
            if i % 3 != 0:
                x = grid.left() + i * cell_size
                y = grid.top() + i * cell_size
                painter.drawLine(QPointF(x, grid.top()), QPointF(x, grid.bottom()))
                painter.drawLine(QPointF(grid.left(), y), QPointF(grid.right(), y))

        thick_pen = QPen(Palette.GRID_THICK, 2.4)
        painter.setPen(thick_pen)
        for i in (3, 6):
            x = grid.left() + i * cell_size
            y = grid.top() + i * cell_size
            painter.drawLine(QPointF(x, grid.top()), QPointF(x, grid.bottom()))
            painter.drawLine(QPointF(grid.left(), y), QPointF(grid.right(), y))

        outer_pen = QPen(Palette.GRID_OUTER, 2.8)
        painter.setPen(outer_pen)
        painter.drawRoundedRect(grid, 4.0, 4.0)

        # 4. Draw digits, origin micro-badges, or live {1..9} candidate domains / pencil notes
        digit_font = QFont("Segoe UI", max(13, int(cell_size * 0.44)), QFont.Weight.Bold)
        cand_font = QFont("Consolas", max(7, int(cell_size * 0.16)), QFont.Weight.DemiBold)
        badge_font = QFont("Segoe UI", max(6, int(cell_size * 0.13)), QFont.Weight.Bold)

        for r in range(9):
            for c in range(9):
                cell = (r, c)
                rect = self._cell_rect(grid, cell_size, r, c)
                val = self._board[r][c]
                origin = self._origins[r][c]

                if val != 0:
                    painter.setFont(digit_font)
                    if cell in self._conflicts or cell in self._unsolvable_cells:
                        color = Palette.DIGIT_CONFLICT
                    elif origin == "given":
                        color = Palette.DIGIT_GIVEN
                    elif origin == "forced":
                        color = Palette.DIGIT_FORCED
                    elif origin == "guess":
                        color = Palette.DIGIT_GUESS
                    else:
                        color = Palette.DIGIT_PLAYER

                    painter.setPen(color)
                    painter.drawText(rect, Qt.AlignmentFlag.AlignCenter, str(val))

                    # Subtle origin tag in top-right corner for AI deductions/guesses
                    if origin in ("forced", "guess"):
                        painter.setFont(badge_font)
                        tag = "AC" if origin == "forced" else "BT"
                        tag_rect = QRectF(rect.right() - 20, rect.top() + 2, 18, 12)
                        painter.drawText(tag_rect, Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignTop, tag)
                else:
                    # Blank cell: show either live CSP domain {1..9} or user pencil notes
                    cands = (
                        set(self._domains[r][c])
                        if self.show_domains
                        else self._notes[cell]
                    )
                    if cands and self.show_cell_hints:
                        painter.setFont(cand_font)
                        is_singleton = len(cands) == 1 and self.show_domains
                        sub_w = rect.width() / 3.0
                        sub_h = rect.height() / 3.0
                        for d in range(1, 10):
                            if d in cands:
                                dr, dc = divmod(d - 1, 3)
                                sub_rect = QRectF(
                                    rect.left() + dc * sub_w,
                                    rect.top() + dr * sub_h,
                                    sub_w,
                                    sub_h,
                                )
                                painter.setPen(
                                    Palette.DIGIT_FORCED
                                    if is_singleton
                                    else (
                                        Palette.DIGIT_PLAYER
                                        if not self.show_domains
                                        else Palette.TEXT_SECONDARY
                                    )
                                )
                                painter.drawText(sub_rect, Qt.AlignmentFlag.AlignCenter, str(d))
                    elif self.show_domains and len(self._domains[r][c]) == 0:
                        # Empty domain {} contradiction symbol!
                        painter.setFont(digit_font)
                        painter.setPen(Palette.DIGIT_CONFLICT)
                        painter.drawText(rect, Qt.AlignmentFlag.AlignCenter, "∅")

        # 5. Highlight selected cell & focus cell borders
        if self._focus_cell is not None:
            fr, fc = self._focus_cell
            f_rect = self._cell_rect(grid, cell_size, fr, fc).adjusted(2, 2, -2, -2)
            painter.setPen(QPen(Palette.DIGIT_FORCED, 2.2))
            painter.drawRoundedRect(f_rect, 4.0, 4.0)

        s_rect = self._cell_rect(grid, cell_size, sel_r, sel_c).adjusted(1.5, 1.5, -1.5, -1.5)
        sel_color = Palette.DIGIT_GUESS if self.pencil_mode else Palette.DIGIT_PLAYER
        painter.setPen(QPen(sel_color, 2.5))
        painter.drawRoundedRect(s_rect, 4.0, 4.0)

        # 6. Draw conflict peer rays when selected cell participates in a conflict
        if self._selected in self._conflicts and selected_digit != 0:
            for peer in PEERS[self._selected]:
                pr, pc = peer
                if self._board[pr][pc] == selected_digit:
                    self._draw_arc_arrow(
                        painter,
                        grid,
                        cell_size,
                        self._selected,
                        peer,
                        Palette.ARC_CONFLICT,
                        dashed=True,
                        width=2.4,
                    )

        # 7. Draw AC-3 directed arc rays (Xi -> Xj and newly added Xk -> Xi)
        if self.show_arc_rays and self._active_arc is not None:
            # Draw newly enqueued neighbor arcs (Xk -> Xi) first as subtle violet rays
            for enq_src, enq_tgt in self._added_arcs[:19]:
                self._draw_arc_arrow(
                    painter,
                    grid,
                    cell_size,
                    enq_src,
                    enq_tgt,
                    QColor(167, 139, 250, 95),
                    dashed=True,
                    width=1.3,
                    curvature=0.10,
                )

            # Draw primary active arc (Xi -> Xj) on top with glow
            src, tgt = self._active_arc
            ray_color = Palette.ARC_REVISED if self._arc_changed else Palette.ARC_NO_CHANGE
            self._draw_arc_arrow(
                painter,
                grid,
                cell_size,
                src,
                tgt,
                ray_color,
                dashed=not self._arc_changed,
                width=3.0 if self._arc_changed else 2.0,
                glow=True,
                curvature=0.18,
            )

    def _draw_arc_arrow(
        self,
        painter: QPainter,
        grid: QRectF,
        cell_size: float,
        source: Cell,
        target: Cell,
        color: QColor,
        *,
        dashed: bool = False,
        width: float = 2.4,
        glow: bool = False,
        curvature: float = 0.16,
    ) -> None:
        """Draw a smooth curved vector arrow from `source` cell center to `target` cell center."""
        p1 = self._cell_center(grid, cell_size, source)
        p2 = self._cell_center(grid, cell_size, target)
        dx = p2.x() - p1.x()
        dy = p2.y() - p1.y()
        dist = math.hypot(dx, dy)
        if dist < 1.0:
            return

        # Shorten start and end slightly so digits stay legible
        ux, uy = dx / dist, dy / dist
        margin = cell_size * 0.24
        start = QPointF(p1.x() + ux * margin, p1.y() + uy * margin)
        end = QPointF(p2.x() - ux * margin, p2.y() - uy * margin)

        # Perpendicular offset for clean curve
        nx, ny = -uy, ux
        ctrl = QPointF(
            (start.x() + end.x()) * 0.5 + nx * dist * curvature,
            (start.y() + end.y()) * 0.5 + ny * dist * curvature,
        )

        path = QPainterPath(start)
        path.quadTo(ctrl, end)

        if glow:
            glow_color = QColor(color)
            glow_color.setAlpha(65)
            painter.setPen(QPen(glow_color, width * 3.0, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
            painter.drawPath(path)

        pen = QPen(
            color,
            width,
            Qt.PenStyle.DashLine if dashed else Qt.PenStyle.SolidLine,
            Qt.PenCapStyle.RoundCap,
        )
        painter.setPen(pen)
        painter.drawPath(path)

        # Tangent direction at `end` of quadratic Bezier is (end - ctrl)
        tx = end.x() - ctrl.x()
        ty = end.y() - ctrl.y()
        t_len = math.hypot(tx, ty) or 1.0
        tx /= t_len
        ty /= t_len

        head_len = max(8.0, cell_size * 0.22)
        head_w = head_len * 0.52
        base = QPointF(end.x() - tx * head_len, end.y() - ty * head_len)
        left = QPointF(base.x() - ty * head_w, base.y() + tx * head_w)
        right = QPointF(base.x() + ty * head_w, base.y() - tx * head_w)

        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(color)
        painter.drawPolygon(QPolygonF([end, left, right]))
        painter.setBrush(Qt.BrushStyle.NoBrush)

    # ---- Mouse & Keyboard Events ----

    def mousePressEvent(self, event: QMouseEvent) -> None:
        cell = self._pos_to_cell(event.position())
        if cell is not None:
            self.setFocus()
            self.select_cell(cell)
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event: QMouseEvent) -> None:
        cell = self._pos_to_cell(event.position())
        if cell != self._hovered:
            self._hovered = cell
            self.update()
        super().mouseMoveEvent(event)

    def leaveEvent(self, event) -> None:
        self._hovered = None
        self.update()
        super().leaveEvent(event)

    def keyPressEvent(self, event: QKeyEvent) -> None:
        r, c = self._selected
        key = event.key()

        if key in (Qt.Key.Key_Up, Qt.Key.Key_W):
            self.select_cell(((r - 1) % 9, c))
            return
        if key in (Qt.Key.Key_Down, Qt.Key.Key_S):
            self.select_cell(((r + 1) % 9, c))
            return
        if key in (Qt.Key.Key_Left, Qt.Key.Key_A):
            self.select_cell((r, (c - 1) % 9))
            return
        if key in (Qt.Key.Key_Right, Qt.Key.Key_D):
            self.select_cell((r, (c + 1) % 9))
            return

        if not self.interactive_editable:
            super().keyPressEvent(event)
            return

        if key == Qt.Key.Key_N:
            if not event.isAutoRepeat():
                self.pencil_toggle_requested.emit()
            return

        if key in (Qt.Key.Key_0, Qt.Key.Key_Backspace, Qt.Key.Key_Delete, Qt.Key.Key_Space):
            self.digit_entered.emit(self._selected, 0)
            return

        if Qt.Key.Key_1 <= key <= Qt.Key.Key_9:
            digit = key - Qt.Key.Key_0
            use_notes = self.pencil_mode or bool(event.modifiers() & Qt.KeyboardModifier.ShiftModifier)
            if use_notes:
                self.note_toggled.emit(self._selected, digit)
            else:
                self.digit_entered.emit(self._selected, digit)
            return

        super().keyPressEvent(event)
