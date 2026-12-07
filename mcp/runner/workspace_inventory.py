"""Bounded, read-only metadata inventory, also usable with Python's standard library on SSH hosts."""
from __future__ import annotations

import argparse
import json
import os
import stat
import time
from datetime import datetime, timezone
from pathlib import Path

MAX_ENTRIES = 20000
MAX_SECONDS = 10
EXCLUDED = {'.git', '.venv', 'venv', 'node_modules', '__pycache__', '.cache'}
# Notebook bookkeeping, not workspace output. The lock changes whenever a tool runs, so counting it
# would make every snapshot hash unique and hide a genuine "nothing changed" result.
SKIPPED = {'levin_notebook/governance', 'levin_notebook/.governance.lock', 'levin_notebook/.notebook.lock'}


def inventory(root):
    root = Path(root).resolve(strict=True)
    if not root.is_dir():
        raise ValueError('Inventory root must be a directory')
    entries, errors, excluded = {}, [], []
    started = time.monotonic()
    pending = [root]
    complete = True
    while pending and complete:
        directory = pending.pop()
        try:
            if directory.is_symlink() or not directory.resolve().is_relative_to(root):
                errors.append({'path': directory.relative_to(root).as_posix(), 'error': 'Directory changed to a symlink'})
                continue
            with os.scandir(directory) as children:
                for entry in children:
                    if len(entries) >= MAX_ENTRIES or time.monotonic() - started > MAX_SECONDS:
                        complete = False
                        break
                    path = Path(entry.path)
                    relative = path.relative_to(root).as_posix()
                    if entry.name in EXCLUDED or relative in SKIPPED:
                        excluded.append(relative)
                        continue
                    try:
                        info = entry.stat(follow_symlinks=False)
                        kind = ('symlink' if stat.S_ISLNK(info.st_mode) else
                                'directory' if stat.S_ISDIR(info.st_mode) else
                                'file' if stat.S_ISREG(info.st_mode) else 'special')
                        entries[relative] = {'kind': kind, 'size': info.st_size if kind == 'file' else 0,
                                             'mtime_ns': info.st_mtime_ns if kind != 'directory' else 0}
                        if kind == 'directory':
                            pending.append(path)
                    except OSError as error:
                        errors.append({'path': relative, 'error': str(error)})
        except OSError as error:
            errors.append({'path': directory.relative_to(root).as_posix(), 'error': str(error)})
    return {'root': str(root), 'captured_at': datetime.now(timezone.utc).isoformat(),
            'complete': complete and not errors, 'entries': entries, 'errors': errors,
            'excluded': sorted(excluded), 'method': 'size-and-mtime; symlinks are not followed'}


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('root', help='Existing project directory on this machine')
    args = parser.parse_args()
    print(json.dumps(inventory(args.root), ensure_ascii=False, sort_keys=True))
