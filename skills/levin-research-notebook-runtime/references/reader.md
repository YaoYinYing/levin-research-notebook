# Writing the reading copy

For a human-facing experiment record, pass a `brief` to `research_record_finalize`. Its primary PDF and Markdown are the reading copy. The detailed archive has its own paths. To report on existing work, call `research_record_publish(workspace_dir, sources, brief)`, selecting one delivered report ID per experiment. Both routes export the same editable Markdown, local attachments, PDF with a navigable outline, editable progress slides and provenance receipt.

## Write while the experiment is fresh

At init, record the question, who is doing the work and the comparison that could answer it. During work, checkpoint an observation when a result, failed control or changed method affects interpretation. Register exact commands, run IDs, software, hashes and retries through the run/artifact tools. A retry belongs in the reading copy if it changed the samples, method or inference. A failed or inconclusive experiment can have a valuable reading copy.

At finalize, read the current corrections, relevant data and methods. Write the brief in the record's language. No editing service is needed.

| Field | What the reader needs |
|---|---|
| title, question | Name the actual system and the question being decided. |
| period | Known experiment start and end as ISO timestamps with offsets. Omit when unknown. The plugin then labels the interval from record creation to selected snapshot as 记录时段. |
| tldr | State the finding, the comparison that matters and what changed. Two sentences usually suffice. |
| method | Identify samples, controls and the unusual choices needed to interpret the result. Distinguish biological and technical replicates. |
| sections | Order the findings by how they answer the question. Each heading names its finding. Give each section the evidence IDs that support its text. |
| limits, next_step | State a specific missing measurement or alternative explanation. If relevant, name the next comparison and the decision it informs. |

“已完成系统分析，为后续工作奠定了基础” tells the reader about effort. Write the observation: “固定比较残基后，设计组的重复预测比野生型更分散。我们撤回了进入湿实验的建议。” Follow with the measured values, units, sample sizes and the limits on this interpretation. Preserve null results. An author may report a qualitative observation without inventing a number. Distinguish predictions from measurements and a recommended experiment from one already run. Re-read the TL;DR and headings alone: do they convey what happened?

Keep changed conclusions and the reason in the reading copy. Cite the correcting checkpoint. The full supersession chain belongs in the archive. The tool resolves evidence at the selected revision. It checks references and numeric chart values; scientific interpretation and the wording of claims remain the author's responsibility. For project summaries, explain which experiment supplied another's samples and which findings use different constructs or endpoints.

## Figures and comparisons

Choose a figure where seeing the pattern changes the interpretation. One or two exact measurements can be stated in prose. For trajectories retain order, for replicate distributions show points where available, and for structure comparisons use the same camera, scale, atom definitions and colour mapping. Keep a single visual question per panel. Include units, sample denominator, reference condition and uncertainty definition where relevant. A missing uncertainty estimate must not become an invented error bar.

Use the bundled `scripts/plot_style.py` (relative to this skill) with `apply_plot_style("report")` or `apply_plot_style("slide")`. Export a vector master where appropriate and a PNG for embedding. At final size check axes, labels, scale, crop and legend. Use direct labels or a second encoding if colour alone is ambiguous. Preserve the original figure and cite the accepted PNG/JPEG ID. The reader places the author's caption beside the image. For numeric group comparisons, use the registered CSV directly.

```json
{
  "title": "对照与处理组的信号复核",
  "question": "处理后信号幅度是否改变？",
  "tldr": "处理组信号较高。仅有一次运行，还需独立重复。",
  "method": "两组使用同一仪器与采样时间，取末次读数。",
  "sections": [{
    "heading": "同一次运行中，处理组的末次读数更高",
    "text": "两组按相同时间点比较。此处的差值只描述这一轮运行。",
    "evidence_ids": ["<current observation id>"],
    "comparison": {
      "artifact_id": "<registered local table id>",
      "value_column": "signal", "unit": "mV", "series_column": "condition",
      "series": [{"key":"control","label":"对照"},{"key":"treated","label":"处理"}],
      "rows": [{"label":"末次读数","where":{"time":"final"}}],
      "caption": "末次采样的信号幅度，每组一次读数"
    }
  }],
  "limits": "本轮只有一次运行，无法估计运行间变异。",
  "next_step": "独立重复相同的两组测量，再决定是否扩大采样。"
}
```

Replace example IDs with actual evidence. Each selected CSV cell must resolve to exactly one row and a finite value. The Markdown/PDF show its table; the slide chart embeds the same numbers in an editable workbook. For an existing structure or plot, supply `figure: {id, caption}` in place of `comparison`. PNG/JPEG and CSV attachments must be local to the workspace and match their registered digest. Sections without a visual are supported.

For Benchling, open `benchling.html` locally and copy its formatted text and tables. Attach images or CSV files from `assets/` in the entry. The exported CSV contains only the displayed selections. For PowerPoint, use the slides needed for the meeting; the notes carry the original finding, limits and source references. Machine-readable IDs, selectors and hashes are in `provenance.json`. Published historical copies carry the chosen source revisions. A newer conclusion needs a newly selected snapshot.
