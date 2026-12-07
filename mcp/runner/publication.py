"""Render author-selected scientific findings against pinned notebook snapshots."""
from __future__ import annotations

import csv
import hashlib
import io
import json
import math
import os
import tempfile
from datetime import datetime
from html import escape
from pathlib import Path

from jsonschema import Draft202012Validator

from notebook import MAX_RECORD, NotebookError, canonical, digest
from reader_schema import BRIEF, SOURCES

# Individual images are bounded again by the PDF renderer.
MAX_ASSETS = 64 * 1024 * 1024
MAX_CSV = 4 * 1024 * 1024


def checked(schema, value):
    error = next(Draft202012Validator(schema).iter_errors(value), None)
    if error:
        field = ".".join(str(k) for k in error.absolute_path)
        raise NotebookError(f"Invalid reader field {field or 'brief'}: {error.message}")


def instant(value):
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
        if parsed.utcoffset() is not None:
            return parsed
    except ValueError:
        pass
    raise NotebookError(f"Expected an ISO date and time with UTC offset: {value}")


def period_text(brief, sources):
    periods = [brief["period"]] if "period" in brief else [r.get("experiment_period") for _, r in sources]
    if all(periods):
        intervals = [(instant(p["start"]), instant(p["end"])) for p in periods]
        if any(end < start for start, end in intervals):
            raise NotebookError("Experiment end precedes start")
        start = min(start for start, _ in intervals)
        end = max(end for _, end in intervals)
        label = "实验起止"
    else:
        start = min(instant(m["created_at"]) for m, _ in sources)
        end = max(instant(r["created_at"]) for _, r in sources)
        label = "记录时段"
    return f"{label}　{start.isoformat(sep=' ', timespec='seconds')} 至 {end.isoformat(sep=' ', timespec='seconds')}"


def identity(manifest):
    """Who did the work, keeping whether that was a person or an agent.

    The record already stores `kind` and `model`. A reader copy that prints only the
    name turns an agent run into a human's work, which is the one attribution error a
    record exists to prevent.
    """
    impl = manifest.get("implementer") or {}
    name = (impl.get("name") or "").strip()
    if not name:
        return None
    if impl.get("kind") == "agent":
        model = (impl.get("model") or "").strip()
        return "Agent（%s%s）" % (name, ", 模型 " + model if model else "")
    return name


def snapshot(book, source):
    eid, rid = source["experiment_id"], source["report_id"]
    current = book._load(eid)
    report = next((r for r in current["reports"] if r["id"] == rid and r["render_state"] == "success"), None)
    if not report:
        raise NotebookError(f"No delivered snapshot {rid} in {eid}")
    source_key = "audit_source_path" if report.get("audit_source_path") else "source_path"
    location, external, path = book.location(report[source_key])
    if external or not path or not path.is_file() or digest(path) != report.get(source_key + "_sha256"):
        raise NotebookError(f"Missing or changed report source for {rid}: {location}")
    revision = report["source_revision"]
    if current["revision"] == revision:
        return current, report
    folder = book._guard(book._dir(eid) / "revisions")
    matches = list(folder.glob(f"{revision:06d}-*.json"))
    if len(matches) != 1:
        raise NotebookError(f"Cannot resolve immutable revision {revision} for {rid}")
    path = book._guard(matches[0])
    if path.stat().st_size > MAX_RECORD:
        raise NotebookError("Revision exceeds notebook size limit")
    manifest = json.loads(path.read_text(encoding="utf-8"))
    if manifest["experiment_id"] != eid or manifest["revision"] != revision:
        raise NotebookError("Revision identity mismatch")
    return manifest, report


def evidence_index(sources):
    index = {}
    for number, (manifest, _) in enumerate(sources, 1):
        cps = [c for c in manifest["checkpoints"] if not c.get("excluded")]
        replaced = {c.get("supersedes") for c in cps}
        live = [c for c in cps if c["id"] not in replaced]
        live += [a for a in manifest["artifacts"] if not a.get("excluded") and not a.get("retired")]
        live += [r for r in manifest["runs"] if not r.get("excluded")]
        for entry in live:
            if entry["id"] in index:
                raise NotebookError("Select only one revision per experiment; evidence IDs must be unambiguous")
            index[entry["id"]] = (number, entry)
    return index


def comparison(spec, data):
    reader = csv.DictReader(io.StringIO(data.decode("utf-8-sig"), newline=""))
    series = spec["series"]
    groups = spec["rows"]
    keys = [s["key"] for s in series]
    if len(set(keys)) != len(keys):
        raise NotebookError("Comparison series keys must be unique")
    for entries in (series, groups):
        if len({entry["label"].strip() for entry in entries}) != len(entries):
            raise NotebookError("Comparison display labels must be unique")
    fields = set(reader.fieldnames or [])
    needed = {spec["series_column"], spec["value_column"]}
    for group in groups:
        needed.update(group["where"])
    if not needed <= fields or len(fields) != len(reader.fieldnames or []):
        raise NotebookError("Missing or duplicate comparison CSV column")
    values = [[None] * len(keys) for _ in groups]
    for row in reader:
        key = row[spec["series_column"]]
        if key not in keys:
            continue
        column = keys.index(key)
        matched = False
        for i, group in enumerate(groups):
            if all(row[k] == v for k, v in group["where"].items()):
                if matched:
                    raise NotebookError("One CSV row matches multiple comparison groups")
                matched = True
                raw = row[spec["value_column"]]
                try:
                    finite = math.isfinite(float(raw))
                except (ValueError, TypeError):
                    finite = False
                if not finite or values[i][column] is not None:
                    raise NotebookError(f"Expected exactly one finite value for {group['label']} / {key}")
                values[i][column] = raw.strip()
    if any(None in row for row in values):
        raise NotebookError("Comparison CSV selection is missing a group or series")
    return [["比较对象", *(s["label"] for s in series)],
            *[[g["label"], *v] for g, v in zip(groups, values)]]


def render_bundle(book, directory, brief, sources):
    """Write into a fresh staging directory owned by the caller."""
    checked(BRIEF, brief)
    index = evidence_index(sources)
    period = period_text(brief, sources)
    labels = [f"{m['title']}（r{r['source_revision']}）" for m, r in sources]
    people = list(dict.fromkeys(filter(None, (identity(m) for m, _ in sources))))
    byline = [f"实施人　{'、'.join(people)}", ""] if people else []
    public = [f"# {brief['title']}", "", period, "", *byline, "## TL;DR", "", brief["tldr"], "",
              "## 研究问题与方法", "", brief["question"], "", brief["method"], ""]
    sections, asset_cache = [], {}
    figure_number = 0
    attachments = {}
    budget = MAX_ASSETS

    def asset(aid, role):
        nonlocal budget
        number, entry = index[aid]
        if entry.get("role") != role:
            raise NotebookError(f"{aid} is not a registered {role}")
        if role == "figure" and aid not in (sources[number-1][0].get("visualization") or {}).get("figure_ids", []):
            raise NotebookError(f"{aid} is outside the snapshot's accepted figures")
        if aid in asset_cache:
            return asset_cache[aid]
        _, external, path = book.location(entry["location"])
        allowed = {".png", ".jpg", ".jpeg"} if role == "figure" else {".csv"}
        limit = min(budget, MAX_CSV if role == "table" else 25 * 1024 * 1024)
        if external or path is None or path.suffix.lower() not in allowed or not path.is_file() or path.stat().st_size > limit:
            raise NotebookError(f"{aid} needs a local, bounded {role} in the workspace")
        with path.open("rb") as handle:
            data = handle.read(limit + 1)
        if len(data) > limit or hashlib.sha256(data).hexdigest() != entry.get("sha256"):
            raise NotebookError(f"{aid} changed since the selected snapshot")
        budget -= len(data)
        asset_cache[aid] = data, path.suffix.lower()
        (directory/"assets").mkdir(exist_ok=True)
        return asset_cache[aid]

    for section in brief["sections"]:
        refs = list(section["evidence_ids"])
        pic, spec = section.get("figure"), section.get("comparison")
        if pic:
            refs.append(pic["id"])
        if spec:
            refs.append(spec["artifact_id"])
        missing = [ref for ref in refs if ref not in index]
        if missing:
            raise NotebookError("Missing, excluded or superseded reader evidence: " + ", ".join(missing))
        source_ids = sorted({index[ref][0] for ref in refs})
        citation = "来源 " + "、".join(map(str, source_ids))
        block = dict(section, citation=citation, evidence_ids=list(dict.fromkeys(refs)))
        public.extend([f"## {section['heading']}", "", section["text"], ""])
        if pic:
            data, suffix = asset(pic["id"], "figure")
            figure_number += 1
            rel = f"assets/figure-{figure_number}{suffix}"
            (directory/rel).write_bytes(data)
            attachments[rel] = pic["id"]
            block["image"] = rel
            public.extend([f"![图 {figure_number}]({rel})", "", f"图 {figure_number}　{pic['caption']}", ""])
        if spec:
            data, _ = asset(spec["artifact_id"], "table")
            table = comparison(spec, data)
            rel = f"assets/comparison-{len(sections)+1}.csv"
            with (directory/rel).open("w", encoding="utf-8", newline="") as stream:
                csv.writer(stream).writerows(table)
            attachments[rel] = spec["artifact_id"]
            block.update(table=table, attachment=rel, source_location=index[spec["artifact_id"]][1]["location"])
            public.extend([f"**{spec['caption']}（{spec['unit']}）**", ""])
            for i, row in enumerate(table):
                public.append("| " + " | ".join(cell.replace("|", "｜").replace("\n", " ") for cell in row) + " |")
                if i == 0:
                    public.append("| " + " | ".join("---" for _ in row) + " |")
            public.extend(["", f"[结果数据 CSV]({rel})", ""])
        public.extend([citation, ""])
        sections.append(block)
    public.extend(["## 适用范围", "", brief["limits"], ""])
    if brief.get("next_step"):
        public.extend(["## 下一步", "", brief["next_step"], ""])
    public.extend(["## 记录来源", ""])
    public.extend(f"- {i}. {label}" for i, label in enumerate(labels, 1))
    markdown = "\n".join(public) + "\n"
    (directory / "report.md").write_text(markdown, encoding="utf-8")
    write_entry(directory, brief, period, people, sections, labels)
    from reporting import render_reader
    renderer = render_reader(directory, brief, period, people, sections, labels,
                             sources[0][0].get("font_profile"))
    from reader_slides import write_slides
    source_notes = [f"{i}. {label}  {r['id']}  {r.get('audit_source_path') or r['source_path']}"
                    for i, (label, (_, r)) in enumerate(zip(labels, sources), 1)]
    write_slides(directory, brief, period, sections, source_notes)
    provenance = {"sources": [{"experiment_id": m["experiment_id"], "report_id": r["id"],
                              "source_revision": r["source_revision"],
                              "source_path": r.get("audit_source_path") or r["source_path"],
                              "source_sha256": r.get("audit_source_path_sha256") or r["source_path_sha256"]}
                             for m, r in sources],
                  "brief": brief, "assets": {rel: {"artifact_id": aid, "source_sha256": index[aid][1]["sha256"],
                                                  "source_location": index[aid][1]["location"]}
                                              for rel, aid in attachments.items()}}
    filenames = ["report.pdf", "report.md", "benchling.html", "progress.pptx", *attachments]
    provenance["files"] = {name: digest(directory/name) for name in filenames}
    provenance["writing_notes"] = writing_notes(brief)
    (directory/"provenance.json").write_text(canonical(provenance), encoding="utf-8")
    return renderer


def write_entry(directory, brief, period, people, sections, sources):
    """A local rich-text copy surface; no scripts, uploads or tenant-specific API calls."""
    def tag(name, text):
        return f"<{name}>{escape(text)}</{name}>"

    parts = ['<!doctype html><html lang="zh"><meta charset="utf-8">', tag("title", brief["title"]),
             "<style>body{max-width:48rem;margin:3rem auto;padding:0 1rem;font:16px/1.6 sans-serif;color:#19333a}"
             "h2{color:#176760;font-size:1.2rem}img{max-width:100%;max-height:25rem}figure{margin:1rem 0}"
             "table{border-collapse:collapse}td,th{padding:.3rem 1rem;border-bottom:1px solid #acbdbd}"
             "small,figcaption{color:#43575b}</style><body>", tag("h1", brief["title"]), tag("p", period)]
    if people:
        parts.append(tag("p", "实施人　" + "、".join(people)))
    parts.extend([tag("h2", "TL;DR"), tag("p", brief["tldr"]), tag("h2", "研究问题与方法"),
                  tag("p", brief["question"]), tag("p", brief["method"])])
    for block in sections:
        parts.extend([tag("h2", block["heading"]), tag("p", block["text"])])
        if "image" in block:
            parts.append(f'<figure><img src="{block["image"]}" alt="{escape(block["figure"]["caption"])}">'
                         + tag("figcaption", block["figure"]["caption"]) + "</figure>")
        if "table" in block:
            spec = block["comparison"]
            parts.extend(["<table>", tag("caption", f"{spec['caption']}（{spec['unit']}）")])
            for index, row in enumerate(block["table"]):
                cell = "td" if index else "th"
                parts.append("<tr>" + "".join(tag(cell, v) for v in row) + "</tr>")
            parts.append(f'</table><a href="{block["attachment"]}">结果数据 CSV</a>')
        parts.append(tag("p", block["citation"]))
    parts.extend([tag("h2", "适用范围"), tag("p", brief["limits"])])
    if brief.get("next_step"):
        parts.extend([tag("h2", "下一步"), tag("p", brief["next_step"])])
    parts.extend([tag("h2", "记录来源"), "<ol>", *(tag("li", s) for s in sources), "</ol></body></html>"])
    (directory/"benchling.html").write_text("\n".join(parts), encoding="utf-8")


def writing_notes(brief):
    """Mechanical editorial feedback. Scientific interpretation belongs to the author."""
    notes = []
    seen = {brief["tldr"].strip()}
    for i, section in enumerate(brief["sections"], 1):
        body = section["text"].strip()
        if body in seen or body == section["heading"].strip():
            notes.append(f"第 {i} 节重复了已有表述。补充观测、对照或判断依据。")
        if any(word in body for word in ("artifact-", "checkpoint-", "sha256", "sbatch ", "request_id")):
            notes.append(f"第 {i} 节含运行或溯源标识。正文可引用数据名，具体标识放入证据字段。")
        seen.add(body)
    return notes


def verify_exports(book, target, receipt, *, assets_only=False):
    files = receipt["files"]
    if not {"report.pdf", "report.md", "benchling.html", "progress.pptx", *receipt["assets"]} <= files.keys():
        raise NotebookError("Incomplete publication receipt")
    for name in receipt["assets"] if assets_only else files:
        relative = Path(name)
        if relative.is_absolute() or ".." in relative.parts:
            raise NotebookError("Invalid publication receipt path")
        path = book._guard(target/relative)
        if not path.is_file() or digest(path) != files[name]:
            raise NotebookError(f"Published file missing or edited: {name}")


def publish(book, sources, brief):
    checked(SOURCES, sources)
    checked(BRIEF, brief)
    if len({s["experiment_id"] for s in sources}) != len(sources):
        raise NotebookError("Select one report per experiment")
    with book._lock():
        selected = [snapshot(book, s) for s in sources]
        base = book._guard(book.root/"publications")
        base.mkdir(exist_ok=True)
        identity = canonical({"format": 1, "sources": sources, "brief": brief})
        target = book._guard(base/hashlib.sha256(identity.encode()).hexdigest())
        if not target.exists():
            with tempfile.TemporaryDirectory(dir=base) as stage:
                bundle = Path(stage)/"bundle"
                bundle.mkdir()
                render_bundle(book, bundle, brief, selected)
                os.replace(bundle, target)
        else:
            receipt = json.loads(book._guard(target/"provenance.json").read_text(encoding="utf-8"))
            pinned = [(s["experiment_id"], s["report_id"]) for s in receipt["sources"]]
            if pinned != [(s["experiment_id"], s["report_id"]) for s in sources] or receipt["brief"] != brief:
                raise NotebookError("Published receipt does not match the requested sources or brief")
            verify_exports(book, target, receipt)
        return {"ok": True, "writing_notes": writing_notes(brief), **paths(book, target)}


def paths(book, directory):
    return {key: (directory/file).relative_to(book.workspace).as_posix() for key, file in
            [("pdf_path", "report.pdf"), ("source_path", "report.md"), ("pptx_path", "progress.pptx"),
             ("benchling_path", "benchling.html"), ("provenance_path", "provenance.json")]}
