# Known limitations, honestly stated

Two categories, kept apart on purpose: what the code **refuses** (documented for callers in
[`references/limits.md`](../skills/levin-research-notebook-runtime/references/limits.md)) and what
the maintainer **has not verified**. This page is the second category, plus the sharp edges the first
one does not make obvious.

## Never executed on a real host

The font candidate chains name macOS, Linux and Windows paths
([`reporting.py`](../mcp/runner/reporting.py), `_LATIN_SERIF` … `_CJK_SANS`). Here is what has actually
been run:

| Branch | Status | Evidence |
|---|---|---|
| macOS 27.0.1 arm64, Python 3.11.11 | executed, this session | `resolve_fonts('scientific-cjk')` → `cjk_available: true`, faces `Songti.ttc`/`STHeiti Medium.ttc`; the demo renders a 5-page PDF |
| Linux candidate paths (Liberation, DejaVu, Noto CJK, arphic, wqy) | **never executed** | paths exist in the chains only; no Linux host has run the renderer |
| Windows candidate paths (`times.ttf`, `consola.ttf`, `simsun.ttc`, `msyh.ttc`) | **never executed** | same; written from font-file conventions, not from a run |
| macOS without a CJK face | **not executed on real hardware** | simulated by emptying every CJK chain: `cjk_available: false`, `notes` names both roles, and Chinese renders as `[U+XXXX]` — the mechanism works, the real-host case is unverified |
| The `.otf` rejection path | never exercised with an actual CFF font | `_register_once` tolerates `TTFError`; no `.otf` was ever attempted |

A Linux or Windows user is the first person to run those branches. The failure mode is designed to be
loud — `preflight.fonts.cjk_available` and `report.fonts.notes` — but "designed to be loud" is not
"tested".

## Remote and multi-host

- **The runtime must run on the machine that holds the workspace.** `plugin_spec.py` declares
  `remote_ssh=True` since 0.28.0, so the runtime can be deployed to the same SSH device as a Remote
  project and then addresses that project's real paths. A runtime never sees another machine's
  filesystem: a local deployment cannot write a Remote project, and a Remote deployment cannot write a
  local one. Point `workspace_dir` at the real workspace *on that host*, never at a staging copy —
  writes to a copy are lost when the staging directory is cleaned up.
- **`levin_report/` is symlinks only on a Local deployment.** A Remote deployment cannot return a
  symlink to the Host, so there finalize writes a plain `README.md` index of relative paths and
  creates no symlink. Deleting the directory never affects the record either way.
- **Fonts depend on the host.** The report's serif CJK role resolves through a path chain: Songti on
  macOS, `NotoSerifCJK-Regular.ttc` or `uming.ttc` on Linux. A Linux host with only WenQuanYi Zen Hei
  fills the serif role with a sans face, so Chinese text renders correctly but not as a serif; the
  report records the faces it actually used in `fonts` rather than claiming the requested profile.
- **HPC data is supported as references, not as transfer.** `source_origin: remote_copy` records a
  host and a path; the plugin never contacts either. `remote_space` at finalize is a number the
  calling agent measured with `du`, not a measurement taken here.
- **NFS / distributed locking is not claimed.** Mutations take a `FileLock`, which is advisory and
  local. Two processes on two machines sharing a notebook can interleave.

## The test suite's own gaps

Local verification on 2026-11-30: 254 tests passed on macOS using the development requirements and
a resolved scratch path. This includes regression cases for input refresh, accepted-figure delivery,
excluded evidence and shared knowledge ancestors. It does not validate real HPC replay or long-term
research workflows. Test setup still has these requirements:

- **`pypdf` is a development requirement.** Some reporting cases skip without it, while notebook
  delivery tests import it directly and fail. The managed plugin runtime need not ship it; install
  `.github/requirements-ci.txt` in a separate development environment.
- **The suite needs the vendored SDK.** `tests/test_schema_surface.py` imports
  `mcp/runner/plugin_spec.py`, which imports `levin_plugin_sdk` from `.levin-plugin/vendor/`, which is
  gitignored. A fresh clone without `creator compile` fails one test for that reason alone.
- **Scratch overrides must use resolved paths.** On macOS `/tmp` is an alias for `/private/tmp`;
  passing the alias through `NOTEBOOK_TEST_SCRATCH` fails three literal-path assertions even though
  the notebook resolves to the same directory. The default temporary directory avoids that mismatch.

## Renderer limitations

These are behaviours, not bugs, but each has surprised someone:

- **A Markdown table becomes a grid, and long cells are truncated with `…`.** Verified: a 200-character
  cell in a two-column table renders 91 characters plus `…`. The full text stays in `record.md`; the
  PDF is a layout, not a data copy.
- **A pipe line without a separator row is literal text.** `| a | b |` followed by `| just | text |`
  prints as-is. Tables need the `| --- |` row.
- **Multiline display math (`$$` on its own line) is not recognised.** One-line `$$ … $$` renders
  through matplotlib mathtext; the multiline form leaves literal `$` characters in the output.
  Verified against the current renderer.
- **Math is a raster image, so it is absent from the text layer.** It cannot be found by search or
  copied out of the PDF. A page containing `energy $E = mc^2$ done.` extracts as `energy  done.` —
  the image is there, the characters are not. Verified in this session.
- **Literal fallback happens only when the expression is truly unrenderable.** An empty expression
  (`a $ $ b`) raises inside `math_image` and prints as literal `$ $`; a malformed one such as
  `$\frac{1}{$` is accepted by mathtext and becomes an image, so it is *rasterised*, not literal.
- **No `.tex` compilation is attempted or tested.** `report.tex` is generated and never built; no TeX,
  Quarto or Typst binary exists on the machine this was checked on.
- **Complex typography needs an external typesetter.** Edit `report.qmd` yourself and register the
  rendered output as an artifact.

## Record-model limitations

- **`manifest.bibtex_path` is declared in the schema and never written.** Only `bibtex_source` (the
  path or inline text actually parsed) and `bibtex_warnings` are stored. Do not read a `bibtex_path`
  key out of a manifest; it will not be there.
- **There is no unregister.** Artifacts, runs and checkpoints accumulate; re-registering the same
  location+role refreshes in place, but nothing removes an entry.
- **Mutable evidence is not pinned per claim.** `raw`/`input` checksums cannot be replaced, but scripts,
  figures and derived outputs may still refresh under their existing ids. Prior manifests retain the
  old metadata; checkpoints do not store a separate `(artifact id, revision, checksum)` binding.
- **`derived_from` and `implementer` cannot be corrected after `init`** — only backfilled when empty.
  A wrong `implementer` needs a new `task_id`.
- **The supersede path is narrow by design.** `conclusion`, `observation` and `method` can be
  superseded; a `failure` cannot, and a `resume`/`note` cannot be the target of `supersedes`.
- **`validate` cannot fail loudly.** Any internal exception is caught and returned as
  `{"ok": true, "valid": false, "errors": [...]}`, so a bug in validation looks like an invalid
  record.
- **`index` is substring search, not an index.** AND over at most 8 whitespace terms against a haystack
  capped at 200 000 characters per record, no ranking, and a workspace is capped at 10 000 records.

## Scope this page deliberately excludes

What the tools refuse (byte budgets, path rejections, credential-bearing URLs, scratch-resident raw
evidence) is caller-facing and lives in
[`references/limits.md`](../skills/levin-research-notebook-runtime/references/limits.md). The design
decisions behind these limitations — why a filesystem, why no signatures, why references instead of
copies — are in [why-not-an-eln](why-not-an-eln.md).
