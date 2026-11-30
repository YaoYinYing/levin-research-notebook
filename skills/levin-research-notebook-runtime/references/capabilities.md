# Capability plan: what this record needs, and who agreed to install it

A record's needs are not knowable from the plugin alone: an MD campaign needs a runner, a structural
analysis needs a viewer, a figure-heavy report needs figure skills. This module turns the record's own
words into a tiered component list, checks what is actually installed, and proposes an install plan —
but **installing changes the user's machine, so the plugin never does it**. The agent asks, the user
decides, and the decision is written into the manifest.

## The two calls, in order

```jsonc
// 1. right after init — read-only, proposes nothing is installed
research_record_capabilities({
  "workspace_dir": "...", "experiment_id": "exp-…",
  "skill_roots":  ["…/skills"],           // where skills live on this host
  "plugin_roots": ["…/plugins/cache"]     // where plugin deployments live
})

// 2. only after the user has chosen
research_record_confirm_capabilities({
  "workspace_dir": "...", "experiment_id": "exp-…", "agent_id": "agent-a",
  "mode": "required_only", "confirmed_by": "user",
  "install": [], "note": ""
})
```

`skill_roots` / `plugin_roots` are passed in because the host owns the layout. The plugin does not
guess an application-support path — with no roots given, everything is reported `missing`, which is
honest rather than silently wrong on another machine.

## Tiers

| Tier | Meaning |
|---|---|
| `required` | without it the task cannot start, or degrades too far to be worth starting |
| `recommended` | further improves record quality and efficiency |
| `substitute` | already installed, can serve the same role (this is what `conservative` falls back to) |
| `optional` | serves the intent but nothing depends on it |

A group like `(pymol-visualization, levin-molstar-presentation)` is satisfied by **any** member; the
plan names the installed one and reports the alternatives as `substitute`.

**`required` needs a strong signal.** Intent matching is keyword-based and explainable — the plan
returns the matched terms — but a single ambiguous word never becomes mandatory. `系综` covers both a
conformational ensemble and an MD ensemble, so requiring two hits before declaring something mandatory
is what keeps a structure analysis from demanding a MD runner. If you disagree with the tiering, say so
in `note` and pick a different mode; the plan is advice, the mode is the decision.

## Modes — what the agent must ask, and how

Present all five, with the plan's concrete contents, and get an explicit answer before installing
anything:

| Mode | What it installs |
|---|---|
| **默认 `required_only`** | only what the task cannot start without |
| **推荐 `recommended`** | required plus recommended |
| **保守 `conservative`** | nothing; use what is already installed |
| **自定义 `custom`** | exactly the ids the user names |
| **取消 `cancelled`** | nothing, proceed as-is |

Because installing mutates the machine, the question is a permission question: ask it with
`requires_explicit_confirmation: true` and do not treat a timeout or a default as consent. Then install
through the agent's own tooling, and call `confirm_capabilities` with the mode that was actually agreed.

## What the plugin does with the decision

- `confirm_capabilities` records `mode`, `confirmed_by`, `install[]` (with tiers), the detected
  intents, and the probe roots. `confirmed_by` is mandatory: a decision without a person behind it is
  not a decision.
- `validate` re-probes the agreed components. A `required` one that is still absent is an **error**;
  a recommended one is a warning. So "we agreed to install X" cannot quietly become "we never did".
- `finalize` warns when no decision was recorded at all, so a record cannot leave the question open
  by omission.
- §4 材料 renders 需求意图 and 组件安装决策 (mode, what was to be installed, who confirmed).

## Boundaries

- The catalog is a fixed list in `mcp/runner/capabilities.py`; a component it does not know cannot be
  proposed. Extend it there, not by passing ad-hoc ids.
- Nothing here installs, downloads, or executes anything.
- `cancelled` is a legitimate outcome: the record then documents that the work proceeded without the
  recommended tooling, which is exactly the kind of fact a reader may need later.
