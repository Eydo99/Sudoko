"""Application entry point for the Sudoku CSP & Arc-Consistency Studio."""

import sys

from PySide6.QtWidgets import QApplication

from gui.main_window import MainWindow


def main() -> int:
    """Launch the PySide6 Sudoku CSP GUI application."""
    app = QApplication.instance() or QApplication(sys.argv)
    app.setApplicationName("Sudoku CSP & Arc-Consistency Studio")
    window = MainWindow()
    app.aboutToQuit.connect(window.benchmark_panel.stop_benchmarks)
    window.show()
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
