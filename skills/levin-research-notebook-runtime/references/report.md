# The report: sections, numbers, figures, fonts

For a human deliverable, include the [reader brief](reader.md) at finalize.

## Section map

The report is a fixed spine with a per-type middle chosen by `record_type`. Empty fields render as
an explicit "not recorded" line rather than disappearing, so a gap is visible instead of silent.

| Section | Filled from |
|---|---|
| Title + `***YYYY-MM-DD HH:MM:SS — YYYY-MM-DD HH:MM:SS***` | `title`, record timestamps |
| Three-sentence summary + fact table | `objective` / `purpose` / `expected_result`, `implementer`, runs, `environment_location` |
| 1. 实验目的 | `purpose` only; when it is empty the section prints 未记录研究问题。 (`hypothesis` feeds the header's 为什么要做 line instead) |
| 2. 实验策略 | `strategy: [{title, text}]` → 2.1, 2.2 … |
| 3. 实验方法和计划 | `method_plan` bullets, then method checkpoints as 3.1, 3.2 … |
| 4. 数据与工具 / 实验材料 | hosts/arch, **raw and input** artifacts (derived tables and figures are results, not materials), script artifacts, `materials`, software versions; above 3 raw/input items the row summarizes and the full list follows as bullets. Non-default parameters are summarized and pointed at the appendix when long — a 600-character JSON blob in a table cell is unreadable and truncates |
| 5. 实验结果 | 5.1 看到了什么 / 5.2 没看到什么 / 5.3 意外与处置 from `results.*` and observation/failure checkpoints; 5.4 量纲与单位核对 from `quantities` |
| 6. 实验结论和不足 | conclusion checkpoints, `interpretation`, `limitations` |
| 7. 下一步计划 | `plans` |
| 8. 经验教训 | `lessons` |
| 9. 数据空间统计 | measured notebook/scratch usage, `remote_space` for HPC hosts |
| 尾注 | `footnotes` |
| 工件与溯源 (new page) | artifacts and runs, digests and paths in code blocks |

`record_type` changes sections 2–6: `experiment` uses the table above, `analysis` reframes the middle
around data and method, `literature_review` around search strategy, reference list and synthesis.
`extra_sections` appends only; it cannot reorder the spine.

Only rendered sections consume numbers, so a record with no strategy has no 2.x at all.

## Quantities and the dimensional check

Every numeric result belongs in `quantities`, not buried in prose:

```text
research_record_finalize(..., quantities=[
  {"name": "rmsd",     "value": 2.1,   "unit": "Å"},
  {"name": "delta_g",  "value": -42.3, "unit": "kJ/mol", "uncertainty": 3.1},
  {"name": "kd",       "value": 4e-10, "unit": "M",      "replica": 1},
])
```

Table 5.4 prints the recorded unit, the canonical unit for that kind of quantity, and the dimension
formula. Severity is deliberate:

| Situation | Effect |
|---|---|
| Wrong dimension (a temperature recorded in `ps`) | blocks finalization |
| Unit missing while the name implies one (`rmsd` with no unit) | blocks finalization |
| Unparsable unit (`furlong`) | blocks finalization |
| Unknown quantity name with no declared `dimension` | blocks finalization |
| Legal but unconventional scale (`kcal/mol` where the notebook uses `kJ/mol`) | blocks unless acknowledged |
| One name in two different scales (`rmsd` in both `Å` and `nm`) | blocks finalization |
| The same name twice for one replica | blocks finalization |

Two escape hatches exist because a notebook default is not always the field's convention:

```text
{"name": "d_attack", "value": 12.0, "unit": "Å", "dimension": "L"}     # domain-specific name
{"name": "delta_g",  "value": -10.1, "unit": "kcal/mol", "unit_acknowledged": true}
```

`dimension` takes a dimension formula (`L`, `M L^2 T^-2 N^-1`, `1`), not a unit — it says what kind of
quantity this is. `unit_acknowledged` says "deliberately this unit", and the row becomes 惯例差异
instead of blocking. Neither converts the value.

Add `replica` for replicates: three trajectories reporting the same `rmsd` stay three rows with an
explicit replica column.

Known families cover length, time, mass, amount, molarity (mol/L, M, mM, µM, nM, pM), temperature,
energy, potential (V, mV), force, force constant, pressure, area, volume, density, rate, velocity,
angle and fraction. Ordinary decades of a family's unit (mV, µM) are conventional and do not warn; a
genuinely different scale does. If a name is not in any family, declare `dimension` rather than hoping.

The checker **never converts or rewrites a value** — it reports and you decide. Omit `unit` only for a
genuinely dimensionless score. A harmonic force constant (`kJ mol-1 nm-2`) and a force (`kJ/mol/nm`)
are different dimensions on purpose.

## Math

Inline `$E_a = 59.5\ \mathrm{kJ\,mol^{-1}}$` and a one-line display `$$ \Delta G = \Delta H - T\Delta S $$`
render offline through matplotlib's mathtext: no TeX installation, nothing leaves the machine. An
expression mathtext cannot render at all (empty, or plain broken) falls back to literal `$…$` text
rather than being dropped. Math is rasterised and therefore not searchable in the text layer; the
surrounding prose is. Put display math on **one** line — a multi-line `$$` block is not recognised and
prints its `$` delimiters literally.

## Figures

Numbering runs by **first appearance in the document**, not by registration order: a reader who
meets a figure in passage 3 calls it 图 1 even if it was the fifth artifact you registered. The number
is reserved the first time the renderer meets that figure and reused afterwards, so reordering the
body renumbers correctly on its own.

| Marker | Effect |
|---|---|
| `\fig{artifact-id}` | prints `图 N` **and** puts the plot directly after the enclosing paragraph — the reference point decides the position |
| `\figure{artifact-id}` | puts the plot here without printing a reference |
| `\figures` | presents whatever the body never cited, under a 图表 heading |

The key may be the artifact id or the image file's stem (`\fig{fig_heatmap_iptm}`). An unknown key
prints a visible placeholder rather than failing the render.

You rarely write these by hand: `finalize` emits `\figure{…}` for a figure listed in a checkpoint's
`evidence_ids`, so a plot cited by an observation lands beside that observation. A figure cited by
several entries is placed at its earliest citation only. What remains — typically figures cited only
by a `note` — becomes a plate at the end of 实验结果, and `validate` reports them in one aggregated
warning, because a plate the prose never points at is a defect the reader cannot fix.

### Colour: roles, not hex codes

Two failures found in real reports: the same entity drawn in different colours across figures (blue
for b1 in one, blue for "charged residue" in another), and one panel encoding keep-vs-reject as
orange-vs-green, which a deuteranope reads as one muddy yellow.

So colours are **semantic roles**, and a caller asks for a role:

```python
from reporting import palette_role, DATA_ROLES, OPPOSED_ROLES
C_B1, C_B2 = palette_role("b1"), palette_role("b2")     # same everywhere, always
C_KEEP, C_DROP = palette_role("kept"), palette_role("dropped")
```

| Role | Meaning | Guarantee |
|---|---|---|
| `b1` `b2` `kept` `dropped` | the four data series | separable **on colour alone** under deuteranopia, protanopia and tritanopia, re-checked by the suite |
| `accent` `signal` | one emphasised series; anomaly/error marks | **needs a second cue** (linestyle, marker, direct label) |
| `neutral` | axes, unlabelled backbone | context only — never a data series |

Seven roles with every pair separable is impossible — green against red collapses for a
deuteranope no matter which hex you pick. The honest design is four guaranteed data colours plus
three auxiliary ones with a documented second cue, rather than a palette that calls itself
accessible and fails on two of its colours.

**Continuous scales are a separate problem.** `RdYlGn` keeps 6% of its separation under
deuteranopia; `Spectral` about 46%. Use `check_continuous_scale(name)` before shipping a ramp:
`RdYlBu_r`, `coolwarm`, `viridis` and `cividis` pass; unchecked names return `safe: None` on
purpose.

`validate` audits every registered figure with `colour_audit` and warns when meaning rides on a hue
difference that collapses. It skips greys (axes) and recognises continuous ramps, so the warning
that does appear is a real one.

### Fixing the order — and sub-panel labels

By default numbers follow page order: the first figure the reader meets is 图 1. That is right for a
lab record and wrong for a paper, where Fig 1 is the first thing you argue no matter which page the
plot lands on.

`visualization.figure_order` overrides it. Entries are ids, or `{id, label}` when the author's own
scheme is lettered:

```jsonc
{"figure_ids": ["artifact-a", "artifact-b", "artifact-c"],
 "figure_order": [{"id": "artifact-c", "label": "1"},
                  {"id": "artifact-a", "label": "2a"},
                  {"id": "artifact-b", "label": "2b"}],
 "reviewed_by": "figure-reviewer"}
```

Then the captions read 图 1 / 图 2a / 图 2b, and an in-text `\fig{artifact-a}` prints 图 2a. A plain
string entry (`"artifact-c"`) is numbered positionally instead.

The trade-off is explicit: declared order can print 图 3 above 图 1, because placement still follows
the sentence that cites the figure. If that bothers you, the prose order is what to change — the
plugin will not silently renumber to hide it.

A caption that carries its own `Fig. 3` is checked against this declaration: matching label, no
complaint; undeclared, `audit` reports `caption_self_labelled`, because the printed 图 N and the text
inside the caption then say different things — which is the first thing a reader notices.

To get a figure next to its claim: cite it in the observation or conclusion it supports, or write
`如 \fig{…} 所示` in a strategy, extra-section or note paragraph. Both are truthful; neither guesses.

Figures are sized to roughly 62% of the printable height and move to a new page rather than being
shrunk below readability. Captions come from the artifact description. Never shrink a figure to make
the layout tidy; let it take its page.

Tables are not numbered: a report carries dozens of them, they are position-bound to the argument
rather than collected, and no in-text reference syntax exists yet. Cite a table by its section
(`见 5.4`) instead.

## Cross-references

`refers_to` renders as `（见「<标题>」）` using the target's own heading. A raw id never appears in the
prose: it is unreadable and unclickable in a PDF. A `checkpoint-…` id passed to `refers_to` must
exist.

## Glyph coverage

`validate` checks the text that will be rendered against the faces the chosen profile actually
resolves, and warns per missing codepoint with a short context snippet. Prose is checked against the
serif and CJK faces, code blocks against the mono face separately — Menlo has `⇒`, so checking prose
against mono passed a character that still printed as tofu. Sub- and superscripts are transliterated to
caret notation and are not reported.

The warning is advisory. `unsupported_codepoints` in the render result stays the authoritative
post-render record. Because checkpoints are append-only, the fix is to reword before finalizing or
supersede the checkpoint, not to edit old text.

## Editable sources

Each report folder holds:

| File | Role |
|---|---|
| `report.md` | authority; regenerated from the manifest |
| `report.qmd` | Quarto wrapper, `execute: enabled: false` |
| `report.tex` | standalone xelatex/lualatex source (article, xeCJK, Times/Menlo) |
| `report.pdf` | fixed-layout deliverable produced by ReportLab |

The shipped PDF never depends on TeX; `report.tex` is for a reader who wants to typeset the same content
themselves. Regenerate rather than hand-edit `report.md` — edits are archived to
`revisions/human-record-*.md` and the view is rebuilt from the manifest.

## The reading directory

A successful finalize also refreshes `<workspace>/levin_report/`, which exists only so a person can
open the right file without reconstructing `exp-…` and `report-…` names:

| Path | Points at |
|---|---|
| `figures/<original name>.png` | the figure file the record registered, unchanged |
| `reports/<date>_<time>-<exp>-<report>.pdf` | one delivered report |
| `latest-<exp>.pdf` | that experiment's most recent delivered report |
| `latest.pdf` | the most recent report in `reports/` |

Everything here is a symlink to a file the record already owns; deleting the directory destroys no
evidence and the next finalize rebuilds it. Dated report links are never replaced — finalizing again
adds a link, so an earlier delivery stays reachable. Only the two `latest` labels move. A name already
occupied by a real file is left alone and the figure is linked under `<exp>-<name>` with a warning.
Where symlink creation is refused (Windows without the privilege), finalize still succeeds and the
warning says the directory was not refreshed.

On a Remote deployment the Host refuses to hand a symlink back, so `levin_report/` then holds a
plain `README.md` listing the same files as relative paths (`mode: "index"`) and creates no
symlinks at all. The record, its figures and `report.pdf` are unaffected either way.

## Fonts

The renderer never asks the user to pick a typeface. It resolves a **profile** — a named typographic
intent — against the faces installed on the host, and records what it used.

| Profile | Body (Latin + CJK) | Use when |
|---|---|---|
| `scientific-cjk` (default) | Times + Songti serif | Chinese body, English terms, formal record |
| `cjk-sans` | Times + Heiti sans body | Dense technical brief with many short sections |
| `latin-only` | Times + Songti fallback | English report with a little Chinese |

Choose by content, not preference. `auto` resolves to the default.

Two host facts matter. A missing CJK face is **silent in the PDF but loud in two places**:
`preflight.fonts.cjk_available` before rendering and `report.fonts.notes` afterwards — check the first,
because when it is false Chinese becomes `[U+XXXX]` regardless of profile. Second, only
TrueType-outline files (`.ttf`, `.ttc`) are usable; ReportLab rejects `.otf` CFF outlines, which rules
out most Source Han and Noto CJK OTF builds, so the candidate chains carry several platform spellings
instead of one expected name.

Code fences get Menlo (or a platform monospace) with keyword/string/comment highlighting — tag the
fence with its language. Figure text is drawn by matplotlib in Arial + Heiti; captions use the body
faces.
