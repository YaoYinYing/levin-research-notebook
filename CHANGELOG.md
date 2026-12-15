# Changelog

All notable changes to this project will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.0.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

Entries are written for the two readers the plugin actually has: an agent driving the tools and a
person reading a delivered report. Only changes that alter a rejection, a default, an output or a
contract appear here; internal refactors do not. Scopes name the module that owns the behaviour:
`Records` (`notebook.py`), `Tools` (`plugin_spec.py`), `Report` (`reporting.py`), `Units`
(`units.py`), `Bibliography` (`bibtex_index.py`), `LaTeX` (`latex_export.py`), `Skill` (`skills/**`),
`Docs`, `CI`, `Tests`.

Every entry is checkable. `0.10.4` onward come from `git log`; earlier ones were reconstructed from
the packaged artefacts in `dist/` (each `.levin-plugin.tgz` carries the source, the skill and the test
suite of that release, which is where the test counts come from). Where only a coarse statement is
supportable, the entry stays coarse rather than guessing.

Versions `0.8.x` never existed, and `0.11.8` was committed but never packaged — its content is
recorded under `0.11.9`, which is the release that shipped it.

```text
## TEMPLATE
### Added

### Changed

### Fixed

### Removed

```

## [Unreleased]

## [0.28.1] - 2026-12-15

- **Remote finalize.** On a Remote deployment the Host refuses to return a symlink, so finalize now skips symlink creation there and writes `levin_report/README.md` listing the same figures and reports as relative paths. The record, figures and `report.pdf` are written either way.

## [0.28.0] - 2026-12-12

- **Deployment.** Declare `remote_ssh=True`. A runtime only ever sees one filesystem, so the honest
  rule is "deploy it where the workspace lives" rather than "local only": a local deployment cannot
  write a Remote project, and a Remote deployment cannot write a local one. Both are now supported,
  which closes the situation that forced records to be hand-written.
- **Skill.** Say what to do when the tools are unavailable: do not hand-write the manifest. State the
  unverified parts and fix the deployment first.

## [0.27.1] - 2026-12-07

- **Report.** `\figure{id}` written inside a sentence is now the same reference as `\fig{id}`: it prints 图 N and places the plot after that sentence. It used to be neither expanded nor rejected, so it reached the delivered PDF as literal source text.
- **Reader copy.** The implementer is rendered from the record's `kind` and `model`, so an agent run reads `Agent（name, 模型 …）` instead of looking like a person's work.

## [0.27.0] - 2026-12-07

- **Report.** A successful finalize refreshes `levin_report/`, a directory of symlinks to the registered figures and every delivered report, with `latest.pdf` and `latest-<experiment>.pdf` labels. The record stays content-addressed; this is only a readable way in.
- **Safety.** Dated report links are never replaced, so an earlier delivery stays reachable after re-finalizing; only the `latest` labels move. A name already holding a real file is left untouched.

## [0.26.1] - 2026-12-07

- **Audit.** Fingerprint workspace content instead of the observation time, so two audits of an unchanged project return the same `snapshot_sha256` and an empty change list. Notebook lock files are no longer reported as modifications.

## [0.26.0] - 2026-12-03

- **Tools.** Add project opt-in, stable task/session allocation, declared output path checks and persisted local/remote metadata audits. Preserve existing project instructions and experiment records.
- **Skill.** Begin recording before scientific execution and review file placement at result and handoff boundaries.
- **Docs.** Define host integration and local/SSH acceptance requirements. Capability responses distinguish project instructions, declared-path checks and caller-reported remote observations from host enforcement.

## [0.25.0] - 2026-12-02

- **Report.** Author a reader brief at finalize, or publish selected delivered snapshots together. The reading copy has a TL;DR, time interval, evidence-backed findings, limitations, and local Benchling attachments. A separate provenance receipt and the detailed archive retain machine records.
- **Figures.** A selected CSV drives both the result table and an editable PowerPoint chart. Registered images are checked against their snapshot before copying. The bundled plotting helper supports report and slide sizes.

## [0.24.0] - 2026-11-30

Figures in three real reports disagreed on colour, and one encoded keep-vs-reject as orange-vs-green.
Both are defects a reader meets before any science: the same thing looked like two things, and a
colour-blind reader could not separate a retained site from a rejected one.

### Added
- Report:
  - `palette_role(role)`, `PALETTE`, `DATA_ROLES`, `OPPOSED_ROLES`, `CONTEXT_ROLES`,
    `NEEDS_SECOND_CUE` — colours as semantic keys, so one entity keeps one colour across a report.
    The four data roles are separable on colour alone under deuteranopia, protanopia and tritanopia;
    `accent`/`signal` are documented as needing a second cue and `neutral` as context-only, because
    seven roles with every pair separable is impossible.
  - `simulate_cvd(rgb, kind)` with the Machado (2009) matrices, calibrated by a test against known
    pairs.
  - `colour_audit(image)` — dominant colours, per-pair separation retained under each deficiency and
    luminance gap; skips axes greys, recognises continuous ramps, and reports `review` only when
    meaning rides on a hue that collapses.
  - `check_continuous_scale(name)` — `RdYlGn` keeps 6% of its separation under deuteranopia and
    `Spectral` about 46%, so a ramp needs checking too; unchecked names return `safe: None`.
- Records:
  - `validate` audits every registered figure with `colour_audit` and warns, naming the worst pair
    and how much separation survives.

### Fixed
- Report:
  - an earlier approximation of the CVD matrices left red and green 0.49 apart, i.e. it reported a
    known-confusable pair as fine. The calibration test exists because of that.

## [0.23.1] - 2026-11-30

### Fixed
- Records:
  - Re-registering changed `input` evidence is rejected just like changed `raw` evidence, preserving
    the evidence behind existing conclusions. Neither role can lose its recorded checksum when a
    file disappears or becomes too large to hash.
  - Accepted figures must be live local PNG/JPEG files whose checksums were verified within the
    validation budget. Unsupported, retired, external, unchecked or changed figures block finalization;
    a figure changed after validation fails rendering instead of being silently omitted from the PDF.
  - Excluding an artifact or run no longer produces a false duplicate-ID error. Duplicate IDs are
    still checked across the complete record, including excluded entries.
- Knowledge:
  - Shared ancestors in a derivation graph no longer count as a cycle; genuine back-edges still do.
- Docs:
  - Updated the module map, test setup, and caller recovery instructions for input and figure checks.

### Tests
- 254 cases (247 + seven regression cases for evidence refresh, accepted-figure delivery, exclusions
  and shared knowledge ancestors). All passed locally on macOS; no new multi-host validation claimed.

## [0.23.0] - 2026-11-30

Figure numbers could not be re-arranged. A real report printed 图 1 over a caption that still said
"Fig. 3", because numbering followed page order and the author had no way to declare the intended one.

### Added
- Report:
  - `visualization.figure_order` fixes the narrative sequence regardless of which page a plot lands
    on. Entries are artifact ids, or `{id, label}` when the author's scheme is lettered — a paper's
    Fig 2a / 2b cannot be expressed as 1..N.
  - `render_report(..., numbering="declared"|"appearance")`; appearance stays the default, so an
    existing record renders exactly as before.
- Records:
  - `audit` reports `caption_self_labelled` when a caption starts with its own figure number that
    `figure_order` does not declare — the printed 图 N and the text inside the caption then disagree.

### Fixed
- Records:
  - `figure_order` entries that are not declared figures are rejected, naming the offender.

## [0.22.0] - 2026-11-30

Asked where the Claude Science components were. They were installed but absent from the catalog, which
had only ever listed figure tooling.

### Changed
- Capability:
  - the catalog now covers the real inventory: 39 components over 12 intents, including structure
    prediction (alphafold2 / boltz / chai1 / esmfold2 / openfold3), protein and sequence design
    (proteinmpnn / ligandmpnn / solublempnn), docking (diffdock), MD (amber-md /
    gromacs-enzyme-md / campaign), genomics and single cell (borzoi / evo2 / scgpt / scvi-tools),
    literature (literature-review / pdf-explore / paper-review), environment setup
    (compute-env-setup / remote-compute-ssh / remote-compute-modal / revocompute) and presentation
    (diagram-design / high-signal-communication).
  - `source` distinguishes three provenances honestly: `adapted_from: Claude Science` (came from that
    client's component set, now under Levin's skills directory — content equality not checked per
    component), second-party repos with their own licence, and `built_in` for what was verified in the
    app bundle.

### Fixed
- Capability:
  - intent detection returned at most three intents, so a record that both predicted structures and ran
    MD could lose one to a tie-break between equal scores. It now returns four.

## [0.21.1] - 2026-11-30

### Fixed
- Capability:
  - four components recorded an unknown origin as `source.type: "adapted_from"` with the value
    `"unrecorded"`, which contradicted the documented rule that `unrecorded` is a source **type** and
    made `type == "unrecorded"` match nothing. `pymol-visualization`, `baoyu-dataviz`,
    `paper-narrative` and `humanizer` now use `{"type": "unrecorded", "value": ""}` and keep their
    note explaining what was checked. Filtering by origin now actually works.

## [0.21.0] - 2026-11-30

The catalog grew the fields a record actually needs to be reproducible, and lost one that duplicated
what intents already express.

### Added
- Capability:
  - per component: `source {type, value, note}` where type is `github_repo` / `adapted_from` /
    `built_in` / `unrecorded`; `keywords`; `tag {type, value}` with `version` / `tag` / `commit` /
    `branch` / `unrecorded`; `depends_on`; `combine`.
  - `unrecorded` is a first-class source: guessing an origin is worse than admitting it is unknown,
    because a record citing the component inherits the claim. Every uncertain entry says what *was*
    checked in its note.
  - `humanizer` for text-type records, plus the `text_composition` intent that recommends it, and the
    built-ins actually verified in the app bundle (`pdf`, `levin-molstar-macro-creator`).

### Changed
- Capability:
  - `substitutes` removed from components. Substitutability was already expressed by each intent's
    `required_any` groups; the per-component key duplicated it and could disagree with them. The
    `substitute` **tier** is still computed at plan time from installed members of those groups.

### Fixed
- Capability:
  - the validator now rejects `depends_on` / `combine` that name a component the catalog does not
    define — the dangling `humanizer` → `levin-figure-reviewer` reference it caught on the first run is
    why that component is now in the catalog.

### Tests
- 241 cases; the catalog-edit test now exercises the v2 field set.

## [0.20.0] - 2026-11-30

The capability catalog stopped being code. Adding the viewer your lab actually uses should not mean
forking the plugin, and editing an installed package is pointless — the cache is replaced on upgrade.

### Changed
- Capability:
  - the catalog and intent profiles moved from `capabilities.py` into
    `mcp/runner/capabilities.default.json`, and the **working copy** lives at
    `<workspace>/levin_notebook/capabilities.json`, seeded from the default on first use and never
    overwritten afterwards.
  - the plan reports `catalog.path` and `catalog.seeded`, so a caller can tell a first run from a
    steady state and knows exactly which file to edit.

### Fixed
- Capability:
  - a hand-edited catalog now fails with the file path and the reason instead of a traceback: invalid
    JSON reports the parse error, and a reference to an undefined component is rejected with the
    offending id rather than surfacing later as a mysterious "missing" entry.

### Tests
- 241 cases (237 + seeding, edit-changes-plan, broken-JSON and dangling-reference diagnostics).

## [0.19.0] - 2026-11-30

Records now declare what they need before they start, instead of discovering a missing viewer halfway
through. This is also the answer to "should the figure skills be vendored?" — no: they are declared as
capabilities, probed, and installed only with consent.

### Added
- Records:
  - `research_record_capabilities` — reads the record's own words, detects intents (molecular
    visualisation, MD, quantitative analysis, figure/report delivery, literature), and returns a tiered
    plan: `required` / `recommended` / `substitute` / `optional`, each with installed-or-missing status.
    Read-only; it proposes and never installs.
  - `research_record_confirm_capabilities` — the consent record: `mode` (`required_only` /
    `recommended` / `conservative` / `custom` / `cancelled`), `confirmed_by` (mandatory), the exact ids
    to install with their tiers, and the probe roots used.
  - §4 材料 renders 需求意图 and 组件安装决策 (mode, install set, who confirmed).
- Catalog:
  - `mcp/runner/capabilities.py` — components with the intents they serve, substitutable alternatives,
    and intent profiles that return the terms they matched, so a proposal is explainable.
  - substitutable groups: any installed member satisfies a requirement, and the alternatives surface as
    `substitute` — which is what `conservative` mode falls back to.

### Changed
- Records:
  - `validate` re-probes the agreed components: a `required` one that is still absent is an error, a
    recommended one a warning, so "we agreed to install X" cannot quietly become "we never did".
  - `finalize` warns when no capability decision was recorded at all.

### Fixed
- Capability:
  - intent matching no longer treats a single ambiguous token as mandatory. `系综`/`ensemble`/`模拟`
    describe conformer ensembles as well as MD, and matching them made a pure structure analysis demand
    a GROMACS runner; MD now needs MD-specific terms, and `required` needs at least two hits.

### Tests
- 237 cases (229 + eight for the plan, the tiers, consent, and the absent-but-agreed blocking).

## [0.18.2] - 2026-11-20

### Fixed
- Docs:
  - `docs/figure-skills.md` overstated its evidence. It said the `figure-style` prose appears "verbatim"
    in four repositories; fetching `aipoch/open-science`'s own `SKILL.md` shows a near-identical but not
    identical file, and only that one publisher was checked at source. The record now states exactly
    what was verified (aipoch = Apache-2.0, fetched) and what was not (two listings presenting the same
    checklist as MIT, seen in search results only). A licensing record must not be stronger than its
    evidence.

## [0.18.1] - 2026-11-20

A provenance question with a licensing answer: should the three figure skills be vendored into this
repository? They are documented as external dependencies instead.

### Changed
- Docs:
  - `docs/figure-skills.md` records what the figure roles actually depend on and why none of it is
    copied here: the `figure-style` / `figure-composer` prose is published verbatim by at least four
    repositories under **both Apache-2.0 and MIT**, so authorship is not establishable, and both are
    host-kernel-dependent (`import host`, `kernelSkillIds`); `scientific-figure-making` is verifiable
    (`ChenLiu-1996/figures4papers`) but **CC BY-NC 4.0, non-commercial**, which would attach that
    restriction to the whole package.
- Skill:
  - `levin-figure-composer` now states each dependency's licence status and says explicitly what to do
    when none is installed: fall back to plain matplotlib plus this plugin's own plotting policy, and
    still register the figure with full provenance. A missing skill must never mean a missing figure.

## [0.18.0] - 2026-11-20

A record could carry figures, but nothing made them happen, and nothing checked whether anyone but
their author could read them. Analysis ended up as numbers plus prose that a reader had to take on
trust.

### Added
- Records:
  - `audit` now flags `no_visual_summary` (conclusions with no figure a reader could check),
    `self_reviewed_visualization` (`visualization.reviewed_by` is the implementer) and
    `visualization_declared_unnecessary` (visualization declined while the record asserts several
    conclusions).
- Skill:
  - `levin-figure-composer` — per-step decision of *what* to draw and at which grade, routed by
    destination to `figure-style` / `figure-composer` / `scientific-figure-making`, with the rule
    that a figure must name the sentence a reader can check against it. Encodes figure-style's own
    boundary: exploratory plots are drawn plainly, not to publication spec.
  - `levin-figure-reviewer` — an independent legibility review: font floor, clipping, legend
    occlusion, colour-blind and greyscale readability, label economy, caption completeness, figure
    numbering and in-text pointers. Report-only, graded blocking/major/minor.

### Changed
- Skill:
  - the runtime skill now names five roles and says which two the working agent drives itself
    (authoring the figure) and which three must be independent workers.

### Tests
- 229 cases (226 + no-figure, self-review, and independent-review acceptance).

## [0.17.0] - 2026-11-20

Three roles, deliberately separated by what each can be trusted to judge. The agent that produced a
record cannot credibly audit or review it, so only the mechanical part became code.

### Added
- Records:
  - `research_record_audit` — a deterministic post-hoc audit across every record and the knowledge
    base: claims (`observation`/`conclusion`/`conditional`) that cite no evidence, scripts never
    executed by any run, raw/input evidence nothing consumes, figures with no in-text pointer,
    `success` with no rendered report, quantities that fail the blocking unit checks, and knowledge
    entries whose cited experiment is gone. Findings carry `severity` (error/warning/info) and
    `code`, and are sorted so the report is diffable between runs.
  - its own return says what it is not: whether a conclusion *follows* from its evidence is
    judgement, and belongs to a separate reviewer.
- Skill:
  - `levin-record-reviewer` — an independent reviewer's brief: four questions per claim (which
    evidence, does its scale cover the claim's strength, is there a competing explanation, when does
    it stop holding), severity grading, and a hard rule to report only and change nothing.
  - `levin-research-advisor` — an independent advisor's brief: current state as three lists
    (established / needs strengthening / refuted), the bottleneck question, and 1–3 next steps that
    each carry hypothesis, action, falsifiable criterion and cost, plus what to stop investing in.

### Changed
- Skill:
  - the runtime skill names all three roles and states that `research_record_audit` runs before a
    review, so a reviewer never re-derives what code already checked.

### Tests
- 226 cases (222 + four for the auditor, including one that pins its own limits).

## [0.16.0] - 2026-11-20

A record could say which software and which host produced it, but not which **skills** did. Skills get
updated, split and retired, so "how this was made" was not reproducible from the record alone — and a
reviewer could not tell whether a method came from a portable skill or a project-local one.

### Added
- Records:
  - `finalize(skills=[{name, scope?, version?, note?}])`. `scope` is `bundled` / `global` / `project` /
    `plugin`, so a reader can see whether the method transfers; `version` pins what was actually used;
    duplicates are collapsed.
- Report:
  - §4 材料 gains a 使用的技能 row, plus one bullet per skill that carries a note.

### Changed
- Records:
  - `skills` follows the same omit-means-keep rule as every other finalize field: a later finalize that
    only adds artifacts does not erase them.

### Tests
- 222 cases (219 + rendering, omit-means-keep, and scope validation).

## [0.15.1] - 2026-11-20

### Fixed
- Knowledge:
  - `research_knowledge_query` rejected `kind: "lesson"`. The kind vocabulary is declared twice —
    once in `knowledge.py` and once per tool schema — and only the entry schema had been updated, so
    the new kind was accepted when writing but impossible to filter on. Found while verifying the
    deployed build, not by the suite.

### Added
- Tests:
  - a vocabulary guard that compares every `kind` enum in `plugin_spec.py` against `KINDS`. A kind the
    library accepts but a tool schema rejects is invisible to unit tests and fatal across the MCP
    boundary, which is exactly how this shipped.

### Tests
- 219 cases (218 + the drift guard).

## [0.15.0] - 2026-11-20

Lessons get a home. Failures were recorded as `failure` checkpoints and then died with their record, so
the next project paid for the same mistake. The other obvious home — Levin's own Lessons — is for how the
agent works, not for how a protocol behaves in a domain, and putting these there pollutes that memory.

### Added
- Knowledge:
  - a fifth kind, `lesson` — operative rather than epistemic: it does not claim what the world is like,
    it says what to do next time. `lesson.trigger` / `symptom` / `remedy` / `still_unclear`, with
    `still_unclear` kept visible so a half-fix cannot read as a fix.
  - `research_knowledge_candidates` lists `failure` checkpoints across every record that no lesson cites
    yet, newest first, with the record title, whether it has a delivered report, and the `lesson_id`
    where one already cites it. Promotion becomes a decision instead of a memory test; leaving a failure
    in its record stays a legitimate choice, because not every failure is a lesson.

### Changed
- Knowledge:
  - a lesson is refused at write time without `lesson.remedy` (a symptom with no remedy is a complaint),
    without `conditions.applies_to` (an unscoped lesson gets applied where it does not hold), and without
    **record** evidence (a lesson must have been paid for; literature cannot supply the receipt).
  - `validate` warns when none of a lesson's cited checkpoints is a `failure` — a lesson with no cost
    voucher behind it is hard to trust later.

### Tests
- 218 cases (210 + eight for lesson rules, rendering, the cost-voucher warning and the candidate scan).

## [0.14.0] - 2026-11-20

A knowledge layer. A record says what happened once; it does not say what is now *known*. Findings
worth reusing outside the record that produced them — a measured relationship, a mechanism, the limit
where a model stops holding, the chain between them — previously survived only as prose inside one
record, and the next project paid for the same dead end again.

### Added
- Knowledge:
  - `levin_knowledge/` beside `levin_notebook/`, partitioned by topic:
    `topics/<topic>/index.json` holds the entries, `catalog.json` and `brief.md` are rebuilt from them
    on every write. A hand-maintained index is the classic way a knowledge base starts lying.
  - four kinds, chosen by **how they fail** rather than by content: `fact` (measured here),
    `conclusion` (follows from facts), `boundary` (where a conclusion stops holding), `derivation`
    (the chain from support to claim, as ordered steps).
  - typed conditions: `applies_to` / `holds_when` / `fails_when`, so a claim carries its own scope.
  - evidence declares `source`: `record` (measured in this workspace) or `external` (literature).
    `basis` is derived from that — `workspace` / `mixed` / `external` / `derived` / `none` — never
    stored, so it cannot drift, and the brief renders priors in a separate
    **先验假设（外部依据，本工作区未验证）** block rather than beside results.
- Tools:
  - `research_knowledge_upsert`, `research_knowledge_query`, `research_knowledge_validate`,
    `research_knowledge_export`. Fifteen `research_*` tools in total.

### Changed
- Knowledge:
  - type rules block at write time instead of storing a mislabeled entry and flagging it: a `boundary`
    without `conditions.fails_when` is a fact wearing a cautionary label, a `fact` cannot rest on
    literature, a `derivation` needs two steps, `confidence: refuted` needs `refuted_by`, and setting
    an entry aside needs `retire_reason`.
  - `validate` re-reads every citation and reports support whose checkpoint was **corrected** or
    **excluded after the entry was written** — the failure that silently rots a knowledge base while
    it still looks pristine — plus broken `derived_from` targets, cycles, asymmetric supersede links
    and a derived file that no longer matches the entries.
  - an id is global and a topic is a shelf: updating by `id` keeps the entry where it lives, and
    `derived_from` may cross topics.

### Tests
- 210 cases (193 + seventeen for typing rules, provenance, rot detection, topic layout, priors and
  the read paths).

## [0.13.1] - 2026-11-13

An independent acceptance round on 0.13.0 passed all four scenarios (pause window in 记录范围,
exclude-keeps-in-manifest, dependency-aware refusals, full lifecycle) and returned seven friction items.
Five were real; this release fixes them.

### Added
- Records:
  - a run may declare `script_id`, the script artifact that executed it. Before this the field did not
    exist, so a figure could never inherit a script from `run_id` alone — the inheritance path the
    skill advertised was unreachable, and the error text told the caller to do something impossible.

### Fixed
- Records:
  - `research_record_exclude` accepts `reference_id` aliases, as every other id field does; the skill
    says "the reference_id is the id you use", and this was the one place it was not true.
  - `restore` no longer erases why the entry was set aside: `exclusion_reason` survives, with
    `restored_at` and `restored_reason` recording the restoration.
  - `index` searches recorded quantities. A record that reports `radius_of_gyration` could not be found
    by that name, which is the number its conclusion rests on.
- Report:
  - an artifact alias prints as 文献 only when it names a bibliography entry; a handle for a local file
    now prints 别名, because calling it literature misleads a reader.

### Changed
- Skill:
  - states that `workspace_dir` must exist before `init` (`mkdir -p`, else `invalid_workspace_dir`).
  - documents both working figure-provenance shapes now that a run can carry `script_id`.
  - states that a rejected `finalize` still writes a blocked snapshot, so `prune_reports` is worth
    calling after a failed attempt.

### Tests
- 193 cases (189 + run script inheritance, alias exclusion, restore audit trail, quantity search).

## [0.13.0] - 2026-11-13

Keeping the recorder out of the record. A session that debugged this plugin while using it wrote the
debugging into the experiment: the record then documented the recorder instead of the science.

### Added
- Records:
  - `research_record_suspend` opens and closes a recording pause. While it is open, `checkpoint`,
    `register_artifact` and `register_run` are refused with `Recording is paused since <time>
    (<reason>)`; `validate`, `finalize`, `index`, `exclude` and the prune tools still work. The reason
    is required, and the report prints every window in 记录范围 — a gap is stated, not silently absent.
  - `research_record_exclude` sets checkpoints, artifacts or runs aside: they leave 实验结果, 材料, the
    artifact table and the run list, and can no longer be cited. Nothing is deleted — the manifest and
    `revisions/` keep the entry, and the appendix table **记录范围：已搁置条目与暂停窗口** names each
    id with its reason. `restore: true` puts it back.
- Tools:
  - ninth and tenth `research_record_*` tools (11 declared in total).

### Changed
- Records:
  - report rendering filters excluded entries at one point — the render entry — so no section builder
    can leak a set-aside observation, artifact or run into the pages.
  - `validate` cross-checks only what the report shows. An excluded entry is neither citable nor
    required to be complete; it also reports a live conclusion that cites excluded evidence as an
    error, because that claim would otherwise look supported while its evidence is invisible.
  - excluding an artifact or run that a live conclusion cites is refused at write time with the
    conclusion named, so the contradiction is caught where it can still be fixed cheaply.

### Tests
- 189 cases (182 + pause, resume, reason guards, exclusion visibility, restore, non-citability, and
  the conclusion guard).

## [0.12.1] - 2026-11-13

Figure placement and in-text citation, reported as "we seem to be writing Microsoft Office": every
plot was collected at one point in 实验结果 and nothing in the prose pointed at it.

### Added
- Report:
  - `\fig{artifact-id}` prints `图 N` and puts the plot directly after the enclosing paragraph, so
    the reference point decides the position. The key may also be the image file's stem.
  - `\figure{artifact-id}` is now idempotent: a figure cited from several entries is placed once, at
    its earliest citation.
- Records:
  - `finalize` emits `\figure{…}` for a figure listed in a checkpoint's `evidence_ids`, so a plot
    cited by an observation lands beside that observation with no extra authoring.

### Changed
- Report:
  - figures are numbered by first appearance in the document, not by registration order. A figure
    cited in passage 3 is 图 1 even if it was the fifth artifact registered; the number is reserved on
    first sight and reused, so reordering the body renumbers correctly.
  - the uncited-figure plate now carries a 图表 heading and, when some figures were placed inline,
    one sentence saying the rest were not cited individually.
  - 材料 (§4) lists `raw`/`input` evidence only; derived tables and figures are results, not materials.
    Above three items the row summarizes and the full list follows as bullets.
  - non-default parameters are summarized and pointed at the appendix 执行溯源 when long. A
    600-character JSON blob inside a table cell was unreadable and looked authoritative while being
    truncated.
- Records:
  - `refers_to` renders as `（见「<标题>」）` using the target's heading. It printed `(see checkpoint-<32
    hex>)` — English boilerplate around an unreadable id — and the evidence label is now 证据 rather
    than `Evidence:` in an otherwise Chinese document.

### Fixed
- Records:
  - `validate` reports figures no body checkpoint cites in one aggregated warning that names the two
    repairs. Eighteen per-file warnings buried the real finding among noise.

### Tests
- 182 cases (175 + placement, numbering, plate, materials and warning regressions).

## [0.12.0] - 2026-11-13

A record-model release driven by a 13-item review of v0.11.10 (one real 95-revision analysis
record) plus five rendering defects found by reading a delivered 52-page PDF.

### Added
- Records:
  - `conditional` checkpoint kind for counterfactual reasoning and falsifiable predictions. It
    requires `refers_to` and accepts no `evidence_ids`, because it has no direct evidence by
    construction; it renders in its own 条件推演与可证伪预测 section instead of being forced into a
    `conclusion` (which required evidence) or a `note` (which renders at the end).
  - artifacts carry `revision` (incremented on every in-place refresh) and `retired`, and a new
    artifact may name `supersedes`. A retired artifact keeps its history and stops producing
    file-existence and checksum errors.
  - `init` resumes by explicit `experiment_id` even when the title or objective wording changed, so
    a parent session can take over work a subagent started.
- Tools:
  - `research_record_prune_revisions` reclaims old revision snapshots, keeping the newest N; copies
    of hand edits (`human-record-*.md`) are never removed. Ninth tool.
- Report:
  - straight double quotes around Chinese become Chinese quotes; quotes inside a code span, a fenced
    block or a JSON parameter stay literal, because rewriting those changes a value a reader copies.

### Changed
- Records:
  - a `note` may now be corrected by a later `note`; it was the most frequently wrong kind and the
    only one that could never be revised.
  - a `note` may no longer replace an `observation`, `method` or `conclusion`. The correction would
    render in the trailing 恢复与备注 while the superseded finding stayed in 实验结果, struck
    through and pointing at nothing.
  - `refers_to` naming a `checkpoint-…` id must exist. It was free text nobody checked.
  - `reference_id` must be unique across artifacts. Two artifacts could share an alias and
    resolution silently returned the first, so a citation pointed at the wrong evidence with no
    error anywhere.
- Report:
  - a changed checksum is graded by role: `raw` and `input` evidence keeps the error, while
    `figure`/`derived` output reports "checksum changed since revision N" as a warning and names
    both repair paths. A regenerated figure is a normal scientific event, not tampering.
  - the hash budget verifies small files first; it used to be spent in manifest order, so one large
    trajectory could consume all 64 MiB and leave every figure unchecked while the record still
    reported valid.

### Fixed
- Report:
  - decode HTML entities: a record is Markdown, where `&lt;160` means `<160`; the entity was printed
    verbatim (8 × `&lt;`, 6 × `&gt;` in one real report).
  - resolve a sub/superscript run as one unit. Per-character resolution produced `κ^-¹`, because the
    missing minus became `^-` while the Latin-1 `¹` stayed a real glyph; a run is now either fully
    drawn or fully caret (`κ^-1`), and `R²`/`Å³` keep their true superscripts.
  - never break a machine-readable token across two lines. Table columns now take a floor width from
    their longest unbreakable token, so an `artifact-…` id stays copyable (37 were split mid-hash).
  - the glyph probe now checks a code block against the faces the renderer actually uses, CJK
    included. Probing code against the mono face alone reported every Chinese character inside a
    fenced block as missing — 55 false warnings on one record while it rendered correctly.
- Records:
  - section 1 no longer reprints the header's 为什么要做 paragraph verbatim; it points at it. One
    real record opened with the same 469-character paragraph twice.

### Tests
- 175 cases (161 + one regression per fix and per new behaviour).

## [0.11.10] - 2026-11-13

### Added
- Skill:
  - `skills/levin-labnote/`, a human-facing skill describing the workflow, installation, usage and
    current limits, alongside the existing agent-facing `levin-research-notebook-runtime`.
- Docs:
  - the README names both skills and says which reader each is for.

## [0.11.9] - 2026-11-10

The release CI signed off. Contains what `0.11.8` committed but never packaged.

### Fixed
- CI:
  - two POSIX-only path regexes (`levin_notebook/experiments/…`, `reports/report-…/`) also match a
    Windows separator.
  - install a TrueType CJK face on Linux: `fonts-noto-cjk` ships OpenType/CFF outlines, which
    ReportLab rejects, so the job installed a font the renderer could not use.
  - resolve `NOTEBOOK_TEST_SCRATCH`, because `/tmp` is a symlink on macOS and an unresolved path
    tripped two assertions; make the concurrency deadline platform-aware on win32.
- Records:
  - read and write text files with an explicit encoding; the default was cp1252 on Windows, so a
    record containing Chinese could not be reloaded.

## [0.11.7] - 2026-11-09

### Fixed
- Records:
  - decode a Windows drive letter as a path, not a URL scheme (`urlsplit` read `D:\…` as scheme `d`).
  - pass `encoding="utf-8"` at every `read_text()`/`write_text()` in the runner.

## [0.11.6] - 2026-11-09

### Added
- Docs:
  - `docs/` as the human-facing design layer with a written placement rule deciding whether a fact
    belongs in the README, a `docs/` page or a skill reference; `why-not-an-eln`, `lifecycle`,
    `manifest-and-report`, `architecture`, `limitations`.
  - `CONTRIBUTING.md` and this changelog.
- CI:
  - `ci.yml` running the suite on ubuntu, macOS and Windows with no `continue-on-error`.
  - `structure.yml`: skill size and link tree, offline link/anchor check, dependency-pin drift,
    plugin-spec dry run, and a Creator-level validation of the published package.

### Changed
- Docs:
  - README rewritten as a front door; duplicated tool-schema prose that had already drifted removed.

### Fixed
- Skill:
  - four factual errors: section 1 reads `purpose` only (it does not fall back to `hypothesis`);
    tables render as a real grid; a multi-line `$$` block is not recognised; math that mathtext
    accepts is rasterised rather than printed.
- Records:
  - `note` and `resume` checkpoints render in the trailing 恢复与备注 section instead of vanishing.

## [0.11.5] - 2026-11-09

### Changed
- Skill:
  - split into a tree loaded by stage. `SKILL.md` had reached 11 989 characters against a 12 000
    ceiling and duplicated `references/limits.md`; it is now a 3 508-character routing entry.
  - `references/report-format.md` replaced by `references/report.md`, plus new `start.md`,
    `evidence.md`, `bibliography.md` and `finalize.md`.

## [0.11.4] - 2026-11-09

### Added
- Records:
  - reference aliases resolve in `input_ids`, `script_id`, `run_id`, `run.id` and `evidence_ids`, not
    only in the field the alias was registered on.
  - `role=deliverable` for the artefact a task hands a human.
  - `index(include_summary: true)` adds per-record counts.
- Units:
  - `molarity` (mol/L, M, mM, µM, nM, pM) and `potential` (V, mV) families; `L` became a real volume
    unit, so `mol/L` parses.
- Report:
  - `validate` reports missing glyphs per codepoint with context before `finalize`, probing prose
    against serif+CJK faces and code against mono separately.

### Changed
- Records:
  - a figure may name only its producing `run_id` and inherit `input_ids`/`script_id` from it.

## [0.11.3] - 2026-11-09

### Fixed
- Docs:
  - the `0.11.2` README still said seven `research_record_*` tools after `prune_reports` shipped.

### Added
- Records:
  - `validate` returns a `reports` block (total / success / blocked / failed / `latest_success` /
    `pending_snapshots`), so "which PDF is the real one" no longer needs a manifest read.

## [0.11.2] - 2026-11-09

Five behaviours found by a real campaign review (8 records, 41 finalizes).

### Fixed
- Records:
  - `finalize` no longer wipes fields you omit: `None` keeps the stored value, an explicit `[]`
    clears it. A second finalize that only added artifacts had been deleting `lessons`/`plans`/
    `results`/`quantities`.
  - `conclusion`, `observation` and `method` checkpoints can be superseded; the original stays
    visible, struck through, naming its correction. A `failure` still cannot.
- Units:
  - an unconventional unit blocks instead of warning, with `unit_acknowledged: true` as the explicit
    escape hatch; an unknown quantity name requires a declared `dimension`.

### Added
- Tools:
  - `research_record_prune_reports` deletes old PDF snapshot folders, always keeping at least one,
    never touching `revisions/` or artifacts, with `dry_run` listing first. Eighth tool.
- Records:
  - `derived_from` records a campaign hierarchy; `validate` warns on an undeclared cross-record
    artifact reference.
  - `quantities.replica` separates three runs from three quantities and blocks a duplicate name per
    replica.
  - `implementer` and `environment_location` can be backfilled on resume but never rewritten.

## [0.11.1] - 2026-11-09

### Fixed
- Skill:
  - tells the agent to choose a font profile from what the report contains and to check
    `preflight.fonts.cjk_available` first; `0.11.0` made profiles resolvable but nothing used them.

## [0.11.0] - 2026-11-09

### Added
- Report:
  - per-report font profiles with cross-platform CJK chains. `resolve_fonts(profile)` returns an
    immutable per-report resolution; fonts had been a module-level mutable dict resolved once per
    process, so two reports with different typefaces could corrupt each other.
  - a host with no CJK face no longer renders Chinese as `[U+XXXX]` silently: `preflight` reports
    `cjk_available` and `report.fonts` records what was resolved.
  - candidate chains cover macOS, Linux and Windows; only `.ttf`/`.ttc`, because ReportLab rejects
    `.otf` CFF outlines.
- Tools:
  - `preflight` reports the renderer, dependency versions and font coverage.

## [0.10.4] - 2026-11-09

### Fixed
- Report:
  - superscript/subscript characters drawn as caret notation are tracked separately
    (`transliterated_codepoints`) instead of being reported as missing glyphs.

## [0.10.3] - 2026-11-09

### Fixed
- Report:
  - sub/superscript glyphs missing from the embedded faces are rewritten (`m⁻¹` → `m^-1`) rather than
    printed as tofu.

## [0.10.2] - 2026-11-09

### Fixed
- Units:
  - dimension formulas use plain caret notation; the Unicode superscript minus (U+207B) existed in no
    text face. `rate`'s preferred unit became `1/s`.

## [0.10.1] - 2026-11-09

### Fixed
- Units:
  - short quantity-name aliases must match the whole name; `k` no longer swallowed `k_times_dt_max`.
  - `unit_scale` issues report as 惯例差异 rather than 需修正.

## [0.10.0] - 2026-11-09

### Added
- Units:
  - dimensional checking (`quantities` on `finalize`): a recorded number carries a unit, a dimension
    and an uncertainty, and a wrong dimension blocks before the conclusion is written.
- LaTeX:
  - standalone `report.tex` next to the PDF as an optional same-source export; it is never compiled
    and the PDF never depends on TeX.
- Report:
  - inline `\figure{id}` places a plot beside its claim instead of only in a trailing figure block.

## [0.9.3] - 2026-11-08

### Fixed
- Bibliography:
  - metadata hygiene from EndnoteTweak: a reference list renders as
    `第一作者 et al, 末位作者, 年, 期刊, 标题, DOI` grouped under "以下文献报道了…", with `[n]`
    continuous across sections.

## [0.9.2] - 2026-11-08

### Fixed
- Records:
  - literature reference rendering and author-name handling.

## [0.9.1] - 2026-11-08

### Fixed
- Records:
  - a flag read helper no longer depends on a previously imported symbol.
- Report:
  - clip over-long table cells without breaking a code span in half.

## [0.9.0] - 2026-11-07

### Added
- Bibliography:
  - `bibtex_index.py` plus `bibtex`/`bibtex_path` on `finalize`, and the `references`,
    `reference_sections`, `citations`, `synthesis`, `search_strategy` fields.
- Records:
  - three record types (`experiment`, `analysis`, `literature_review`) that switch the report's
    middle sections while keeping the numbered spine.

## [0.7.2] - 2026-11-07

### Fixed
- Report:
  - main title renders in the heading face rather than the body face.

## [0.7.1] - 2026-11-07

### Added
- Report:
  - CJK-aware tokenisation and per-glyph font registration, so one paragraph can mix Times, Songti
    and Menlo without tofu.
  - `examples/plot_style.py` as the plotting style the skill tells an agent to use.

## [0.7.0] - 2026-11-07

### Added
- Report:
  - the numbered Chinese section spine (目的 / 策略 / 方法和计划 / 材料 / 结果 / 结论和不足 / 下一步 /
    经验教训 / 空间统计) with numbered subsections, `replica #n` / `retry #n` suffixes and the fact
    table under the header.
  - footnotes and endnotes.

### Changed
- Records:
  - `_specific()` rejects vague failure text (`failed`, `无结果`, `见日志`), enforcing the lab-record
    rule that a failure states what broke.

## [0.6.2] - 2026-11-07

### Fixed
- Records:
  - space usage is reported in human units (B/KB/MB/GB), not raw bytes.

## [0.6.1] - 2026-11-07

### Changed
- Tools:
  - tightens the declared input schemas to what the library actually accepts.

## [0.6.0] - 2026-11-07

The report-format release: the renderer became a real fixed-layout typesetter.

### Added
- Report:
  - tables as a real grid, fenced code blocks with language highlighting, inline code, restrained
    bold/italic, `~~strikethrough~~` with a stated reason, and underline for key data.
  - a page break between the record body and the 工件与溯源 section.
  - `\pagebreak` and a bounded figure pipeline with captions.

## [0.5.0] - 2026-11-06

### Added
- Skill:
  - documents the `uv`-managed `levin_scratch/.venv` the examples run in.

## [0.4.1] - 2026-11-06

### Changed
- Records:
  - remote originals stay remote: raw data is not copied back, processing runs on the host, and only
    lightweight results come back. A remote-sourced entry names `remote_host` + `remote_path`, and
    landing a copy also needs `remote_copy_permission`.

## [0.4.0] - 2026-11-06

### Added
- Records:
  - `source_origin` (`local_original`/`remote_copy`/`unspecified`) with `remote_host`, `remote_path`
    and `remote_copy_permission`; a remote original above 64 MiB is refused even with permission.
  - space usage and its delta, measured against an init baseline.

## [0.3.2] - 2026-11-06

### Fixed
- Records:
  - index search covers run commands, failures, parameters, environments and artifact locations, so a
    script name or a failure reason is findable.

## [0.3.1] - 2026-11-06

### Fixed
- Records:
  - re-registering a raw artifact whose file was absent at first registration refreshes it in place
    instead of appending a duplicate that `validate` then warns about forever.

## [0.3.0] - 2026-11-06

### Fixed
- Records:
  - a blocked `finalize` leaves `execution_status` at `wip` instead of committing a terminal status
    with no PDF.

## [0.2.0] - 2026-11-06

### Changed
- Docs:
  - README rewritten to say what the plugin is for and what it refuses to do.

## [0.1.1] - 2026-11-06

### Fixed
- Report:
  - inline styling no longer drops text at a run boundary.

## [0.1.0] - 2026-11-06

### Added
- Records:
  - stable `exp-<uuid32>` identities, one canonical `manifest.json` per experiment, immutable
    `revisions/`, append-only checkpoints, artifact and run registration by reference, and
    `validate` separated from `finalize`.
  - filelock plus atomic writes, schema validation, and a bounded SHA-256 over registered files.
- Tools:
  - the seven `research_record_*` tools: `init`, `checkpoint`, `register_artifact`, `register_run`,
    `validate`, `finalize`, `index`.
- Report:
  - fixed-layout A4 PDF via ReportLab with an embedded font stack, and the rule that PDF is a
    generated deliverable, never the canonical record.
- Skill:
  - `levin-research-notebook-runtime`, the agent-facing workflow.
