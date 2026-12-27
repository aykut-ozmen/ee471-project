# AI Usage Statement

PowerFlow IQ, EE471 term project, 2026–2027 Fall. Aykut Özmen, 2516771.

**Tool:** Claude (Anthropic), including the models Claude Opus 5.5 and 5.6.

**Purpose:** explaining power system theory and Python; writing, testing and reviewing code; writing the documentation; working out the final evaluation case and preparing its slides.

**Extent:** most of the code in this repository was written by Claude.

| Part | Who did it |
|---|---|
| Per-unit conversion; line, transformer and shunt models; bus data; mismatch and Jacobian formulas; Jacobian sparsity pattern; voltage update; total losses; power injections; bus results table | Me, following Claude's explanations and filling in code skeletons it wrote |
| The rest of the code: reading and saving cases, islands and bus types, generator Q limits, input checks, branch flows, sensitivities, N−1 and load sweeps, comparison, reports and the user interface | Claude, to my requirements and design decisions |
| `code/README.md`, User's Manual and session logs | Claude |
| Final evaluation (black start): energisation trees, generator dispatch, case files, tree diagrams, slides and speaker notes | Claude, using PowerFlow IQ. I decided which plan to present and what the slides cover, and ran the energisation process of each island manually |

The session logs in `docs/Claude sessions` list Claude's changes of 17–19 December file by file. The files in `cases/json/blackstart/Kadir's work` are my partner's and are not covered here.

**Verification:** the program's results were compared with the reference results of the five course cases, and with pandapower, PowSyBl and NovaSIM. Claude wrote and ran most of these checks. I ran the self-checks of the core modules and a full test script on my own computer.

This statement was also drafted by Claude.
