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

## The catalog is a JSON file you maintain

```
<workspace>/levin_notebook/capabilities.json     working copy — this is the one you edit
<plugin>/mcp/runner/capabilities.default.json    shipped default, replaced on upgrade
```

The working copy is **seeded from the default on first use** and never overwritten afterwards, because
the plugin cache is replaced on every upgrade: a catalog edited there would silently revert. The plan
returns `catalog.path` and `catalog.seeded` so you can tell a first run from a steady state.

Each component carries:

| Field | Meaning |
|---|---|
| `kind` | `skill` or `plugin` — decides which root is probed |
| `purpose` | one line, shown in the plan |
| `source` | `{type, value, note?}` where type is `github_repo` / `adapted_from` / `built_in` / `unrecorded` |
| `keywords` | for quick scanning; also searched when you filter the plan |
| `tag` | `{type, value}` where type is `version` / `tag` / `commit` / `branch` / `unrecorded` |
| `depends_on` | components this one needs; must exist in the catalog |
| `combine` | complementary components in the same class (used together, not instead of) |
| `serves` | which intents it helps with |

`source` is not decoration: a record that cites a component inherits the claim that the component is
what it says it is. `unrecorded` is a first-class value for exactly that reason — guessing an origin is
worse than admitting it is unknown, and the `note` records what *was* checked.

`source.type: "adapted_from"` with `value: "Claude Science"` is the common case here: those
components came from that client's component set and now live in Levin's personal skills directory.
The note says whether content equality was checked — it usually was not, per component. Two entries are
genuinely third-party and carry their own licence (`figure-style` → aipoch/open-science, Apache-2.0;
`scientific-figure-making` → ChenLiu-1996/figures4papers, CC BY-NC 4.0, non-commercial).

Pass **every** root that can hold a component, or the plan will call installed things missing:

```jsonc
"skill_roots": ["~/Library/Application Support/<app>/skills",   // Levin's own skills
                "~/.claude/skills"]                             // Claude Science's set
```

Substitutability is expressed once, in the intent, not per component: `required_any` groups say "any
member satisfies this". The plan turns an installed member of such a group into the **`substitute`
tier** at run time. There is no `substitutes` key.

To add the viewer your lab uses:

```jsonc
"my-lab-viewer": {"kind": "skill", "purpose": "in-house viewer",
                  "source": {"type": "adapted_from", "value": "lab internal"},
                  "keywords": ["viewer"], "tag": {"type": "unrecorded", "value": ""},
                  "depends_on": [], "combine": ["pymol-visualization"],
                  "serves": ["molecular_visualization"]}
// then reference it from the intent that needs it
"required_any": [["pymol-visualization", "my-lab-viewer"]]
```

A hand-edited file is the expected case, so both failure modes name the file and what is wrong: invalid
JSON reports the path and the parse error, and a reference to an undefined component is rejected with
the offending id instead of surfacing later as a mysterious "missing" entry.

## Boundaries

- A component the catalog does not define cannot be proposed. Extend the catalog, not an ad-hoc id.
- Nothing here installs, downloads, or executes anything.
- `cancelled` is a legitimate outcome: the record then documents that the work proceeded without the
  recommended tooling, which is exactly the kind of fact a reader may need later.
