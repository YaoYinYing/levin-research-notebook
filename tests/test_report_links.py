"""The readable directory must point at originals and must never eat an earlier delivery."""
import base64
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT/'mcp'/'runner'))
from notebook import Notebook
from report_links import sync

# A real 1x1 PNG. The renderer opens accepted figures, so placeholder bytes fail finalize.
TINY_PNG = base64.b64decode('iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg==')


class ReportLinkTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.workspace = Path(temp.name).resolve()
        self.n = Notebook(self.workspace)
        self.initial = self.n.init('task', 'agent', 'Link task', 'Point at originals')
        self.eid = self.initial['experiment_id']
        self.directory = Path(self.initial['manifest_path']).parent
        self.reading = self.workspace/'levin_report'
        self.figures = []

    def artifact(self, role, name):
        path = self.directory/'data'/name
        path.write_text('evidence\n', encoding='utf-8')
        return self.n.register_artifact(self.eid, dict(role=role, location=str(path),
                                                       description='Test evidence'))['artifact_id']

    def figure(self, name='fig1_result.png'):
        """A figure needs a successful run behind it; that provenance is not optional."""
        data, script = self.artifact('input', 'input-%s.txt' % name), self.artifact('script', 'run-%s.py' % name)
        run = self.n.register_run(self.eid, {'backend':'local', 'execution_status':'success',
            'command':'python analysis.py', 'parameters':{'seed':0},
            'environment':{'python':sys.version}, 'input_ids':[data, script]})['run_id']
        path = self.workspace/'levin_notebook'/'experiments'/self.eid/'figures'/name
        path.write_bytes(TINY_PNG)
        entry = self.n.register_artifact(self.eid, {'role':'figure', 'location':str(path),
            'description':'result figure', 'input_ids':[data], 'script_id':script, 'run_id':run})
        self.figures.append(entry)
        return entry

    def finalize(self, interpretation='First reading'):
        # A record with no method stays unsubstantiated, and finalize rightly blocks it.
        self.n.checkpoint(self.eid, 'agent', 'method', 'Ran %s' % interpretation)
        return self.n.finalize(self.eid, 'success', interpretation, 'Synthetic only',
                               {'beneficial':True, 'reason':'Shows the result',
                                'figure_ids':[f['artifact_id'] for f in self.figures], 'reviewed_by':'test'})

    def test_finalize_points_at_the_original_figure_and_the_report(self):
        self.figure()
        result = self.finalize()
        self.assertTrue(result['finalized'])
        original = self.workspace/'levin_notebook'/'experiments'/self.eid/'figures'/'fig1_result.png'
        shown = self.reading/'figures'/'fig1_result.png'
        self.assertTrue(shown.is_symlink())
        self.assertEqual(shown.resolve(), original.resolve())
        latest = self.reading/'latest.pdf'
        self.assertTrue(latest.is_symlink())
        self.assertEqual(latest.resolve().name, 'report.pdf')
        self.assertTrue(latest.resolve().is_file())
        self.assertTrue((self.reading/('latest-%s.pdf' % self.eid[:8])).is_symlink())
        self.assertEqual(result['report_links']['warnings'], [])

    def test_second_finalize_keeps_the_earlier_delivery(self):
        self.figure()
        self.finalize('First reading')
        pointer = self.reading/('latest-%s.pdf' % self.eid[:8])
        first_target = pointer.resolve()
        second = self.finalize('Second reading, revised')
        second_pdf = pointer.resolve()
        self.assertNotEqual(first_target, second_pdf)
        self.assertTrue(first_target.is_file(), 'an earlier delivered report must stay reachable')
        self.assertEqual(len(list((self.reading/'reports').glob('*.pdf'))), 2)
        self.assertEqual(len(second['report_links']['reports']['created']), 1)
        self.assertEqual((self.reading/'latest.pdf').resolve(), second_pdf)

    def test_remote_style_finalize_writes_an_index_and_no_symlink(self):
        """A Remote deployment cannot return a symlink, so none may be created."""
        self.figure()
        self.n.checkpoint(self.eid, 'agent', 'method', 'Ran remote style')
        result = self.n.finalize(self.eid, 'success', 'Remote reading', 'Synthetic only',
                                 {'beneficial': True, 'reason': 'Shows the result',
                                  'figure_ids': [f['artifact_id'] for f in self.figures],
                                  'reviewed_by': 'test'}, readable_links=False)
        self.assertTrue(result['finalized'])
        self.assertEqual(result['report_links']['mode'], 'index')
        self.assertTrue((self.reading/'README.md').is_file())
        self.assertFalse((self.reading/'figures').exists())
        self.assertFalse((self.reading/'latest.pdf').is_symlink())
        text = (self.reading/'README.md').read_text(encoding='utf-8')
        self.assertIn('fig1_result.png', text)
        self.assertIn('最新', text)

    def test_repeat_sync_adds_nothing_and_never_replaces_a_real_file(self):
        self.figure()
        self.finalize()
        again = sync(self.n, self.eid)
        self.assertEqual(again['figures']['linked'], [])
        self.assertEqual(again['reports']['created'], [])
        self.assertEqual(len(again['figures']['already_present']), 1)
        squatter = self.reading/'figures'/'fig2_mine.png'
        squatter.parent.mkdir(parents=True, exist_ok=True)
        squatter.write_text('a real file the user put here')
        self.figure('fig2_mine.png')
        result = sync(self.n, self.eid)
        self.assertEqual(squatter.read_text(), 'a real file the user put here')
        self.assertTrue(any('real file' in warning for warning in result['warnings']))
        self.assertTrue((self.reading/'figures'/('%s-fig2_mine.png' % self.eid[:8])).is_symlink())
