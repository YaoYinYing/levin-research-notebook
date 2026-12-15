"""Readable pointers to the original figures and the delivered reports.

The record is content-addressed and correct, but a person cannot read it: an
experiment is ``exp-2e8bb1a6...``, a report is ``report-3818206f...``, and the
figure a reader wants is four directories down. ``levin_report/`` holds symlinks
named the way a person reads them and pointing back at the originals.

Nothing here is authoritative. The links resolve to the files the record already
owns, deleting the directory destroys no evidence, and the next finalize rebuilds
it. Two rules keep it safe:

* A dated report link is created once and never replaced. Finalizing again adds a
  new link instead of overwriting the previous one, so earlier deliveries stay
  reachable.
* Only the ``latest`` pointers move, and they move atomically. A pointer is a
  label for "most recent", not a copy of a report.
"""
from __future__ import annotations

import os
from pathlib import Path

FOLDER = 'levin_report'
MAX_LINKS = 400


def _same(link, target):
    try:
        return Path(os.path.realpath(link)) == Path(os.path.realpath(target))
    except OSError:
        return False


def _free_name(link, alternative):
    """Keep the plain name when it is unclaimed, otherwise fall back, then number."""
    if not link.is_symlink() and not link.exists():
        return link
    candidate = link.with_name(alternative)
    if not candidate.is_symlink() and not candidate.exists():
        return candidate
    base, suffix = candidate.stem, candidate.suffix
    for n in range(2, MAX_LINKS):
        numbered = candidate.with_name('%s-%d%s' % (base, n, suffix))
        if not numbered.is_symlink() and not numbered.exists():
            return numbered
    return None


def _link(link, target, alternative, created, kept, warnings):
    """Point `link` at `target`, never replacing a link that means something else."""
    target = Path(target)
    if link.is_symlink() and _same(link, target):
        kept.append(str(link))
        return link
    destination = link if (not link.is_symlink() and not link.exists()) else _free_name(link, alternative)
    if destination is None:
        warnings.append('%s: no free name left for this target' % link)
        return None
    if destination != link and link.exists() and not link.is_symlink():
        # Keep the user's file and say so; a silent rename would look like a missing figure.
        warnings.append('%s is a real file, left untouched; linked as %s instead' % (link.name, destination.name))
    if destination.exists() and not destination.is_symlink():
        warnings.append('%s: a real file already occupies this name; left untouched' % destination)
        return None
    destination.parent.mkdir(parents=True, exist_ok=True)
    try:
        os.symlink(os.path.relpath(target, destination.parent), destination)
    except (OSError, NotImplementedError) as error:
        # Creating a symlink needs a privilege Windows does not grant by default.
        # The record is still complete; only this convenience layer is missing.
        warnings.append('%s: symlink refused (%s)' % (destination, error))
        return None
    created.append(str(destination))
    return destination


def _point(pointer, target, moved, warnings):
    """Move a 'latest' label atomically; the file it names is never touched."""
    pointer.parent.mkdir(parents=True, exist_ok=True)
    if pointer.is_symlink() and _same(pointer, target):
        return
    temporary = pointer.with_name('.%s.new' % pointer.name)
    try:
        if temporary.is_symlink() or temporary.exists():
            temporary.unlink()
        os.symlink(os.path.relpath(Path(target), pointer.parent), temporary)
        os.replace(temporary, pointer)
    except (OSError, NotImplementedError) as error:
        warnings.append('%s: pointer not updated (%s)' % (pointer, error))
        try:
            if temporary.is_symlink() or temporary.exists():
                temporary.unlink()
        except OSError:
            pass
        return
    moved.append(str(pointer))


def sync(book, experiment_id, symlinks=True):
    """Rebuild the reading directory for one experiment. Safe to call repeatedly.

    A Remote deployment cannot hand a symlink back to the host, so when `symlinks` is
    false the directory holds a plain Markdown index of relative paths instead. No
    symlink is created in that case: a leftover one would still be refused.
    """
    manifest = book._load(experiment_id)
    root = book._guard(book.workspace / FOLDER)
    created, kept, warnings, moved, skipped = [], [], [], [], []
    short = experiment_id[:8]
    index = {'figures': [], 'reports': []}

    figures = [a for a in manifest.get('artifacts') or []
               if a.get('role') == 'figure' and not a.get('excluded') and not a.get('retired')]
    for entry in sorted(figures, key=lambda a: str(a.get('id'))):
        try:
            _, external, path = book.location(entry['location'])
        except Exception as error:  # a broken location must not fail a delivered report
            warnings.append('%s: location unusable (%s)' % (entry.get('id'), error))
            continue
        if external or path is None:
            skipped.append('%s: reference, not a local file' % entry.get('id'))
            continue
        if not path.is_file():
            warnings.append('%s: missing %s' % (entry.get('id'), path))
            continue
        index['figures'].append((path.name, os.path.relpath(path, root)))
        if symlinks:
            _link(root / 'figures' / path.name, path, '%s-%s' % (short, path.name),
                  created, kept, warnings)

    reports = [r for r in manifest.get('reports') or []
               if r.get('render_state') == 'success' and r.get('pdf_path')]
    newest, newest_at = None, ''
    for record in reports:
        pdf = book.workspace / str(record['pdf_path'])
        if not pdf.is_file():
            warnings.append('%s: report file missing' % record['id'])
            continue
        finished = str(record.get('created_at') or '')
        # Chronological order must survive a name sort, because latest.pdf follows the newest
        # dated link. Milliseconds are part of the stamp: two deliverables inside one second
        # would otherwise share a name, and the de-duplicating '-2' suffix sorts before '.pdf'.
        stamp = ('%s_%s' % (finished[:10], finished[11:23].replace(':', '').replace('.', ''))
                 if len(finished) >= 23 else '0000-00-00_000000000')
        name = '%s-%s-%s.pdf' % (stamp, short, str(record['id']).split('-')[-1][:8])
        index['reports'].append((name, os.path.relpath(pdf, root)))
        if not symlinks:
            if finished >= newest_at:
                newest, newest_at = name, finished
            continue
        made = _link(root / 'reports' / name, pdf, name, created, kept, warnings)
        # The experiment's own label follows the recorded time, not whichever link the loop
        # happened to touch last.
        if made is not None and finished >= newest_at:
            newest, newest_at = made, finished
    readme = root / 'README.md'
    if not symlinks:
        lines = ['# 报告与图（相对本目录的路径）', '',
                 '本目录由插件在 finalize 后生成。远端部署不创建符号链接（Host 回传会拒绝），',
                 '因此这里只列相对路径；请从下列相对路径打开原文件。', '']
        if index['figures']:
            lines += ['## 图', '']
            lines += ['- `%s` → `%s`' % (a, b) for a, b in index['figures']]
            lines += ['']
        if index['reports']:
            lines += ['## 报告', '']
            lines += ['- `%s` → `%s`' % (a, b) for a, b in index['reports']]
            if newest:
                lines += ['', '最新：`%s`' % dict(index['reports']).get(newest, newest)]
            lines += ['']
        book._atomic(readme, '\n'.join(lines))
        return {'folder': str(root), 'experiment_id': experiment_id, 'mode': 'index',
                'readme': str(readme),
                'figures': {'listed': [a for a, _ in index['figures']], 'linked': [], 'already_present': []},
                'reports': {'listed': [a for a, _ in index['reports']], 'created': [], 'already_present': []},
                'pointers': [], 'skipped': skipped, 'warnings': warnings}
    if newest is not None:
        _point(root / ('latest-%s.pdf' % short), newest, moved, warnings)

    # The project-level label follows the newest dated link actually present, so it
    # never depends on reading every other experiment's manifest.
    dated = sorted(p for p in (root / 'reports').glob('*.pdf') if p.is_symlink())
    if dated:
        _point(root / 'latest.pdf', dated[-1], moved, warnings)

    figures_dir = root / 'figures'
    reports_dir = root / 'reports'
    if index['figures'] or index['reports']:
        lines = ['# 报告与图', '',
                 '本目录为指向原文件的符号链接，由插件在 finalize 后生成。', '']
        if index['figures']:
            lines += ['## 图', ''] + ['- `%s` → `%s`' % (a, b) for a, b in index['figures']] + ['']
        if index['reports']:
            lines += ['## 报告', ''] + ['- `%s` → `%s`' % (a, b) for a, b in index['reports']] + ['']
        book._atomic(readme, '\n'.join(lines))
    return {'folder': str(root), 'experiment_id': experiment_id, 'mode': 'symlinks',
            'readme': str(readme) if readme.exists() else None,
            'figures': {'linked': [p for p in created if Path(p).parent == figures_dir],
                        'listed': [a for a, _ in index['figures']],
                        'already_present': [p for p in kept if Path(p).parent == figures_dir]},
            'reports': {'created': [p for p in created if Path(p).parent == reports_dir],
                        'listed': [a for a, _ in index['reports']],
                        'already_present': [p for p in kept if Path(p).parent == reports_dir]},
            'pointers': moved, 'skipped': skipped, 'warnings': warnings}
