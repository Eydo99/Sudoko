# Sudoku CSP & Arc-Consistency Studio

**Alexandria University — Artificial Intelligence Course (Assignment 2 - Part B)**

A complete Constraint Satisfaction Problem (CSP) Sudoku solver, step-by-step **AC-3** visualizer, **MRV + LCV** backtracking validator/generator, interactive game (Bonus), and benchmark lab built with **Python** and **PySide6**.

---

## Features

- **Mode 1 — AI Solver Arena**:
  - Built-in presets (including the exact **Assignment PDF Cover Puzzle**, Classic Easy, Intermediate, Hard Branching, and Inkala Hard) + randomized solvable puzzle generator by difficulty or exact clue count.
  - Run `AC-3 + Backtracking (MAC)`, `Pure AC-3 Iterative Grid Pass`, or `Backtracking Only (MRV + LCV)`.
- **Mode 2 — Custom Board Input & Validator**:
  - Type digits directly on the 9×9 grid, paste 81-char / 9-row / ASCII-boxed / JSON boards, or load/save `.txt` files.
  - Validates structure, direct peer conflicts, and solvability via **Backtracking** before launching the AI solver or interactive play.
- **Mode 3 — Interactive Play (Bonus)**:
  - Per-number verification checking **both** immediate row/column/box constraint violations (with crimson peer links) **and** dead-end solvability.
  - Smart AC-3 logical hints, Pencil Notes (`N`), Auto-Fill AC-3 Notes, Undo/Redo, Timer, Mistake Counter, and *Let AI Finish*.
- **TA AC-3 Queue Log, Search Tree & Time-Travel Playback**:
  - Logs **every popped arc `(Xi -> Xj)`**, whether it affected `D(Xi)` (`YES`/`NO`), removed candidates, updated domain, and **newly queued neighbor arcs `(Xk -> Xi)`**.
  - Live `{1..9}` candidate micro-grids and glowing `QPainter` directed arc arrows on the 9×9 board.
  - Click any row in the AC-3 log or any node in the Search Tree to teleport the board to that exact step.
- **Benchmark Lab & Deliverable Report**:
  - Built-in Easy / Intermediate / Hard timing & pruning comparator + full report in [REPORT.md](REPORT.md) and sample logs in `samples/`.

---

## Quick Start

```powershell
# Launch the PySide6 Studio GUI
python main.py

# Run all 54 unit & headless GUI tests
python -m unittest discover -s tests -v
```

---

## Project Structure

- `model/` — 9×9 `Board` representation, 27 `UNITS`, 20-peer `PEERS` graph, and conflict detection.
- `puzzles/` — Randomized backtracking generator, Backtracking puzzle validator, difficulty presets, and multi-format parser.
- `solver/` — CSP domains & 1,620 `ARCS`, `ac3` with detailed queue/arc logging, MRV/LCV `backtracking`, hybrid `csp_solver`, and immutable `diagnostics` replay engine.
- `game/` — Interactive session state, per-move constraint & solvability verification, smart AC-3 hints, notes, and undo/redo.
- `gui/` — Custom `PySide6` studio (`SudokuBoardWidget`, `PlaybackBar`, `InspectorPanel`, `BenchmarkPanel`, `MainWindow`).
- `tests/` — 54 unit and GUI tests (`test_task1.py` – `test_task5_modes_and_gui.py`).
- `REPORT.md` & `samples/` — Complete deliverable report, benchmark tables, and exported TA AC-3 step logs.
