"""Modern dark 'CSP Logic Studio' palette and Qt stylesheet for PySide6."""

from PySide6.QtGui import QColor


class Palette:
    """Semantic colors used by custom QPainter widgets and status badges."""

    BG_APP = QColor("#0B1020")
    BG_CARD = QColor("#121A2F")
    BG_ELEVATED = QColor("#1A2540")
    BG_CELL = QColor("#131C33")
    BG_CELL_ALT = QColor("#16213B")
    BG_GIVEN = QColor("#1B2848")
    BG_PEER = QColor("#1E3056")
    BG_SAME_DIGIT = QColor("#1E3A5F")
    BG_SELECTED = QColor("#1D4ED8")
    BG_CONFLICT = QColor("#4C1D2E")
    BG_UNSOLVABLE = QColor("#4A2518")

    GRID_THIN = QColor("#293757")
    GRID_THICK = QColor("#64748B")
    GRID_OUTER = QColor("#94A3B8")

    TEXT_PRIMARY = QColor("#F8FAFC")
    TEXT_SECONDARY = QColor("#94A3B8")
    TEXT_MUTED = QColor("#64748B")

    DIGIT_GIVEN = QColor("#F1F5F9")
    DIGIT_FORCED = QColor("#34D399")   # Emerald: AC-3 singleton inference
    DIGIT_GUESS = QColor("#FBBF24")    # Amber: Backtracking MRV/LCV guess
    DIGIT_PLAYER = QColor("#38BDF8")   # Sky cyan: Interactive user input
    DIGIT_CONFLICT = QColor("#FB7185") # Crimson: Constraint violation

    ARC_REVISED = QColor("#10B981")    # Glowing emerald ray when domain shrinks
    ARC_NO_CHANGE = QColor("#38BDF8")  # Cool cyan ray when arc checked with no change
    ARC_ENQUEUED = QColor("#A78BFA")   # Violet ray for newly added neighbor arcs
    ARC_CONFLICT = QColor("#F43F5E")   # Red link between conflicting peers


APP_STYLESHEET = """
QMainWindow, QWidget {
    background-color: #0B1020;
    color: #E2E8F0;
    font-family: "Segoe UI", "Inter", sans-serif;
    font-size: 13px;
}

QFrame#Card, QWidget#Card {
    background-color: #121A2F;
    border: 1px solid #223052;
    border-radius: 12px;
}

QFrame#HeaderCard {
    background-color: #11192E;
    border: 1px solid #24345A;
    border-radius: 12px;
}

QFrame#MetricChip {
    background-color: #17223D;
    border: 1px solid #283A63;
    border-radius: 8px;
}

QLabel#AppTitle {
    font-size: 19px;
    font-weight: 700;
    color: #F8FAFC;
    background: transparent;
}

QLabel#AppSubtitle {
    font-size: 12px;
    color: #94A3B8;
    background: transparent;
}

QLabel#SectionTitle {
    font-size: 13px;
    font-weight: 700;
    color: #93C5FD;
    letter-spacing: 0.4px;
    background: transparent;
}

QLabel#MutedLabel {
    color: #94A3B8;
    font-size: 12px;
    background: transparent;
}

QPushButton {
    background-color: #1A2644;
    color: #E2E8F0;
    border: 1px solid #2E416E;
    border-radius: 8px;
    padding: 7px 12px;
    font-weight: 600;
}

QPushButton:hover {
    background-color: #24355C;
    border-color: #38BDF8;
}

QPushButton:pressed {
    background-color: #1D4ED8;
}

QPushButton:disabled {
    background-color: #11182B;
    color: #475569;
    border-color: #1E293B;
}

QPushButton#PrimaryBtn {
    background-color: #0284C7;
    color: #FFFFFF;
    border: 1px solid #38BDF8;
}

QPushButton#PrimaryBtn:hover {
    background-color: #0369A1;
}

QPushButton#SuccessBtn {
    background-color: #059669;
    color: #FFFFFF;
    border: 1px solid #34D399;
}

QPushButton#SuccessBtn:hover {
    background-color: #047857;
}

QPushButton#DangerBtn {
    background-color: #881337;
    color: #FFE4E6;
    border: 1px solid #F43F5E;
}

QPushButton#DangerBtn:hover {
    background-color: #9F1239;
}

QPushButton#ModeTab {
    background-color: #131D36;
    color: #94A3B8;
    border: 1px solid #233257;
    border-radius: 8px;
    padding: 7px 6px;
    font-size: 12px;
    font-weight: 700;
}

QPushButton#ModeTab:checked {
    background-color: #1D4ED8;
    color: #FFFFFF;
    border: 1px solid #60A5FA;
}

QPushButton#NumpadBtn {
    background-color: #192544;
    border: 1px solid #2E4272;
    border-radius: 8px;
    font-size: 15px;
    font-weight: 700;
    padding: 8px 4px;
}

QPushButton#NumpadBtn:hover {
    background-color: #253864;
    border-color: #38BDF8;
}

QComboBox, QSpinBox, QLineEdit, QPlainTextEdit {
    background-color: #0F172A;
    color: #F1F5F9;
    border: 1px solid #2B3D66;
    border-radius: 7px;
    padding: 6px 8px;
}

QComboBox:hover, QLineEdit:focus, QPlainTextEdit:focus {
    border-color: #38BDF8;
}

QComboBox::drop-down {
    border: none;
    width: 22px;
}

QComboBox QAbstractItemView {
    background-color: #121A2F;
    color: #F1F5F9;
    selection-background-color: #1D4ED8;
    border: 1px solid #334155;
}

QTabWidget::pane {
    border: 1px solid #223052;
    border-radius: 10px;
    background-color: #121A2F;
    top: -1px;
}

QTabBar::tab {
    background-color: #0F172A;
    color: #94A3B8;
    border: 1px solid #223052;
    border-bottom: none;
    border-top-left-radius: 8px;
    border-top-right-radius: 8px;
    padding: 7px 14px;
    margin-right: 4px;
    font-weight: 600;
}

QTabBar::tab:selected {
    background-color: #1A2644;
    color: #38BDF8;
    border-color: #38BDF8;
}

QTableView, QTreeWidget {
    background-color: #0D1426;
    alternate-background-color: #111A30;
    color: #E2E8F0;
    border: 1px solid #1E2D4D;
    border-radius: 8px;
    gridline-color: #1B2845;
    selection-background-color: #1E3A8A;
    selection-color: #FFFFFF;
}

QHeaderView::section {
    background-color: #16213B;
    color: #93C5FD;
    border: none;
    border-right: 1px solid #223257;
    border-bottom: 1px solid #223257;
    padding: 6px 8px;
    font-weight: 700;
    font-size: 12px;
}

QSlider::groove:horizontal {
    height: 6px;
    background: #1E293B;
    border-radius: 3px;
}

QSlider::sub-page:horizontal {
    background: #0284C7;
    border-radius: 3px;
}

QSlider::handle:horizontal {
    background: #38BDF8;
    border: 2px solid #0B1020;
    width: 16px;
    margin: -5px 0;
    border-radius: 8px;
}

QCheckBox {
    color: #CBD5E1;
    spacing: 6px;
    background: transparent;
}

QCheckBox::indicator {
    width: 16px;
    height: 16px;
    border-radius: 4px;
    border: 1px solid #3B5284;
    background-color: #0F172A;
}

QCheckBox::indicator:checked {
    background-color: #0284C7;
    border-color: #38BDF8;
}

QScrollBar:vertical {
    background: #0D1426;
    width: 10px;
    margin: 0px;
}

QScrollBar::handle:vertical {
    background: #283A63;
    min-height: 24px;
    border-radius: 5px;
}

QScrollBar::handle:vertical:hover {
    background: #3B558E;
}

QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {
    height: 0px;
}
"""
