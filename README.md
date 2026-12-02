# Sudoku CSP & Arc-Consistency Studio

Alexandria University · Artificial Intelligence · Assignment 2, Part B

A Python and PySide6 Sudoku app that uses constraint satisfaction, AC-3, and backtracking to solve and visualize puzzles.

## Features

- **AI Solver.** Load a preset, including the assignment puzzle, or generate a solvable puzzle by approximate difficulty or exact clue count. Choose Pure AC-3, AC-3 with backtracking (MAC), or backtracking with MRV and LCV.
- **Custom Board.** Edit the grid, paste a compact string, nine rows, a formatted grid, or a JSON array. Import or save a board and use backtracking to check solvability.
- **Interactive Play (bonus).** Get immediate feedback on row, column, and box conflicts. With solvability checking enabled, the app also flags entries that leave no valid completion. The mode includes hints, pencil notes, undo and redo, and an AI takeover option.
- **Solver replay.** View candidate removals, forced digits, and search branches. Click an arc log entry or tree node to jump to the corresponding step. The detailed log reports how many unchanged checks it omitted when it reaches its recording limit.
- **Benchmark Lab.** Compare solve times for easy, intermediate, and hard boards across the three solver options, then copy the comparison as a Markdown table.

## Run the studio

From the project directory on Linux or macOS, use Python 3.10 or newer.

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python main.py
```

On Windows, use `py -m venv .venv` and activate with `.venv\Scripts\Activate.ps1` in PowerShell. Then run the same install and launch commands.

## Run the tests

```bash
python -m unittest discover
```

The GUI tests run offscreen when PySide6 is installed.

## Project structure

| Directory | Contents |
| --- | --- |
| `model/` | Board representation, rows, columns, boxes, peer relationships, and conflict checks |
| `puzzles/` | Puzzle generation, validation, presets, and board parsing |
| `solver/` | CSP domains and arcs, AC-3, backtracking, and diagnostic replay |
| `game/` | Session state, move validation, hints, notes, and edit history |
| `gui/` | Board widget, playback controls, inspector, and benchmark panel |
| `tests/` | Solver, parser, game session, and GUI coverage |
