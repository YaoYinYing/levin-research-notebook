"""Governance must preserve instructions, bindings and incomplete observation boundaries."""
import json
import sys
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT/'mcp'/'runner'))
from governance import enable, begin, check, audit, diff, BEGIN
from notebook import Notebook, NotebookError
from workspace_inventory import inventory


class GovernanceTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.book = Notebook(self.root)
        self.args = dict(task_id='trial', session_id='chat-1', agent_id='main', title='Trial', objective='Compare')

    def start(self, **kwargs):
        return begin(self.book, **{**self.args, **kwargs})

    def test_enable_preserves_instructions_and_is_repeatable(self):
        p = self.root/'AGENTS.md'
        p.write_text('User instruction\n', encoding='utf-8')
        enable(self.book)
        first = p.read_text()
        enable(self.book)
        self.assertEqual(first, p.read_text())
        self.assertTrue(first.startswith('User instruction\n'))
        self.assertEqual(first.count(BEGIN), 1)
        self.assertFalse(enable(self.book)['capabilities']['write_enforcement'])

    def test_concurrent_replay_keeps_one_experiment_and_baseline(self):
        enable(self.book)
        with ThreadPoolExecutor(max_workers=2) as pool:
            results = list(pool.map(lambda _: self.start(), range(2)))
        self.assertEqual(results[0]['experiment_id'], results[1]['experiment_id'])
        baseline = self.book.root/'governance/tasks/trial/baseline.json'
        first = baseline.read_bytes()
        (self.root/'new.txt').write_text('work')
        resumed = self.start(session_id='chat-2', agent_id='worker')
        self.assertEqual(resumed['experiment_id'], results[0]['experiment_id'])
        self.assertEqual(first, baseline.read_bytes())
        with self.assertRaisesRegex(NotebookError, 'identity conflicts'):
            self.start(title='Another task')
        self.assertEqual(self.start(title='Reworded', experiment_id=resumed['experiment_id'])['experiment_id'], resumed['experiment_id'])

    def test_declared_paths_cannot_cross_task_or_symlink_boundaries(self):
        enable(self.book)
        allocation = self.start()
        self.assertTrue(check(self.book, 'trial', 'main', ['a.csv'])['allowed'])
        (Path(allocation['paths']['scratch'])/'escape').symlink_to(self.root, target_is_directory=True)
        for output in ('../other/a.csv', str(self.root/'rogue.txt'), 'escape/rogue.txt'):
            self.assertFalse(check(self.book, 'trial', 'main', [output])['allowed'], output)
        with self.assertRaisesRegex(NotebookError, 'Agent'):
            check(self.book, 'trial', 'unallocated', ['a.csv'])

    def test_audit_retains_receipt_and_detects_unregistered_outputs(self):
        enable(self.book)
        allocation = self.start()
        script = Path(allocation['paths']['scripts'])/'analysis.py'
        script.write_text('print(1)')
        (self.root/'rogue.csv').write_text('a,b')
        result = audit(self.book, 'trial')
        self.assertIn('rogue.csv', result['local']['outside_task_roots'])
        self.assertIn(str(script.relative_to(self.root)), result['local']['unregistered_files'])
        self.assertTrue(Path(result['receipt_path']).is_file())
        self.book.register_artifact(allocation['experiment_id'], {'role':'script',
            'location':str(script), 'description':'analysis'})
        self.assertNotIn(str(script.relative_to(self.root)), audit(self.book, 'trial')['local']['unregistered_files'])

    def test_remote_baseline_and_unknown_coverage(self):
        enable(self.book)
        remote = {'host':'cluster', 'root':'/scratch/project'}
        before = {'root':remote['root'], 'complete':True, 'entries':{}}
        allocation = self.start(remote=remote, remote_inventory=before)
        self.assertTrue(allocation['remote']['observed'])
        after = {**before, 'entries':{'rogue.txt':{'kind':'file','size':3,'mtime_ns':1}}}
        result = audit(self.book, 'trial', remote_inventory=after)
        self.assertEqual(result['remote']['changes']['created'], ['rogue.txt'])
        self.assertEqual(result['remote']['outside_task_roots'], ['rogue.txt'])
        self.assertFalse(result['remote']['identity_verified'])
        self.assertFalse(audit(self.book, 'trial')['remote']['observed'])
        self.assertFalse(check(self.book, 'trial', 'main', ['/etc/rogue'], host='cluster')['allowed'])
        with self.assertRaisesRegex(NotebookError, 'immutable'):
            self.start(remote={**remote, 'root':'/other'})
        with self.assertRaisesRegex(NotebookError, 'relative path'):
            audit(self.book, 'trial', remote_inventory={**before, 'entries':{'../escape':{}}})

    def test_inventory_is_bounded_and_does_not_follow_symlinks(self):
        (self.root/'link').symlink_to(self.root.parent, target_is_directory=True)
        (self.root/'a').write_text('data')
        scanned = inventory(self.root)
        self.assertEqual(scanned['entries']['link']['kind'], 'symlink')
        self.assertFalse(any(k.startswith('link/') for k in scanned['entries']))
        with patch('workspace_inventory.MAX_ENTRIES', 1):
            limited = inventory(self.root)
        self.assertFalse(limited['complete'])
        self.assertEqual(len(limited['entries']), 1)

    def test_disabled_project_and_missing_remote_baseline_are_explicit(self):
        with self.assertRaisesRegex(NotebookError, 'disabled'):
            self.start()
        enable(self.book)
        self.start(remote={'host':'cluster','root':'/scratch/project'})
        result = audit(self.book, 'trial', {'root':'/scratch/project','complete':True,'entries':{}})
        self.assertIsNone(result['remote']['changes'])
        self.assertFalse(result['remote']['complete'])
        enable(self.book)
        self.assertEqual(self.start()['experiment_id'], result['experiment_id'])

    def test_incomplete_inventory_does_not_invent_creation_or_deletion(self):
        item = {'kind':'file', 'size':1, 'mtime_ns':1}
        old = {'complete':False, 'entries':{'old.txt':item}}
        new = {'complete':False, 'entries':{'new.txt':item}}
        changes = diff(old, new)
        self.assertEqual(changes['created'], [])
        self.assertEqual(changes['removed'], [])
        self.assertEqual(changes['unresolved_after'], ['new.txt'])
        self.assertEqual(changes['unresolved_before'], ['old.txt'])

    def test_repeated_audit_of_an_unchanged_workspace_is_identical(self):
        """A content fingerprint is useless if the tool's own lock makes it unique."""
        enable(self.book)
        self.start()
        first = audit(self.book, 'trial')
        second = audit(self.book, 'trial')
        self.assertEqual(first['snapshot_sha256'], second['snapshot_sha256'])
        self.assertEqual(second['local']['changes']['modified'], [])
        self.assertEqual(second['local']['changes']['created'], [])
        self.assertFalse(any('lock' in name for name in second['local']['changes']['modified']))

    def test_malformed_markers_fail_without_rewriting_user_text(self):
        from governance import END
        p = self.root/'AGENTS.md'
        original = END + '\nUser text\n' + BEGIN
        p.write_text(original)
        with self.assertRaisesRegex(NotebookError, 'Ambiguous'):
            enable(self.book)
        self.assertEqual(p.read_text(), original)
