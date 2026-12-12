---
name: levin-research-notebook-runtime
description: "Maintain scientific experiment records, register evidence and execution provenance, recover interrupted work, and finalize reproducible reports in a filesystem notebook."
---

# Research notebook

Use for computational or experimental scientific tasks whose evidence must survive the conversation.
This is a record-lifecycle pipeline plugin: it records work, it does not execute scientific jobs.

Logical MCP alias `levin-research-notebook__runner`. The runtime reads and writes one filesystem, so
deploy it on the same device that holds the workspace: Local for a local project, the project's SSH
device for a Remote project (both supported since 0.28.0). Never point `workspace_dir` at a staging
copy — writes there are lost. Register HPC/Slurm data as external references.

Remote SSH transfer uses the logical alias `server_name: "levin-research-notebook__runner"`. Each
machine is a separate physical deployment whose name carries the suffix — `runner__local` and
`runner__ssh-<host>` — so list deployments before choosing one; the unsuffixed alias does not identify
a machine. With a Remote deployment, `workspace_dir` is an absolute path **on that host**, and tool
results report the host they ran on.

If the tools are genuinely unavailable (wrong device, no runtime, a stalled install), **do not
hand-write the record**. A manifest typed by hand has no revision chain, no checksums and never passes
`validate`; `finalized` is a `finalize` return value, not a manifest field, so claiming it fails
validation outright. Leave the work as a draft outside `levin_notebook/`, say which parts are
unverified, and fix the deployment first.

## Read only the branch the current stage needs

| Stage | Load |
|---|---|
| What this record needs installed, and who agreed | [capabilities](references/capabilities.md) |
| Project opt-in, before execution, file placement, local/SSH audit | [governance](references/governance.md) |
| First call, resuming, workspace layout | [start](references/start.md) |
| Checkpoints, artifacts, runs, references, remote data | [evidence](references/evidence.md) |
| Human-facing report, Benchling entry, progress slide, or multi-record summary | [write the reader brief](references/reader.md) at finalize or publish |
| Report sections, numbers, math, figures, fonts | [report](references/report.md) |
| Citing papers, BibTeX, reference list | [bibliography](references/bibliography.md) |
| validate, finalize, space accounting, pruning | [finalize](references/finalize.md) |
| Handing figure work to a worker | [visualization brief](references/visualization-agent.md) |
| Reusable facts, conclusions, boundaries, derivations across records | [knowledge](references/knowledge.md) |
| Limits, failure modes, recovery | [limits](references/limits.md) |
| Exact argument shapes | [calls.json](examples/calls.json) |

Do not read the whole tree up front. A record-lifecycle task touches start → evidence → report →
finalize, in that order, and each file is short enough to load when its stage begins.

For an opted-in project, begin with [workspace governance](references/governance.md) before the first scientific command or file write. Resume its returned experiment throughout the task.

## The five stages

1. `research_record_init` — once per task identity; returns `experiment_id` and a scratch directory.
   Pass `experiment_id` to take over work another session started, even if the wording differs.
   Then call `research_record_capabilities` straight away: it reads what this record intends to do and
   returns a tiered component plan. If anything required is missing, ask the user which mode to install
   under (`required_only` / `recommended` / `conservative` / `custom` / `cancelled`) with an explicit
   confirmation, install through your own tooling, and record the answer with
   `research_record_confirm_capabilities`. The plugin never installs anything itself.
2. `research_record_checkpoint` — methods, observations, failures, evidence-linked conclusions, and
   `conditional` entries for counterfactual reasoning (requires `refers_to`, no `evidence_ids`).
3. `research_record_register_artifact` / `research_record_register_run` — the evidence itself.
4. `research_record_validate` — structural validity now plus every gate `finalize` will apply.
5. `research_record_finalize` — for a human report, submit a [brief](references/reader.md) by default. The archive stays available. Then use `prune_reports` /
   `prune_revisions` if needed.

`research_knowledge_*` is the **other** family: it records what is now *known*, not what was done.
Promote a finding into it when it should outlive the record — a measured relationship, a mechanism you
can defend, the limit where a model stops holding, the chain connecting them, or what to do differently
next time. Five kinds exist because they fail differently — `fact` / `conclusion` / `boundary` /
`derivation` / `lesson` — and a hard rule per kind is enforced at write time: a boundary without
`conditions.fails_when`, or a lesson without `lesson.remedy`, is refused. Support is `record` (measured
here) or `external` (literature), and the two are never mixed in the brief. A lesson is operative, not
epistemic: it must also have been paid for by a local failure, and `research_knowledge_candidates` lists
the failures you have not promoted yet.

## Five roles besides yours

This skill drives the work. Four other roles exist because the agent doing the work cannot credibly
audit, review or illustrate itself:

| Role | Judgement it makes | Where it lives |
|---|---|---|
| **auditor** | consistency: checksums, cross-refs, orphan evidence, claims citing nothing, conclusions with no figure | `research_record_audit` — run it, never hand-wave it |
| **reviewer** | does this evidence actually support this claim | skill `levin-record-reviewer`, independent worker |
| **advisor** | what to do next, ordered by information per unit cost | skill `levin-research-advisor`, independent worker |
| **figure-composer** | *what* to draw for this step, at what grade | skill `levin-figure-composer` — this one you drive yourself |
| **figure-reviewer** | can a stranger read the figure and the page | skill `levin-figure-reviewer`, independent worker |

A figure is part of the argument, not decoration: before drawing, name the sentence a reader could
check against it. Route by destination — ad-hoc sanity check plots plainly, a figure that ships uses
`figure-style` (or `figure-composer` for panels, `scientific-figure-making` for a house look). Never
register a figure you have not looked at, and never let `visualization.reviewed_by` be your own name:
the audit now flags both.

Run `research_record_audit` before asking for a review, and hand its report to the reviewer, so a
reviewer never re-derives what code already checked.

## Invariants — these override convenience

- Never invent a result, number, citation or figure. A conclusion needs evidence ids; a failure
  needs a reason, and vague text (`无结果`, `failed`, `error`) is rejected.
- Raw evidence is immutable. Never overwrite an original, work inside `levin_scratch/`, or land a
  large remote original locally without an explicit permission recorded on the artifact.
- Units are checked, never converted. A value you recorded is the value the report prints.
- Nothing is deleted automatically: scratch is retained, revisions are kept, and only
  `research_record_prune_reports` / `research_record_prune_revisions` remove old snapshots, on
  explicit call.
- A regenerated figure is a normal event: re-register the same `(location, role)` and it records
  `revision N+1` with a warning, while changed `raw`/`input` evidence stays an error. To retire an
  obsolete artifact, register its replacement with `supersedes`, or pass `retired: true`.
- Knowledge is not a scrapbook: an entry needs support that resolves to a real record, and a
  conclusion needs a stated scope. Prefer `boundary` when what you actually learned is where
  the claim stops holding.
- The record is about the experiment, not about the tooling. If the session turns to debugging the
  notebook itself, pause recording (`research_record_suspend`), and set any entry that already
  slipped in aside with `research_record_exclude` — never by editing or deleting history.
- `ok` is not completion. Read `finalized`, `report.render_state` and `validation`; a blocked attempt
  leaves a source-only report folder with no PDF.
- You choose `font_profile` from the report's content; see [report](references/report.md#fonts).

## Boundaries

No automatic task hooks or native agent-type installation are claimed; this skill drives the
checkpoints. There is no scheduler — submit compute with Levin/existing tools. If MCP is unavailable,
read `levin_notebook` JSON/Markdown with ordinary file tools or import `mcp/runner/notebook.py`, whose
`Notebook` class is the same code the tools call. `preview: true` validates argument shape only:
never report a preview as a performed experiment.
