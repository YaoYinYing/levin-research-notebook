# Figure skills: dependencies, not vendored code

The plugin's figure roles route to three skills it does **not** own and must not contain. This file
records why, so the decision is not re-litigated from memory later.

## The three, and what the plugin expects of them

| Skill | Role in this plugin | Provenance | License status |
|---|---|---|---|
| `figure-style` | one shipped figure: `apply_figure_style()`, label economy, colour threading, render-then-verify | **not establishable** (see below) | the same text is published as Apache-2.0 *and* MIT |
| `figure-composer` | multi-panel figure carrying one claim; per-panel fan-out, adversarial composite review | **not establishable** (same pack as `figure-style`) | same conflict |
| `scientific-figure-making` | figures4papers house look for matplotlib | verifiable: `ChenLiu-1996/figures4papers` | **CC BY-NC 4.0 — non-commercial** |

`levin-figure-composer` (this plugin's routing skill) decides *what* to draw and *at which grade*, then
hands off to one of these. None of them is a dependency of the plugin's runtime: the plugin never
imports or executes them, and `mcp/runner/` does not reference them.

## Why they are not vendored

**1. Authorship of `figure-style` / `figure-composer` cannot be established.**
The same checklist — same section numbering, same `apply_figure_style()` / `focal_palette()` /
`strip_with_median()` helper names — circulates under **two different licences**:

- `aipoch/open-science` publishes it as **Apache-2.0** — verified by fetching
  `resources/skills/figure-style/SKILL.md` from that repository (200, frontmatter `license: Apache-2.0`).
- Two public listings (`PKU-YuanGroup/openai4s`, `Boom5426/Nature-Paper-Skills`) present the same
  checklist as **MIT** — seen in search listings only, not fetched at origin.

The installed copy is *not* byte-identical to the aipoch one (different description text, and aipoch
adds an image-generation paragraph), so it cannot be pinned to that publisher either. Whichever copy
is installed, its own frontmatter is a declaration, not proof of authorship. Vendoring it would put
code of unattributable origin into a repository that claims a specific licence.

**2. Both are kernel-dependent.**
Their `kernel.py` starts with `import host` and their SKILL.md tells the caller to pass
`kernelSkillIds`. They are written for a host kernel that injects the helper functions; a plain
Python environment has to `exec(open("kernel.py").read())` first. Copying them into a plugin whose
runtime has no such kernel would ship code that is never executed and cannot be maintained here.

**3. `scientific-figure-making` is non-commercial.**
Its LICENSE file is CC BY-NC 4.0 and its Attribution section says "Non-commercial use; credit the
original author when reusing the scripts." Embedding it would attach a non-commercial restriction to
this repository and to anything downstream that installs the package. That is a licensing decision
for the owner, not a packaging detail.

## What the plugin does instead

- `levin-figure-composer` names the three by name and states their licence status, so a run knows it is
  calling an external skill and which grade applies.
- If none of them is installed, figures are still produced: plain matplotlib plus this plugin's own
  plotting policy (scalar → table, 1D ordered → line, 1D unordered → bar with raw points, 2D →
  heatmap, semantic-zero colour anchors). The figure still gets registered with full provenance.
- `research_record_audit` never depends on these skills; it checks that conclusions have *a* figure and
  that the figure is cited, not how it was drawn.

## If you want them inside the repository

Then it is a deliberate licensing choice and should be recorded as one: vendor only what the licence
allows, keep the upstream `LICENSE` file and attribution next to the copied files, and state clearly
in the changelog what was embedded and under which terms. For `scientific-figure-making` that would
make the whole package non-commercial.
