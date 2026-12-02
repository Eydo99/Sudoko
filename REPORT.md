# Assignment 2 — Part B: CSP to Solve Sudoku (Project Report)

**Alexandria University — Faculty of Engineering**  
**Computer and Systems Engineering Program — Artificial Intelligence Course**

---

## 1. Problem Formulation as a Constraint Satisfaction Problem (CSP)

Sudoku is modeled formally as a binary Constraint Satisfaction Problem $(X, D, C)$:

- **Variables ($X$)**: $81$ variables corresponding to every cell $(r, c)$ on the $9 \times 9$ grid, where $r, c \in \{0, \dots, 8\}$ (displayed in 1-based notation `R1C1`–`R9C9`).
- **Domains ($D$)**:
  - For each pre-filled clue cell with value $v \in \{1, \dots, 9\}$, initial domain reduction fixes $D(X_{r,c}) = \{v\}$.
  - For each blank cell ($0$), $D(X_{r,c}) = \{1, 2, 3, 4, 5, 6, 7, 8, 9\}$.
- **Constraints ($C$) & Directed Arcs**:
  - Every row ($9$), column ($9$), and $3 \times 3$ subgrid ($9$) forms an `AllDifferent` unit of $9$ variables ($27$ total units).
  - Decomposed into binary inequality constraints $X_i \neq X_j$ between every pair of distinct cells sharing a row, column, or $3 \times 3$ box.
  - Each variable has exactly $8 + 8 + 4 = 20$ unique peers, yielding $81 \times 20 = \mathbf{1,620}$ **directed binary arcs** $(X_i, X_j)$.

---

## 2. Data Structures Used

| Component | Data Structure | Purpose & Complexity Rationale |
| :--- | :--- | :--- |
| **Sudoku Grid (`Board`)** | `list[list[int]]` ($9 \times 9$) | Mutable $O(1)$ cell lookup/update with `0` denoting unassigned cells. |
| **Units & Peers (`PEERS`)** | `dict[Cell, frozenset[Cell]]` | Precomputed map from each cell to its $20$ constrained neighbors; $O(1)$ peer iteration and membership test. |
| **Binary Constraints (`ARCS`)** | `tuple[tuple[Cell, Cell], ...]` | Immutable ordered sequence of all $1,620$ directed arcs $(X_i, X_j)$. |
| **Variable Domains (`Domains`)** | `dict[Cell, set[int]]` | Mutable candidate sets supporting fast `difference_update` during `revise()`. |
| **AC-3 Worklist Queue** | `collections.deque[Arc]` + `set[Arc]` | FIFO arc queue paired with an `in_queue` hash set: $O(1)$ `popleft()`, $O(1)$ duplicate-enqueue suppression, and exact tracking of newly added neighbor arcs $(X_k, X_i)$. |
| **Replay Snapshots (`TimelineStep`)** | Nested immutable `tuple`s | Structural row-sharing allows thousands of step frames (81 domains + 81 origins + active arc) in $<2\text{ MB}$ with $O(1)$ random-access time-travel in the GUI. |
| **TA Step Log GUI Table** | `QAbstractTableModel` + `QTableView` | Virtualized Qt Model/View rendering tens of thousands of AC-3 checks at $60\text{ FPS}$ with binary-search step synchronization. |

---

## 3. Algorithms Implemented

### 3.1 Arc Consistency (AC-3) & Singleton Grid Update
1. **Domain Initialization (`initialize_domains`)**: Assigns $\{v\}$ to givens and $\{1..9\}$ to empty cells.
2. **Arc Revision (`revise(domains, Xi, Xj)`)**: For each candidate $x \in D(X_i)$, checks whether there exists at least one $y \in D(X_j)$ such that $x \neq y$. Any unsupported $x$ (specifically when $D(X_j) = \{x\}$ or $D(X_j) = \emptyset$) is removed from $D(X_i)$.
3. **Propagation Loop (`ac3`)**:
   - Pops $(X_i, X_j)$ from the worklist queue and invokes `revise`.
   - Logs every arc check (`ArcCheckEntry`): whether $D(X_i)$ changed, removed digits, new domain $D(X_i)$, and newly enqueued neighbor arcs.
   - If $D(X_i) = \emptyset$, emits `ContradictionFound` and returns `False` immediately.
   - If $D(X_i)$ shrinks, enqueues $(X_k, X_i)$ for every peer $X_k \in \text{PEERS}[X_i] \setminus \{X_j\}$ not already waiting in the queue.
4. **Iterative Grid Update (`solve_pure_ac3_iterative`)**: Enforces AC-3 to fixed point, writes all singleton domains ($|D(X_i)| = 1$) onto the $9 \times 9$ Sudoku grid (`domains_to_board`), and repeats until either all $81$ cells are filled or no further reductions occur.

### 3.2 Backtracking Search with MRV & LCV (Validation & Puzzle Generation)
- **Minimum Remaining Values (`select_mrv`)**: Picks the unassigned variable with the smallest legal candidate set (fail-first variable ordering), breaking ties in row-major order.
- **Least Constraining Value (`order_domain_values`)**: Orders candidate values by how few peer domains contain them, preserving maximum flexibility for neighboring cells (with optional seeded `Random` tie-shuffling).
- **Applications**:
  1. **Input Validation (`validate_puzzle`)**: Verifies structural validity $\to$ checks direct peer conflicts $\to$ runs `backtracking_search` to confirm at least one valid completion exists.
  2. **Random Solvable Puzzle Generation (`generate_completed_board` & `generate_puzzle_by_difficulty`)**: Uses randomized backtracking on an empty board to construct a guaranteed-valid completed Sudoku solution, then retains calibrated clues (`Easy ~38`, `Intermediate ~30`, `Hard ~24`).

### 3.3 Hybrid AC-3 + Backtracking (Maintaining Arc Consistency — MAC)
- **`solve_with_ac3`**: Runs full AC-3 on the initial board. Easy boards finish immediately with $0$ guesses. If multi-candidate cells remain (Intermediate/Hard boards), `_backtrack_with_inference` selects an MRV variable, ranks candidates by LCV, clones the domain map for branch isolation, assigns $D(X_i) = \{d\}$, and runs incremental AC-3 starting from $\{(X_k, X_i) \mid X_k \in \text{PEERS}[X_i]\}$. Failed branches backtrack cleanly without mutating parent domains.

---

## 4. Sample Runs & Corresponding Arc-Consistency Logs / Trees

Complete machine-generated logs are saved in:
- `samples/easy_classic_ac3_full_log.txt` & `samples/easy_classic_tree.txt`
- `samples/pdf_cover_ac3_full_log.txt` & `samples/pdf_cover_tree.txt`

### Sample Run A — Assignment PDF Cover Puzzle (38 Clues)

#### Excerpt 1: Unchanged Arc Checks (`Affected: NO`)
```text
[Step 0001 | Branch 0] Arc (R1C1 -> R1C2) | Affected: NO  | R1C1 unchanged: {7} (vs R1C2={9}) | New Arcs Added (0): none
[Step 0002 | Branch 0] Arc (R1C1 -> R1C3) | Affected: NO  | R1C1 unchanged: {7} (vs R1C3={1, 2, 3, 4, 5, 6, 7, 8, 9}) | New Arcs Added (0): none
[Step 0004 | Branch 0] Arc (R1C1 -> R1C5) | Affected: NO  | R1C1 unchanged: {7} (vs R1C5={1}) | New Arcs Added (0): none
```

#### Excerpt 2: Domain Shrinkage & Newly Enqueued Neighbor Arcs (`Affected: YES`)
```text
[Step 0041 | Branch 0] Arc (R1C3 -> R1C1) | Affected: YES (removed {7}) | R1C3: {1, 2, 3, 4, 5, 6, 7, 8, 9} -> {1, 2, 3, 4, 5, 6, 8, 9} (vs R1C1={7}) | New Arcs Added (1): (R1C2, R1C3)
[Step 0042 | Branch 0] Arc (R1C3 -> R1C2) | Affected: YES (removed {9}) | R1C3: {1, 2, 3, 4, 5, 6, 8, 9} -> {1, 2, 3, 4, 5, 6, 8} (vs R1C2={9}) | New Arcs Added (1): (R1C1, R1C3)
[Step 0061 | Branch 0] Arc (R1C4 -> R1C1) | Affected: YES (removed {7}) | R1C4: {1, 2, 3, 4, 5, 6, 7, 8, 9} -> {1, 2, 3, 4, 5, 6, 8, 9} (vs R1C1={7}) | New Arcs Added (2): (R1C2, R1C4), (R1C3, R1C4)
[Step 0161 | Branch 0] Arc (R1C9 -> R1C1) | Affected: YES (removed {7}) | R1C9: {1, 2, 3, 4, 5, 6, 7, 8, 9} -> {1, 2, 3, 4, 5, 6, 8, 9} (vs R1C1={7}) | New Arcs Added (7): (R1C2, R1C9), (R1C3, R1C9), (R1C4, R1C9), (R1C5, R1C9), (R1C6, R1C9), (R1C7, R1C9), (R1C8, R1C9)
```
*(Note: Neighbor arcs $(X_k, X_i)$ already sitting in the initial $1,620$-arc worklist are not duplicated; only previously popped arcs are newly pushed back onto the queue, avoiding redundant work while guaranteeing the exact same AC-3 fixed point.)*

---

## 5. Comparison Between Easy, Intermediate, and Hard Initial Boards

All measurements were collected on Python `3.10.11` using `time.perf_counter()`:

| Initial Board | Difficulty | Givens | Algorithm | Solved? | Time (ms) | Arcs Checked | Domain Revisions | Forced Digits | Guesses | Backtracks |
| :--- | :--- | ---: | :--- | :---: | ---: | ---: | ---: | ---: | ---: | ---: |
| **Classic Easy** | Easy | 30 | **AC-3 + Backtracking (MAC)** | **Yes** | **5.09** | 3,569 | 408 | 51 | **0** | **0** |
| Classic Easy | Easy | 30 | Pure AC-3 (Iterative Grid) | **Yes** | 5.42 | 3,569 | 408 | 51 | 0 | 0 |
| Classic Easy | Easy | 30 | Backtracking Only (MRV+LCV) | Yes | 11.05 | 0 | 0 | 0 | 51 | 0 |
| **PDF Cover Board** | Intermediate | 38 | **AC-3 + Backtracking (MAC)** | **Yes** | **3.74** | 2,809 | 342 | 41 | **2** | **0** |
| PDF Cover Board | Intermediate | 38 | Pure AC-3 (Iterative Grid) | Partial (69/81) | 5.25 | 4,298 | 414 | 31 | 0 | 0 |
| PDF Cover Board | Intermediate | 38 | Backtracking Only (MRV+LCV) | Yes | 7.89 | 0 | 0 | 0 | 43 | 0 |
| **Intermediate Challenge** | Intermediate | 28 | **AC-3 + Backtracking (MAC)** | **Yes** | **7.33** | 5,017 | 475 | 72 | **8** | **2** |
| Intermediate Challenge | Intermediate | 28 | Pure AC-3 (Iterative Grid) | Partial (31/81) | 7.31 | 4,479 | 586 | 3 | 0 | 0 |
| Intermediate Challenge | Intermediate | 28 | Backtracking Only (MRV+LCV) | Yes | 16.41 | 0 | 0 | 0 | 80 | 27 |
| **Hard Branching** | Hard | 23 | **AC-3 + Backtracking (MAC)** | **Yes** | **87.06** | 73,167 | 5,417 | 1,824 | **160** | **150** |
| Hard Branching | Hard | 23 | Pure AC-3 (Iterative Grid) | Partial (23/81) | 3.95 | 2,215 | 299 | 0 | 0 | 0 |
| Hard Branching | Hard | 23 | Backtracking Only (MRV+LCV) | Yes | 430.23 | 0 | 0 | 0 | 1,702 | 1,644 |

### Key Insights from the Comparison
1. **Easy Boards**: Pure AC-3 alone reduces all $51$ empty variables to singletons in a single propagation pass ($0$ guesses, $0$ backtracks) and runs **$2.2\times$ faster** than pure backtracking.
2. **Intermediate Boards**: Pure AC-3 eliminates hundreds of candidates (e.g., $475$ revisions) before reaching a fixed point of naked/hidden pairs. Handing those tightly pruned domains to MRV/LCV reduces backtracks from $27 \to \mathbf{2}$ (**$13.5\times$ reduction**).
3. **Hard Boards**: Because binary arc consistency only enforces pairwise constraints ($X_i \neq X_j$) and not higher-order `AllDifferent` subset constraints, pure AC-3 stalls without forcing singletons on sparse 23-clue boards. However, **Maintaining Arc Consistency (MAC)** inside backtracking detects contradictions early, cutting backtracks from $1,644 \to \mathbf{150}$ (**$11\times$ fewer backtracks**) and solving **$5\times$ faster** ($87.06\text{ ms}$ vs. $430.23\text{ ms}$).

---

## 6. Assumptions, Clarifications & Extra / Bonus Work

- **Worklist Deduplication**: Standard AC-3 treats the queue as a worklist set; if $(X_k, X_i)$ is already queued, it is not inserted a second time. Our TA step log explicitly distinguishes `New Arcs Added (k)` from cases where all peer arcs were already queued.
- **Interactive Game Mode (Bonus §3.2)**:
  - Validates **every entered digit** on two levels:
    1. **Direct Sudoku Constraint Check**: Highlights exact conflicting row/column/box peers with crimson rays.
    2. **Solvability / Dead-End Check**: Runs CSP solvability verification so even conflict-free wrong numbers that lead to an unsolvable dead-end are flagged immediately.
  - Includes **Smart AC-3 Logical Hints** (explaining forced singletons or MRV deductions), **Pencil Notes (`N`)**, **One-Click AC-3 Domain Notes**, **Undo / Redo**, **Game Timer & Mistake Counter**, and **"Let AI Finish From Current Board"**.
- **Creative PySide6 Studio Visualization**:
  - Live $\{1..9\}$ micro-candidate matrices inside every unassigned cell.
  - Animated `QPainter` Bezier directed arc rays ($X_i \to X_j$ and newly queued $X_k \to X_i$).
  - Full time-travel debugger playback bar synced bidirectionally with both the **TA AC-3 Step Log** and the **Search & Inference Tree**.
