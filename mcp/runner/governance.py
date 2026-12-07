"""Project opt-in, stable conversation bindings and auditable output placement."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path, PurePosixPath

from filelock import FileLock

from notebook import NotebookError, canonical, now, safe_name
from workspace_inventory import inventory, MAX_ENTRIES

BEGIN = '<!-- levin-notebook-governance:start -->'
END = '<!-- levin-notebook-governance:end -->'
CAPABILITIES = {'activation': 'project-instructions', 'host_hooks': False,
                'write_enforcement': False, 'remote_execution': False,
                'remote_inventory': 'caller-supplied; host identity is unverified'}
INSTRUCTIONS = '''Before the first scientific command or file write in this project, call research_workspace_begin with a stable task_id, the current session_id, agent_id, title and objective. On continuation use the same task_id or the existing experiment_id. Different tasks in one conversation need different task_ids. Resume the returned experiment instead of backfilling a new record at the end.
Use the returned scripts, data, figures and scratch directories. Set command cwd and TMPDIR from the returned execution settings. Before a planned write call research_workspace_check with every declared output path, including absolute paths and remote outputs. A denied path needs a corrected destination before execution. This check covers declared destinations only.
At a meaningful result, failure, interruption and before final delivery call research_workspace_audit, register durable evidence with research_record_register_artifact and record the scientific observation with research_record_checkpoint. Keep commands and retries in research_record_register_run. Record observations as they occur. Explicitly label later reconstruction and its source.
For SSH work use the returned remote directories with the existing SSH tool. Run the bundled workspace_inventory.py remotely before execution and at audit time, and submit the JSON as remote_inventory. A host/root mapping alone provides no remote observation. Finish by reviewing unregistered changes and audit coverage, then write the reader brief.
'''


def project_lock(book):
    book._guard(book.root).mkdir(parents=True, exist_ok=True)
    return FileLock(str(book._guard(book.root/'.governance.lock')), timeout=10)


def state_path(book):
    return book._guard(book.root/'governance'/'project.json')


def load(book):
    path = state_path(book)
    if not path.is_file():
        raise NotebookError('Project governance is disabled; call research_workspace_enable first')
    if path.stat().st_size > 2 * 1024 * 1024:
        raise NotebookError('Project governance state exceeds 2 MiB')
    return json.loads(path.read_text(encoding='utf-8'))


def enable(book):
    with project_lock(book):
        path = book._guard(book.workspace/'AGENTS.md')
        text = path.read_text(encoding='utf-8') if path.exists() else ''
        if (text.count(BEGIN) != text.count(END) or text.count(BEGIN) > 1 or
                (BEGIN in text and text.index(END) < text.index(BEGIN))):
            raise NotebookError('Ambiguous governance markers in AGENTS.md; repair them before enabling')
        block = BEGIN + '\n' + INSTRUCTIONS + END
        if BEGIN in text:
            before, rest = text.split(BEGIN)
            _, after = rest.split(END)
            text = before + block + after
        else:
            text += ('\n\n' if text else '') + block + '\n'
        project = load(book) if state_path(book).exists() else {'enabled_at': now(), 'tasks': {}}
        book._atomic(state_path(book), canonical(project))
        book._atomic(path, text)
        return {'ok': True, 'instructions_path': str(path), 'capabilities': CAPABILITIES}


def binding(project, task_id):
    safe_name(task_id, 'task_id')
    if task_id not in project['tasks']:
        raise NotebookError('Task has no workspace allocation; call research_workspace_begin')
    return project['tasks'][task_id]


def task_folder(book, task_id):
    safe_name(task_id, 'task_id')
    return book._guard(book.root/'governance'/'tasks'/task_id)


def remote_path(value):
    path = PurePosixPath(value)
    if not path.is_absolute() or '..' in path.parts or str(path) == path.anchor:
        raise NotebookError('Remote project root must be an absolute, non-root POSIX path without ..')
    return path


def remote_snapshot(value, root):
    if value.get('root') != root or not isinstance(value.get('complete'), bool):
        raise NotebookError('Remote inventory root or completeness is invalid')
    if len(canonical(value).encode()) > 8 * 1024 * 1024:
        raise NotebookError('Remote inventory exceeds 8 MiB')
    entries = value.get('entries')
    if not isinstance(entries, dict) or len(entries) > MAX_ENTRIES:
        raise NotebookError('Invalid or oversized remote inventory')
    for name, info in entries.items():
        if not isinstance(info, dict):
            raise NotebookError('Invalid remote inventory entry')
        path = PurePosixPath(name)
        if path.is_absolute() or '..' in path.parts or not name or str(path) != name:
            raise NotebookError('Invalid relative path in remote inventory')
        if (info.get('kind') not in ('file', 'directory', 'symlink', 'special') or
                any(type(info.get(k)) is not int or info[k] < 0 for k in ('size', 'mtime_ns'))):
            raise NotebookError('Invalid remote inventory entry')
    return value


def begin(book, task_id, session_id, agent_id, title, objective, experiment_id=None, remote=None,
          remote_inventory=None):
    safe_name(task_id, 'task_id')
    safe_name(session_id, 'session_id')
    safe_name(agent_id, 'agent_id')
    if remote is not None:
        remote = {**remote, 'root': str(remote_path(remote['root']))}
    with project_lock(book):
        project = load(book)
        previous = project['tasks'].get(task_id)
        if previous and experiment_id and previous['experiment_id'] != experiment_id:
            raise NotebookError('Task is already bound to another experiment')
        if previous and remote is not None and previous.get('remote') != remote:
            raise NotebookError('Remote allocation is immutable for this task')
        target_remote = previous.get('remote') if previous else remote
        if target_remote:
            safe_name(target_remote['host'], 'remote host alias')
            remote_path(target_remote['root'])
        if remote_inventory is not None:
            if not target_remote:
                raise NotebookError('Remote inventory needs a host/root allocation')
            remote_snapshot(remote_inventory, target_remote['root'])
        if previous and not experiment_id:
            manifest = book._load(previous['experiment_id'])
            if (manifest['title'], manifest['objective']) != (title, objective):
                raise NotebookError('Task identity conflicts; pass the existing experiment_id to explicitly resume')
        folder = task_folder(book, task_id)
        baseline = book._guard(folder/'baseline.json')
        result = book.init(task_id, agent_id, title, objective,
                           experiment_id=previous['experiment_id'] if previous else experiment_id)
        eid = result['experiment_id']
        durable = book._dir(eid)
        scratch = Path(result['scratch_dir'])
        paths = {name: str(durable/name) for name in ('scripts', 'data', 'figures')}
        paths['scratch'] = str(scratch)
        paths['logs'] = str(scratch/'logs')
        for path in paths.values():
            book._guard(Path(path)).mkdir(parents=True, exist_ok=True)
        task = previous or {'experiment_id': eid, 'started_at': now(), 'sessions': [], 'remote': remote}
        if session_id not in task['sessions']:
            task['sessions'].append(session_id)
        if remote_inventory is not None:
            remote_baseline = book._guard(folder/'remote-baseline.json')
            if not remote_baseline.exists():
                book._atomic(remote_baseline, canonical(remote_inventory))
        if not baseline.exists():
            book._atomic(baseline, canonical(inventory(book.workspace)))
        project['tasks'][task_id] = task
        book._atomic(state_path(book), canonical(project))
        output = {'ok': True, 'experiment_id': eid, 'task_id': task_id, 'paths': paths,
                  'execution': {'cwd': paths['scratch'], 'env': {'TMPDIR': paths['scratch']}},
                  'capabilities': CAPABILITIES}
        if target_remote:
            root = remote_path(target_remote['root'])
            output['remote'] = {'host': target_remote['host'],
                'scratch': str(root/'levin_scratch'/task_id/agent_id),
                'durable': str(root/'levin_notebook'/'experiments'/eid),
                'observed': (folder/'remote-baseline.json').exists()}
        return output


def check(book, task_id, agent_id, paths, host=None):
    safe_name(agent_id, 'agent_id')
    with project_lock(book):
        task = binding(load(book), task_id)
        manifest = book._load(task['experiment_id'])
        if agent_id not in manifest['agents']:
            raise NotebookError('Agent has no allocation for this experiment')
        if host is None:
            roots = [book._dir(task['experiment_id'])/n for n in ('scripts', 'data', 'figures')]
            roots += [book.scratch/task_id/agent_id]
            cwd = roots[-1]
        else:
            remote = task.get('remote')
            if not remote or host != remote['host']:
                raise NotebookError('Unknown remote host for this task')
            root = remote_path(remote['root'])
            roots = [root/'levin_notebook'/'experiments'/task['experiment_id']/n
                     for n in ('scripts', 'data', 'figures')]
            roots += [root/'levin_scratch'/task_id/agent_id]
            cwd = roots[-1]
        results = []
        for value in paths:
            path = Path(value) if host is None else PurePosixPath(value)
            path = path if path.is_absolute() else cwd/path
            reason = None
            if '..' in path.parts:
                reason = 'parent traversal'
            elif not any(path.is_relative_to(root) for root in roots):
                reason = 'outside allocated task directories'
            elif host is None and any(p.is_symlink() for p in (path, *path.parents)):
                reason = 'symlink in output path'
            results.append({'path': str(path), 'allowed': reason is None, 'reason': reason})
        return {'ok': True, 'allowed': all(r['allowed'] for r in results), 'paths': results,
                'scope': 'declared output paths', 'enforced': False,
                'remote_symlinks_checked': False if host else None}


def diff(before, after):
    old, new = before['entries'], after['entries']
    return {'created': sorted(new.keys()-old.keys()) if before['complete'] else [],
            'removed': sorted(old.keys()-new.keys()) if after['complete'] else [],
            'modified': sorted(k for k in old.keys() & new.keys() if old[k] != new[k]),
            'unresolved_after': sorted(new.keys()-old.keys()) if not before['complete'] else [],
            'unresolved_before': sorted(old.keys()-new.keys()) if not after['complete'] else []}


def audit(book, task_id, remote_inventory=None):
    with project_lock(book):
        task = binding(load(book), task_id)
        folder = task_folder(book, task_id)
        before = json.loads(book._guard(folder/'baseline.json').read_text(encoding='utf-8'))
        after = inventory(book.workspace)
        changes = diff(before, after)
        manifest = book._load(task['experiment_id'])
        registered = set()
        for entry in manifest['artifacts']:
            if entry.get('excluded') or entry.get('retired'):
                continue
            _, external, path = book.location(entry['location'])
            if path and not external:
                registered.add(str(path.relative_to(book.workspace)))
        changed = changes['created'] + changes['modified']
        durable = book._dir(task['experiment_id']).relative_to(book.workspace).as_posix()
        durable_roots = tuple(durable + '/' + name + '/' for name in ('scripts', 'data', 'figures'))
        unregistered = [p for p in changed if after['entries'][p]['kind'] == 'file' and p not in registered
                        and (not p.startswith(('levin_notebook/', 'levin_scratch/')) or p.startswith(durable_roots))]
        allowed_roots = [durable + '/' + name + '/' for name in ('scripts', 'data', 'figures')]
        allowed_roots += ['levin_scratch/' + task_id + '/']
        metadata = {'levin_notebook/' + name for name in
                    ('index.md', '.gitignore', 'manifest.schema.json', 'capabilities.json', '.notebook.lock', '.governance.lock')}
        outside = [p for p in changed if after['entries'][p]['kind'] != 'directory'
                   and not any(p.startswith(root) for root in allowed_roots)
                   and p not in metadata and not p.startswith(durable + '/')]
        result = {'ok': True, 'task_id': task_id, 'experiment_id': task['experiment_id'],
                  'captured_at': after['captured_at'], 'local': {'changes': changes,
                  'complete': before['complete'] and after['complete'], 'excluded': after['excluded'],
                  'errors': after['errors'], 'unregistered_files': unregistered, 'outside_task_roots': outside},
                  'remote': {'observed': False}, 'capabilities': CAPABILITIES,
                  'attribution': 'Workspace changes since task baseline; other concurrent writers may contribute'}
        if remote_inventory is not None:
            remote = task.get('remote')
            if not remote:
                raise NotebookError('Task has no remote allocation')
            remote_snapshot(remote_inventory, remote['root'])
            baseline = book._guard(folder/'remote-baseline.json')
            previous = json.loads(baseline.read_text()) if baseline.exists() else None
            remote_changes = diff(previous, remote_inventory) if previous else None
            remote_roots = ['levin_scratch/' + task_id + '/',
                            'levin_notebook/experiments/' + task['experiment_id'] + '/']
            remote_outside = ([p for p in remote_changes['created'] + remote_changes['modified']
                               if remote_inventory['entries'][p]['kind'] != 'directory'
                               and not any(p.startswith(root) for root in remote_roots)]
                              if remote_changes is not None else None)
            result['remote'] = {'observed': True, 'host': remote['host'], 'identity_verified': False,
                'complete': bool(previous and previous['complete'] and remote_inventory['complete']),
                'changes': remote_changes, 'outside_task_roots': remote_outside,
                'note': 'Caller-supplied inventory; no baseline means changes are unknown'}
        snapshots = {'local': after}
        if remote_inventory is not None:
            snapshots['remote'] = remote_inventory
        # The digest names a state, so it covers content only. Hashing captured_at would make every
        # snapshot unique and quietly turn "nothing changed" into "cannot tell".
        content = {name: {key: value for key, value in snapshot.items() if key != 'captured_at'}
                   for name, snapshot in snapshots.items()}
        snapshot_hash = hashlib.sha256(canonical(content).encode()).hexdigest()
        snapshot_file = folder/'snapshots'/(snapshot_hash + '.json')
        book._atomic(snapshot_file, canonical(snapshots))
        result['snapshot_path'] = str(snapshot_file)
        result['snapshot_sha256'] = snapshot_hash
        receipt = folder/'audits'/('audit-' + hashlib.sha256(canonical(result).encode()).hexdigest() + '.json')
        book._atomic(receipt, canonical(result))
        result['receipt_path'] = str(receipt)
        return result
