"""Domain regression tests; all workspaces are retained for inspection.
Run: <venv>/bin/python -m unittest discover -s tests -p test_notebook.py -v
"""
from __future__ import annotations

import os
import copy
import hashlib
import json
import multiprocessing
import socket
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'mcp' / 'runner'))
from notebook import Notebook, NotebookError
import notebook

# Artifact root is overridable so the suite runs on any machine; the default is a
# process-local temp directory, never a hard-coded home path.
SCRATCH = Path(os.environ.get("NOTEBOOK_TEST_SCRATCH")
               or Path(tempfile.gettempdir()) / "levin-research-notebook-tests" / "core-tests")

def concurrent_writer(workspace, agent, queue):
    try:
        n = Notebook(workspace)
        r = n.init('shared', agent, 'Shared task', 'Exercise process serialization')
        for index in range(4):
            n.checkpoint(r['experiment_id'], agent, 'note', f'{agent}:{index}', request_id=f'{agent}-{index}')
        queue.put({'ok': True, 'experiment_id': r['experiment_id']})
    except Exception as exc:
        queue.put({'ok': False, 'error': repr(exc)})

class NotebookTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        SCRATCH.mkdir(parents=True, exist_ok=True)
        cls.session = Path(tempfile.mkdtemp(prefix='suite-', dir=SCRATCH))
        print(f'\nRetained test workspaces: {cls.session}', flush=True)

    def setUp(self):
        self.workspace = Path(tempfile.mkdtemp(prefix=self._testMethodName+'-', dir=self.session))
        self.n = Notebook(self.workspace)
        self.initial = self.n.init('task', 'agent-a', 'Synthetic task', 'Test evidence accounting')
        self.eid = self.initial['experiment_id']
        self.directory = Path(self.initial['manifest_path']).parent

    def manifest(self):
        return json.loads(Path(self.initial['manifest_path']).read_text(encoding='utf-8'))

    def file(self, name='input.txt', content='immutable original\n'):
        p = self.directory / 'data' / name
        p.write_text(content, encoding='utf-8')
        return p

    def artifact(self, role='input', name='input.txt', **extra):
        p = self.file(name)
        return self.n.register_artifact(self.eid, dict(role=role, location=str(p), description='Test evidence', **extra))

    def run_record(self, **extra):
        return dict(backend='local', execution_status='success', command='python synthetic.py', parameters={'seed':0}, environment={'python':sys.version}, **extra)

    def figure_graph(self, status='success'):
        data = self.artifact('input')['artifact_id']
        script = self.artifact('script', 'analysis.py')['artifact_id']
        run = self.run_record(input_ids=[data,script])
        run['execution_status'] = status
        if status == 'failed': run['failure'] = 'Intentional test failure'
        rid = self.n.register_run(self.eid,run)['run_id']
        fig = self.artifact('figure', 'figure.svg', input_ids=[data],script_id=script,run_id=rid)['artifact_id']
        return data,script,rid,fig

    def test_init_is_idempotent_and_reopens(self):
        m = self.manifest()
        reopened = Notebook(self.workspace).init('task','agent-a','Synthetic task','Test evidence accounting')
        self.assertTrue(reopened['resumed'])
        self.assertEqual(reopened['experiment_id'],self.eid)
        self.assertEqual(m,self.manifest())
        self.assertTrue(Path(reopened['scratch_dir']).is_relative_to(self.workspace/'levin_scratch'))
        self.assertTrue((self.n.root/'.gitignore').is_file())

    def test_resume_adds_agent_once_and_preserves_notes(self):
        notes=self.directory/'notes.md'; notes.write_text('Human notes stay here\n', encoding='utf-8')
        for _ in range(2): self.n.init('task','agent-b','Synthetic task','Test evidence accounting')
        m=self.manifest()
        self.assertEqual(m['agents'],['agent-a','agent-b'])
        self.assertEqual(m['revision'],2)
        self.assertEqual(notes.read_text(encoding='utf-8'),'Human notes stay here\n')

    def test_resume_identity_conflicts(self):
        before=self.manifest()
        with self.assertRaises(NotebookError): self.n.init('task','agent-a','Different title','Test evidence accounting')
        with self.assertRaises(NotebookError): self.n.init('task','agent-a','Synthetic task','Different objective')
        self.assertEqual(before,self.manifest())

    def test_checkpoint_request_id_deduplicates_and_conflicts(self):
        first=self.n.checkpoint(self.eid,'agent-a','note','First note',request_id='request-1')
        replay=self.n.checkpoint(self.eid,'agent-a','note','First note',request_id='request-1')
        self.assertEqual(first['checkpoint_id'],replay['checkpoint_id'])
        self.assertEqual(first['revision'],replay['revision'])
        self.assertTrue(replay['idempotent'])
        with self.assertRaisesRegex(NotebookError,'different content'):
            self.n.checkpoint(self.eid,'agent-a','note','Changed note',request_id='request-1')
        self.assertEqual(len(self.manifest()['checkpoints']),1)

    def test_request_ids_cannot_cross_operations(self):
        self.n.checkpoint(self.eid,'agent-a','note','Note',request_id='shared-id')
        with self.assertRaisesRegex(NotebookError,'different content'):
            self.n.register_artifact(self.eid,{'role':'input','location':str(self.file())},request_id='shared-id')

    def test_artifact_and_run_request_replay(self):
        art={'role':'input','location':str(self.file())}
        a=self.n.register_artifact(self.eid,art,request_id='artifact-1')
        b=self.n.register_artifact(self.eid,art,request_id='artifact-1')
        self.assertEqual(a['artifact_id'],b['artifact_id'])
        run=self.run_record(input_ids=[a['artifact_id']])
        r=self.n.register_run(self.eid,run,request_id='run-1')
        self.assertEqual(r['run_id'],self.n.register_run(self.eid,run,request_id='run-1')['run_id'])

    def test_concurrent_processes_agents_and_checkpoints(self):
        ctx=multiprocessing.get_context('spawn'); queue=ctx.Queue()
        workers=[ctx.Process(target=concurrent_writer,args=(str(self.workspace),f'worker-{i}',queue)) for i in range(4)]
        # Windows starts a fresh interpreter per worker and locks files more slowly, so
        # a deadline measured on macOS fails there on timing rather than on a lost write.
        deadline=180 if sys.platform=='win32' else 45
        for p in workers: p.start()
        for p in workers:
            p.join(deadline)
            if p.is_alive(): p.terminate(); p.join(); self.fail(f'Concurrent worker exceeded {deadline} second test deadline')
            self.assertEqual(p.exitcode,0)
        results=[queue.get(timeout=5) for _ in workers]
        self.assertTrue(all(r['ok'] for r in results),results)
        self.assertEqual(len({r['experiment_id'] for r in results}),1)
        eid=results[0]['experiment_id']; m=self.n._load(eid)
        self.assertEqual(len(m['checkpoints']),16)
        self.assertEqual(len(m['agents']),4)
        self.assertEqual(m['revision'],20)
        self.assertTrue(self.n.validate(eid)['valid'])

    def test_failed_run_requires_details_and_preserves_failure(self):
        run=self.run_record(); run['execution_status']='failed'
        with self.assertRaisesRegex(NotebookError,'failure information'): self.n.register_run(self.eid,run)
        run['failure']='Intentional synthetic exception'
        rid=self.n.register_run(self.eid,run)['run_id']
        self.n.checkpoint(self.eid,'agent-a','failure','Calculation failed as recorded',[rid],execution_status='failed')
        self.assertEqual(self.manifest()['execution_status'],'failed')
        self.assertIn('Intentional synthetic exception',(self.directory/'record.md').read_text(encoding='utf-8'))

    def test_external_reference_is_unverified_without_contact(self):
        result=self.n.register_artifact(self.eid,{'role':'raw','location':'s3://example-bucket/data.csv','sha256':'a'*64})
        self.assertEqual(result['availability'],'external_unverified')
        self.assertEqual(result['checksum_origin'],'supplied_unverified')
        v=self.n.validate(self.eid)
        self.assertTrue(v['valid']); self.assertTrue(any('not contacted or verified' in w for w in v['warnings']))

    def test_external_credentials_and_unsafe_schemes_rejected(self):
        for location in ['https://user:password@example.org/file','https://example.org/file?token=abc','https://example.org/file#token','file:///etc/passwd','ftp://example.org/a']:
            with self.subTest(location=location),self.assertRaises(NotebookError): self.n.location(location)

    def test_missing_local_reference_is_recorded_then_invalid(self):
        a=self.n.register_artifact(self.eid,{'role':'raw','location':'missing.csv'})
        self.assertEqual(a['availability'],'missing')
        v=self.n.validate(self.eid)
        self.assertFalse(v['valid']); self.assertIn('missing local file',' '.join(v['errors']))

    def test_raw_registration_never_mutates_original(self):
        p=self.file(); original=p.read_bytes(); before=p.stat().st_mtime_ns
        a=self.n.register_artifact(self.eid,{'role':'raw','location':str(p)})
        self.assertEqual(a['sha256'],hashlib.sha256(original).hexdigest())
        self.assertEqual(p.read_bytes(),original); self.assertEqual(p.stat().st_mtime_ns,before)

    def test_raw_change_rejected_and_manifest_retained(self):
        p=self.file(); self.n.register_artifact(self.eid,{'role':'raw','location':str(p)})
        before=self.manifest(); p.write_text('Changed externally\n', encoding='utf-8')
        with self.assertRaisesRegex(NotebookError,'Raw evidence changed'):
            self.n.register_artifact(self.eid,{'role':'raw','location':str(p)})
        self.assertEqual(before,self.manifest())
        self.assertFalse(self.n.validate(self.eid)['valid'])

    def test_input_refresh_cannot_rebind_an_existing_conclusion(self):
        target = self.file('measured.csv', 'value\n1\n')
        artifact = {'role': 'input', 'location': str(target)}
        aid = self.n.register_artifact(self.eid, artifact)['artifact_id']
        self.n.checkpoint(self.eid, 'agent-a', 'conclusion', 'The measured value is one.', [aid])
        before = self.manifest()
        revisions = set((self.directory / 'revisions').iterdir())
        target.write_text('value\n999\n', encoding='utf-8')
        with self.assertRaisesRegex(NotebookError, 'Input evidence changed'):
            self.n.register_artifact(self.eid, artifact)
        self.assertEqual(self.manifest(), before)
        self.assertEqual(set((self.directory / 'revisions').iterdir()), revisions)
        self.assertFalse(self.n.validate(self.eid)['valid'])
        target.write_text('value\n1\n', encoding='utf-8')
        refreshed = self.n.register_artifact(self.eid, artifact)
        self.assertEqual(refreshed['artifact_id'], aid)
        self.assertTrue(self.n.validate(self.eid)['valid'])

    def test_raw_and_input_refresh_cannot_erase_a_recorded_checksum(self):
        from unittest.mock import patch
        for role in ('raw', 'input'):
            with self.subTest(role=role):
                target = self.file(role + '.csv')
                artifact = {'role': role, 'location': str(target)}
                recorded = self.n.register_artifact(self.eid, artifact)
                before = self.manifest()
                target.unlink()
                for supplied in (None, recorded['sha256']):
                    with self.subTest(supplied=supplied), self.assertRaisesRegex(NotebookError, 'evidence changed'):
                        self.n.register_artifact(self.eid, {**artifact, **({'sha256': supplied} if supplied else {})})
                    self.assertEqual(self.manifest(), before)
                target.write_text('changed and now above the hash budget', encoding='utf-8')
                with patch.object(notebook, 'HASH_BUDGET', 1):
                    with self.assertRaisesRegex(NotebookError, 'evidence changed'):
                        self.n.register_artifact(self.eid, {**artifact, 'sha256': recorded['sha256']})
                self.assertEqual(self.manifest(), before)

    def test_raw_and_input_may_not_live_in_scratch(self):
        p=Path(self.initial['scratch_dir'])/'raw.txt'; p.write_text('test', encoding='utf-8')
        for role in ('raw','input'):
            with self.subTest(role=role),self.assertRaisesRegex(NotebookError,'scratch'):
                self.n.register_artifact(self.eid,{'role':role,'location':str(p)})

    def test_supplied_bad_checksum_rejected(self):
        with self.assertRaisesRegex(NotebookError,'checksum'):
            self.n.register_artifact(self.eid,{'role':'input','location':str(self.file()),'sha256':'0'*64})
        self.assertEqual(self.manifest()['artifacts'],[])

    def test_changed_and_deleted_evidence_detected(self):
        self.artifact(); p=self.directory/'data'/'input.txt'; p.write_text('tampered', encoding='utf-8')
        self.assertIn('checksum mismatch',' '.join(self.n.validate(self.eid)['errors']))
        p.unlink()
        self.assertIn('missing local file',' '.join(self.n.validate(self.eid)['errors']))

    def test_markdown_preserves_provenance_and_manual_edits(self):
        _,_,rid,fig=self.figure_graph()
        self.n.checkpoint(self.eid,'agent-a','conclusion','Synthetic evidence only',[fig,rid])
        path=self.directory/'record.md'; md=path.read_text(encoding='utf-8')
        for expected in (fig,rid,'sha256','environment','Synthetic evidence only','科学可复现'):
            self.assertIn(expected,md)
        path.write_text(md+'\nHuman annotation\n', encoding='utf-8')
        self.assertTrue(any('differs' in w for w in self.n.validate(self.eid)['warnings']))
        self.n.checkpoint(self.eid,'agent-a','note','Regenerate view')
        preserved=list((self.directory/'revisions').glob('human-record-*.md'))
        self.assertEqual(len(preserved),1); self.assertIn('Human annotation',preserved[0].read_text(encoding='utf-8'))
        self.assertEqual(path.read_text(encoding='utf-8'),Notebook.markdown(self.manifest()))

    def test_unsupported_conclusions_and_dangling_references_rejected(self):
        for evidence in ([],['unknown']):
            with self.subTest(evidence=evidence),self.assertRaises(NotebookError):
                self.n.checkpoint(self.eid,'agent-a','conclusion','Unsupported',evidence)
        with self.assertRaises(NotebookError): self.artifact('derived',input_ids=['unknown'])

    def test_figure_requires_complete_provenance(self):
        p=self.file('figure.svg')
        for extra in ({},{'input_ids':['unknown']},{'script_id':'unknown'},{'run_id':'unknown'}):
            with self.subTest(extra=extra),self.assertRaises(NotebookError):
                self.n.register_artifact(self.eid,dict(role='figure',location=str(p),**extra))
        self.assertEqual(self.manifest()['artifacts'],[])

    def test_figure_provenance_and_run_status_verified(self):
        self.figure_graph(status='wip')
        v=self.n.validate(self.eid)
        self.assertFalse(v['valid']); self.assertIn('not successful',' '.join(v['errors']))

    def test_valid_figure_graph_and_run_output_update(self):
        data,script,rid,fig=self.figure_graph()
        self.n.register_run(self.eid,self.run_record(id=rid,input_ids=[data,script],output_ids=[fig]))
        self.assertEqual(len(self.manifest()['runs']),1)
        self.assertTrue(self.n.validate(self.eid)['valid'])

    def test_integrity_duplicate_ids_and_dangling_links(self):
        self.figure_graph(); m=self.manifest()
        m['artifacts'].append(copy.deepcopy(m['artifacts'][0]))
        self.assertIn('Duplicate evidence identifiers',self.n.validate_manifest(m)['errors'])
        m=self.manifest(); m['artifacts'][-1]['script_id']='missing'
        self.assertIn('invalid script reference',' '.join(self.n.validate_manifest(m)['errors']))

    def test_finalization_blocks_missing_assessment_and_unfinished_runs(self):
        self.n.checkpoint(self.eid,'agent-a','method','Synthetic method')
        self.n.register_run(self.eid,{**self.run_record(),'execution_status':'wip'})
        result=self.n.finalize(self.eid,'success','Inconclusive','Synthetic only',None)
        self.assertFalse(result['finalized']); self.assertEqual(result['report']['render_state'],'blocked')
        self.assertIn('Unfinished run remains',result['validation']['errors'])
        self.assertIn('Visualization assessment required',result['validation']['errors'])
        self.assertIsNone(result['report']['pdf_path'])
        self.assertTrue((self.workspace/result['report']['source_path']).is_file())

    def test_index_reports_invalid_manifest_and_keeps_valid_rows(self):
        bad=self.n.root/'experiments'/('exp-'+'f'*32); bad.mkdir(); (bad/'manifest.json').write_text('{broken', encoding='utf-8')
        rows,errors=self.n.index()
        self.assertEqual([r['experiment_id'] for r in rows],[self.eid])
        self.assertEqual(len(errors),1); self.assertEqual(errors[0]['experiment_id'],bad.name)
        self.assertEqual(self.n.index(query='no-match')[0],[])

    def test_invalid_neighbor_does_not_block_healthy_resume(self):
        bad=self.n.root/'experiments'/('exp-'+'f'*32); bad.mkdir(); (bad/'manifest.json').write_text('{broken', encoding='utf-8')
        resumed=self.n.init('task','agent-a','Synthetic task','Test evidence accounting')
        self.assertEqual(resumed['experiment_id'],self.eid)

    def test_schema_rejection_rolls_back_manifest_and_revisions(self):
        before=self.manifest(); revisions=set((self.directory/'revisions').iterdir())
        with self.assertRaises(Exception):
            self.n.checkpoint(self.eid,'agent-a','invalid-kind','Rejected checkpoint')
        self.assertEqual(before,self.manifest())
        self.assertEqual(revisions,set((self.directory/'revisions').iterdir()))
        self.assertEqual((self.directory/'record.md').read_text(encoding='utf-8'),Notebook.markdown(before))

    def test_finalize_pdf_replay_and_report_integrity(self):
        try:
            from pypdf import PdfReader
        except ImportError:
            self.skipTest("pypdf is a test-only dependency; install it to read the rendered PDF")
            return
        self.n.checkpoint(self.eid,'agent-a','method','Synthetic method; no physical validation')
        args=(self.eid,'success','Inconclusive synthetic test','No empirical data',{'beneficial':False,'reason':'No numerical result to plot','figure_ids':[],'reviewed_by':'automated test'})
        result=self.n.finalize(*args,request_id='final-1')
        self.assertTrue(result['finalized'],result)
        pdf=self.workspace/result['report']['pdf_path']
        self.assertGreater(len(PdfReader(str(pdf)).pages),0)
        replay=self.n.finalize(*args,request_id='final-1')
        self.assertEqual(replay['report']['id'],result['report']['id'])
        self.assertEqual(len(self.manifest()['reports']),1)
        self.assertTrue(self.n.validate(self.eid)['valid'])
        pdf.write_bytes(pdf.read_bytes()+b'\nchanged')
        self.assertIn('Changed report pdf_path',self.n.validate(self.eid)['errors'])

    def test_failed_experiment_can_finalize_with_evidence_of_failure(self):
        self.n.checkpoint(self.eid,'agent-a','failure','Intentional demonstration failure')
        r=self.n.finalize(self.eid,'failed','No result available','Synthetic test',{'beneficial':False,'reason':'No result generated','figure_ids':[],'reviewed_by':'automated test'})
        self.assertTrue(r['finalized'],r)
        self.assertEqual(self.manifest()['execution_status'],'failed')

    def test_figure_script_reference_must_have_script_role(self):
        aid=self.artifact()['artifact_id']
        rid=self.n.register_run(self.eid,self.run_record(input_ids=[aid]))['run_id']
        with self.assertRaisesRegex(NotebookError,'script'):
            self.artifact('figure','plot.svg',input_ids=[aid],script_id=aid,run_id=rid)

    def test_index_search_and_pagination(self):
        self.n.init('task-2','agent-a','Other title','Different objective')
        self.assertEqual(len(self.n.index()[0]),2)
        self.assertEqual(len(self.n.index(limit=1,offset=1)[0]),1)
        self.assertEqual(self.n.index(query='SYNTHETIC')[0][0]['experiment_id'],self.eid)

    def test_managed_root_and_artifact_symlinks_rejected(self):
        outside=Path(tempfile.mkdtemp(prefix='symlink-target-',dir=self.session))
        workspace=Path(tempfile.mkdtemp(prefix='symlink-workspace-',dir=self.session))
        (workspace/'levin_notebook').symlink_to(outside,target_is_directory=True)
        with self.assertRaisesRegex(NotebookError,'Symlink'): Notebook(workspace)
        p=self.file(); link=self.directory/'data'/'link.txt'; link.symlink_to(p)
        with self.assertRaisesRegex(NotebookError,'symlink'):
            self.n.register_artifact(self.eid,{'role':'raw','location':str(link)})

    def test_task_agent_and_experiment_path_escapes_rejected(self):
        for bad in ('../escape','/tmp/escape','a/b','..'):
            with self.subTest(bad=bad),self.assertRaises(NotebookError): self.n.init(bad,'agent-a','Title','Objective')
            with self.subTest(agent=bad),self.assertRaises(NotebookError): self.n.init('task',bad,'Synthetic task','Test evidence accounting')
            with self.subTest(experiment=bad),self.assertRaises(NotebookError): self.n._load(bad)

    def test_reference_outside_workspace_is_explicit_external(self):
        external=Path(tempfile.mkdtemp(prefix='external-',dir=self.session))/'original.txt'; external.write_text('original', encoding='utf-8')
        self.n.register_artifact(self.eid,{'role':'raw','location':str(external)})
        a=self.manifest()['artifacts'][0]
        self.assertTrue(a['external']); self.assertEqual(a['location'],str(external))
        self.assertEqual(external.read_text(encoding='utf-8'),'original')

    def test_report_symlink_cannot_create_outside_workspace(self):
        outside=Path(tempfile.mkdtemp(prefix='report-escape-',dir=self.session))
        reports=self.directory/'reports'; reports.rmdir(); reports.symlink_to(outside,target_is_directory=True)
        self.n.checkpoint(self.eid,'agent-a','method','Synthetic method')
        with self.assertRaises(NotebookError):
            self.n.finalize(self.eid,'success','Inconclusive','Synthetic only',{'beneficial':False,'reason':'No quantitative result','figure_ids':[],'reviewed_by':'test'})
        self.assertEqual(list(outside.iterdir()),[], 'Finalize must reject before creating a directory outside the workspace')
    def test_validate_reports_finalize_gates_as_final_readiness(self):
        v = self.n.validate(self.eid)
        self.assertTrue(v['valid'], 'a fresh wip record is structurally valid')
        self.assertFalse(v['final_readiness']['valid'])
        self.assertTrue(any('Stored execution_status is wip' in e for e in v['final_readiness']['errors']))
    def test_blocked_finalize_does_not_commit_terminal_execution_status(self):
        result = self.n.finalize(self.eid, 'success', 'Interpretation', 'Synthetic limitation',
                                 {'beneficial': False, 'reason': 'No result', 'figure_ids': [], 'reviewed_by': 'test'})
        self.assertFalse(result['finalized'])
        self.assertEqual(result['report']['render_state'], 'blocked')
        self.assertEqual(self.manifest()['execution_status'], 'wip',
                         'a blocked finalization must not let the index claim success')
        self.assertEqual(result['report']['requested_execution_status'], 'success')
    def test_terminal_status_commits_when_gates_pass(self):
        script = self.workspace/'analysis.py'; script.write_text('print(1)\n', encoding='utf-8')
        run = self.n.register_run(self.eid, {'backend': 'local', 'execution_status': 'success',
                                             'command': 'python analysis.py', 'environment': {'python': '3.11'}})
        self.n.checkpoint(self.eid, 'agent-a', 'method', 'Deterministic synthetic procedure')
        done = self.n.finalize(self.eid, 'success', 'Supported within scope', 'Synthetic only',
                               {'beneficial': False, 'reason': 'No quantitative result', 'figure_ids': [], 'reviewed_by': 'test'})
        self.assertTrue(done['finalized'])
        self.assertEqual(self.manifest()['execution_status'], 'success')
        self.assertEqual(self.n.validate(self.eid)['final_readiness']['errors'], [])
        del run
    def test_index_combines_query_terms_with_and(self):
        self.n.checkpoint(self.eid, 'agent-a', 'observation', 'Arrhenius slope fitted over denaturation traces')
        self.assertEqual(len(self.n.index('denaturation Arrhenius')[0]), 1)
        self.assertEqual(len(self.n.index('denaturation absentterm')[0]), 0)
        self.assertEqual(len(self.n.index('denaturation')[0]), 1)
    def test_registration_warns_when_no_checksum_exists(self):
        absent = self.n.register_artifact(self.eid, {'role': 'derived', 'location': 'not-yet-written.csv',
                                                    'description': 'Produced later'})
        self.assertEqual(absent['availability'], 'missing')
        self.assertTrue(any('absent' in w for w in absent['warnings']))
        original = notebook.HASH_BUDGET
        try:
            notebook.HASH_BUDGET = 8
            large = self.n.register_artifact(self.eid, {'role': 'derived', 'location': str(self.file('evidence.csv')),
                                                        'description': 'Over the hashing budget'})
        finally:
            notebook.HASH_BUDGET = original
        self.assertIsNone(large['sha256'])
        self.assertTrue(any('budget' in w for w in large['warnings']))

    def test_external_reference_warns_without_claiming_size(self):
        result = self.n.register_artifact(self.eid, {'role': 'derived', 'location': 's3://bucket/run.tar',
                                                     'description': 'HPC output'})
        self.assertEqual(result['availability'], 'external_unverified')
        self.assertTrue(any('not contacted' in w for w in result['warnings']))
        self.assertFalse(any('budget' in w for w in result['warnings']))

    def test_index_covers_run_and_artifact_fields(self):
        data = self.artifact('input', 'fit_batch_model.py')
        self.n.register_run(self.eid, {'backend': 'local', 'execution_status': 'failed',
                                       'command': 'python fit_batch_model.py', 'failure': 'under-determined design',
                                       'environment': {'python': '3.11'}, 'input_ids': [data['artifact_id']]})
        self.assertEqual(len(self.n.index('fit_batch_model.py')[0]), 1)
        self.assertEqual(len(self.n.index('under-determined')[0]), 1)
        self.assertEqual(len(self.n.index('fit_batch_model.py absentterm')[0]), 0)

    def test_reregistering_a_late_file_refreshes_instead_of_duplicating(self):
        target = self.directory / 'data' / 'late_results.csv'
        first = self.n.register_artifact(self.eid, {'role': 'derived', 'location': str(target),
                                                    'description': 'produced later'})
        self.assertEqual(first['availability'], 'missing')
        self.assertIn('missing local file', str(self.n.validate(self.eid)['errors']))
        target.write_text('x,y\n1,2\n', encoding='utf-8')
        second = self.n.register_artifact(self.eid, {'role': 'derived', 'location': str(target),
                                                     'description': 'produced later'})
        self.assertTrue(second.get('refreshed'))
        self.assertEqual(second['artifact_id'], first['artifact_id'])
        self.assertEqual(len(self.manifest()['artifacts']), 1)
        self.assertEqual(self.n.validate(self.eid)['errors'], [])

    def test_raw_relocation_stays_separate_from_derived_record(self):
        target = self.file('shared.csv')
        derived = self.n.register_artifact(self.eid, {'role': 'derived', 'location': str(target), 'description': 'copy'})
        raw = self.n.register_artifact(self.eid, {'role': 'raw', 'location': str(target), 'description': 'original'})
        self.assertNotEqual(derived['artifact_id'], raw['artifact_id'])
        self.assertEqual(len(self.manifest()['artifacts']), 2)

    def test_raw_registered_absent_refreshes_when_the_file_appears(self):
        target = self.directory / 'data' / 'late_raw.csv'
        first = self.n.register_artifact(self.eid, {'role': 'raw', 'location': str(target), 'description': 'original export'})
        self.assertEqual(first['availability'], 'missing')
        target.write_text('value\n1\n', encoding='utf-8')
        second = self.n.register_artifact(self.eid, {'role': 'raw', 'location': str(target), 'description': 'original export'})
        self.assertTrue(second.get('refreshed'))
        self.assertEqual(second['artifact_id'], first['artifact_id'])
        self.assertEqual(second['availability'], 'local')
        self.assertEqual(len(self.manifest()['artifacts']), 1)
        self.assertEqual(self.n.validate(self.eid)['warnings'], [])

    def test_raw_refresh_still_rejects_changed_content(self):
        target = self.file('raw_immutable.csv', 'first\n')
        recorded = self.n.register_artifact(self.eid, {'role': 'raw', 'location': str(target), 'description': 'original'})
        target.write_text('second\n', encoding='utf-8')
        with self.assertRaises(NotebookError):
            self.n.register_artifact(self.eid, {'role': 'raw', 'location': str(target), 'description': 'original'})
        self.assertEqual([a['id'] for a in self.manifest()['artifacts']], [recorded['artifact_id']])

    def test_retry_after_blocked_finalize_reuses_the_same_request_id(self):
        attempt = self.n.finalize(self.eid, 'success', 'Interpretation', 'Synthetic limitation',
                                  {'beneficial': False, 'reason': 'No result', 'figure_ids': [], 'reviewed_by': 'test'},
                                  request_id='finalize-attempt')
        self.assertFalse(attempt['finalized'])
        self.assertNotIn('finalize-attempt', self.manifest()['requests'])
        self.n.checkpoint(self.eid, 'agent-a', 'method', 'Procedure now recorded')
        retry = self.n.finalize(self.eid, 'success', 'Interpretation', 'Synthetic limitation',
                                {'beneficial': False, 'reason': 'No result', 'figure_ids': [], 'reviewed_by': 'test'},
                                request_id='finalize-attempt')
        self.assertTrue(retry['finalized'])
        self.assertTrue((self.workspace / retry['report']['pdf_path']).is_file())
        replay = self.n.finalize(self.eid, 'success', 'Interpretation', 'Synthetic limitation',
                                 {'beneficial': False, 'reason': 'No result', 'figure_ids': [], 'reviewed_by': 'test'},
                                 request_id='finalize-attempt')
        self.assertTrue(replay.get('idempotent'))

    def test_mutation_after_finalization_warns_that_the_report_is_stale(self):
        self.artifact('input')
        self.n.checkpoint(self.eid, 'agent-a', 'method', 'Procedure recorded')
        done = self.n.finalize(self.eid, 'success', 'Supported', 'Synthetic only',
                               {'beneficial': False, 'reason': 'No result', 'figure_ids': [], 'reviewed_by': 'test'})
        self.assertTrue(done['finalized'])
        self.assertFalse(any('stale' in w for w in self.n.validate(self.eid)['warnings']))
        self.n.checkpoint(self.eid, 'agent-a', 'observation', 'Later evidence')
        self.assertTrue(any('stale' in w for w in self.n.validate(self.eid)['warnings']))

    def test_unknown_experiment_id_reports_missing_record(self):
        with self.assertRaises(NotebookError) as caught:
            self.n._load('exp-' + 'f' * 32)
        self.assertIn('No experiment record exists', str(caught.exception))

    def test_optional_run_strings_may_be_empty(self):
        result = self.n.register_run(self.eid, {'backend': 'local', 'external_id': '', 'failure': '',
                                                'execution_status': 'success', 'command': 'python synthetic.py',
                                                'environment': {'python': '3.11'}})
        self.assertTrue(result['ok'])
        run = self.manifest()['runs'][0]
        self.assertEqual(run['external_id'], '')

    def test_paths_outside_the_workspace_are_flagged_as_non_portable(self):
        outside = Path(tempfile.mkdtemp(prefix='outside-', dir=self.session)) / 'machine_local.csv'
        outside.write_text('a\n1\n', encoding='utf-8')
        self.n.register_artifact(self.eid, {'role': 'input', 'location': str(outside), 'description': 'machine local'})
        self.assertTrue(any('not portable' in w for w in self.n.validate(self.eid)['warnings']))
        inside = self.artifact('input')
        self.assertFalse(any(inside['artifact_id'] in w and 'not portable' in w for w in self.n.validate(self.eid)['warnings']))

    def test_remote_sourced_data_must_name_host_and_original_path(self):
        target = self.file('traj_small.xtc', 'x' * 50)
        original = notebook.LARGE_COPY_BYTES
        notebook.LARGE_COPY_BYTES = 10000
        try:
            with self.assertRaises(NotebookError) as no_host:
                self.n.register_artifact(self.eid, {'role': 'derived', 'location': str(target),
                                                    'description': 'pulled result', 'source_origin': 'remote_copy'})
            self.assertIn('remote_host', str(no_host.exception))
            with self.assertRaises(NotebookError) as no_path:
                self.n.register_artifact(self.eid, {'role': 'derived', 'location': str(target), 'description': 'pulled result',
                                                    'source_origin': 'remote_copy', 'remote_host': 'hpc-node7'})
            self.assertIn('remote_path', str(no_path.exception))
            ok = self.n.register_artifact(self.eid, {'role': 'derived', 'location': str(target), 'description': 'pulled result',
                                                     'source_origin': 'remote_copy', 'remote_host': 'hpc-node7',
                                                     'remote_path': '/scratch/run42/out.csv'})
            self.assertTrue(ok['ok'])
            stored = self.manifest()['artifacts'][0]
            self.assertEqual((stored['remote_host'], stored['remote_path']), ('hpc-node7', '/scratch/run42/out.csv'))
        finally:
            notebook.LARGE_COPY_BYTES = original

    def test_remote_original_needs_permission_and_stays_remote_when_large(self):
        target = self.file('traj.xtc', 'x' * 50)
        original = notebook.LARGE_COPY_BYTES
        notebook.LARGE_COPY_BYTES = 10000
        try:
            with self.assertRaises(NotebookError) as denied:
                self.n.register_artifact(self.eid, {'role': 'raw', 'location': str(target), 'description': 'MD trajectory',
                                                    'source_origin': 'remote_copy', 'remote_host': 'hpc-node7',
                                                    'remote_path': '/scratch/run42/traj.xtc'})
            self.assertIn('remote_copy_permission', str(denied.exception))
            self.assertEqual(self.manifest()['artifacts'], [], 'a refused copy must not create a record')
            allowed = self.n.register_artifact(self.eid, {'role': 'raw', 'location': str(target), 'description': 'MD trajectory',
                                                          'source_origin': 'remote_copy', 'remote_host': 'hpc-node7',
                                                          'remote_path': '/scratch/run42/traj.xtc',
                                                          'remote_copy_permission': 'user approved 2026-11-06'})
            self.assertTrue(allowed['ok'])
            notebook.LARGE_COPY_BYTES = 0
            with self.assertRaises(NotebookError) as too_big:
                self.n.register_artifact(self.eid, {'role': 'raw', 'location': str(self.file('huge.xtc', 'y' * 40)),
                                                    'description': 'large original', 'source_origin': 'remote_copy',
                                                    'remote_host': 'hpc-node7', 'remote_path': '/scratch/huge.xtc',
                                                    'remote_copy_permission': 'user approved 2026-11-06'})
            self.assertIn('must stay on hpc-node7', str(too_big.exception))
        finally:
            notebook.LARGE_COPY_BYTES = original

    def test_external_reference_never_needs_a_permission_but_still_names_the_host(self):
        result = self.n.register_artifact(self.eid, {'role': 'raw', 'location': 'ssh://hpc/scratch/run.xtc',
                                                     'description': 'stays on the cluster'})
        self.assertEqual(result['availability'], 'external_unverified')
        with self.assertRaises(NotebookError):
            self.n.register_artifact(self.eid, {'role': 'raw', 'location': 's3://bucket/x.tar', 'description': 'archive',
                                                'source_origin': 'remote_copy'})

    def test_runs_record_the_executing_host(self):
        local = self.n.register_run(self.eid, {'backend': 'local', 'execution_status': 'success',
                                               'command': 'python synthetic.py', 'environment': {'python': '3.11'}})
        self.assertEqual(self.manifest()['runs'][0]['host'], socket.gethostname())
        with self.assertRaises(NotebookError) as remote:
            self.n.register_run(self.eid, {'backend': 'slurm', 'execution_status': 'success',
                                           'command': 'srun python synthetic.py', 'environment': {'python': '3.11'}})
        self.assertIn('must record host', str(remote.exception))
        slurm = self.n.register_run(self.eid, {'backend': 'slurm', 'host': 'hpc-node7', 'external_id': '48152',
                                               'execution_status': 'success', 'command': 'srun python synthetic.py',
                                               'environment': {'python': '3.11'}})
        self.assertTrue(slurm['ok'])
        record = (self.directory / 'record.md').read_text(encoding='utf-8')
        self.assertIn('| 执行主机 | ', record)
        self.assertIn('hpc-node7', record)
        self.assertIn('| `'+slurm['run_id']+'` | slurm | `hpc-node7` |', record)

    def test_invalid_source_origin_rejected(self):
        with self.assertRaises(NotebookError):
            self.n.register_artifact(self.eid, {'role': 'raw', 'location': str(self.file('x.csv')),
                                                'description': 'bad origin', 'source_origin': 'maybe'})

    def test_finalize_measures_space_change_since_init(self):
        target = self.file('measurement.csv', 'value\n1\n')
        self.artifact('input', 'other.csv')
        self.n.checkpoint(self.eid, 'agent-a', 'method', 'Procedure recorded')
        done = self.n.finalize(self.eid, 'success', 'Supported', 'Synthetic only',
                               {'beneficial': False, 'reason': 'No result', 'figure_ids': [], 'reviewed_by': 'test'})
        space = done['space_usage']
        self.assertIn('notebook', space['delta_since_init'])
        self.assertGreater(space['notebook']['bytes'], 0)
        self.assertGreaterEqual(space['delta_since_init']['notebook']['bytes'], 0)
        self.assertGreater(space['experiment']['files'], 0)
        self.assertFalse(space['notebook']['truncated'])
        report = (self.workspace / done['report']['source_path']).read_text(encoding='utf-8')
        self.assertIn('## 9. 数据空间统计', report)
        self.assertIn('相对立项时增量', report)

    def test_record_shows_copy_provenance_for_human_reviewers(self):
        target = self.file('traj.xtc', 'x')
        original = notebook.LARGE_COPY_BYTES
        try:
            notebook.LARGE_COPY_BYTES = 10000
            self.n.register_artifact(self.eid, {'role': 'raw', 'location': str(target), 'description': 'MD trajectory',
                                                'source_origin': 'remote_copy', 'remote_host': 'hpc-node7',
                                                'remote_path': '/scratch/run42/traj.xtc',
                                                'remote_copy_permission': 'user approved 2026-11-06'})
        finally:
            notebook.LARGE_COPY_BYTES = original
        record = (self.directory / 'record.md').read_text(encoding='utf-8')
        self.assertIn('远程来源', record)
        self.assertIn('主机 `hpc-node7`，原始路径 `/scratch/run42/traj.xtc`', record)
        self.assertIn('拷贝授权：user approved 2026-11-06', record)


class RegressionTests(unittest.TestCase):
    """Behaviours that a hand-off review found broken in a real campaign."""

    def setUp(self):
        root = Path(tempfile.mkdtemp(prefix='regression-', dir=SCRATCH))
        self.workspace = root
        self.n = Notebook(root)
        self.initial = self.n.init('task', 'agent-a', 'Regression task', 'Guard corrected behaviour')
        self.eid = self.initial['experiment_id']
        self.directory = Path(self.initial['manifest_path']).parent

    def manifest(self):
        return json.loads((self.directory / 'manifest.json').read_text(encoding='utf-8'))

    def file(self, name='input.txt', content='immutable original\n'):
        target = self.directory / 'data' / name
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(content, encoding='utf-8')
        return target

    def artifact(self, role='input', name='input.txt', **extra):
        return self.n.register_artifact(self.eid, dict(role=role, location=str(self.file(name)),
                                                       description='Test evidence', **extra))

    def run_record(self, **extra):
        return dict(backend='local', execution_status='success', command='python synthetic.py',
                    parameters={'seed': 0}, environment={'python': sys.version}, **extra)

    def finalize_ok(self, request_id='f'):
        return self.n.finalize(self.eid, 'success', 'Interpretation', 'Synthetic limitation',
                               {'beneficial': False, 'reason': 'No result', 'figure_ids': [], 'reviewed_by': 'test'},
                               request_id=request_id)

    def test_second_finalize_that_omits_lessons_keeps_the_stored_ones(self):
        self.n.checkpoint(self.eid, 'agent-a', 'method', 'Procedure recorded once')
        self.n.finalize(self.eid, 'success', 'First reading', 'Synthetic limitation',
                        {'beneficial': False, 'reason': 'No result', 'figure_ids': [], 'reviewed_by': 'test'},
                        lessons=['Never trust an unverified number'], request_id='one')
        self.n.checkpoint(self.eid, 'agent-a', 'observation', 'Second look')
        done = self.finalize_ok('two')
        self.assertTrue(done['finalized'])
        self.assertEqual(self.manifest()['lessons'], ['Never trust an unverified number'])

    def test_explicit_empty_lessons_clears_them(self):
        self.n.checkpoint(self.eid, 'agent-a', 'method', 'Procedure recorded once')
        self.n.finalize(self.eid, 'success', 'First reading', 'Synthetic limitation',
                        {'beneficial': False, 'reason': 'No result', 'figure_ids': [], 'reviewed_by': 'test'},
                        lessons=['Withdrawn lesson'], request_id='one')
        self.n.checkpoint(self.eid, 'agent-a', 'observation', 'Second look')
        self.n.finalize(self.eid, 'success', 'First reading', 'Synthetic limitation',
                        {'beneficial': False, 'reason': 'No result', 'figure_ids': [], 'reviewed_by': 'test'},
                        lessons=[], request_id='two')
        self.assertEqual(self.manifest()['lessons'], [])

    def test_unconventional_unit_blocks_until_acknowledged(self):
        self.n.checkpoint(self.eid, 'agent-a', 'method', 'Measured the distance')
        blocked = self.n.finalize(self.eid, 'success', 'Interpretation', 'Synthetic limitation',
                                  {'beneficial': False, 'reason': 'No result', 'figure_ids': [], 'reviewed_by': 'test'},
                                  quantities=[{'name': 'rmsd', 'value': 2.1, 'unit': 'nm', 'unit_acknowledged': False}],
                                  request_id='blocked')
        self.assertFalse(blocked['finalized'])
        accepted = self.n.finalize(self.eid, 'success', 'Interpretation', 'Synthetic limitation',
                                   {'beneficial': False, 'reason': 'No result', 'figure_ids': [], 'reviewed_by': 'test'},
                                   quantities=[{'name': 'rmsd', 'value': 2.1, 'unit': 'nm', 'unit_acknowledged': True}],
                                   request_id='accepted')
        self.assertTrue(accepted['finalized'])

    def test_unknown_quantity_name_needs_a_declared_dimension(self):
        self.n.checkpoint(self.eid, 'agent-a', 'method', 'Measured the attack distance')
        undecided = self.n.finalize(self.eid, 'success', 'Interpretation', 'Synthetic limitation',
                                    {'beneficial': False, 'reason': 'No result', 'figure_ids': [], 'reviewed_by': 'test'},
                                    quantities=[{'name': 'd_attack', 'value': 12.0, 'unit': 'Å'}],
                                    request_id='undecided')
        self.assertFalse(undecided['finalized'])
        declared = self.n.finalize(self.eid, 'success', 'Interpretation', 'Synthetic limitation',
                                   {'beneficial': False, 'reason': 'No result', 'figure_ids': [], 'reviewed_by': 'test'},
                                   quantities=[{'name': 'd_attack', 'value': 12.0, 'unit': 'Å', 'dimension': 'L'}],
                                   request_id='declared')
        self.assertTrue(declared['finalized'])
        wrong = self.n.finalize(self.eid, 'success', 'Interpretation', 'Synthetic limitation',
                                {'beneficial': False, 'reason': 'No result', 'figure_ids': [], 'reviewed_by': 'test'},
                                quantities=[{'name': 'd_attack', 'value': 12.0, 'unit': 'Å', 'dimension': 'M L^2 T^-2'}],
                                request_id='wrong')
        self.assertFalse(wrong['finalized'])

    def test_observation_and_method_can_be_superseded(self):
        first = self.n.checkpoint(self.eid, 'agent-a', 'observation', 'Value was 1.9', title='First reading')
        corrected = self.n.checkpoint(self.eid, 'agent-a', 'observation', 'Value was 2.4',
                                      title='Re-read after recalibration', supersedes=first['checkpoint_id'])
        self.assertTrue(corrected['ok'])
        method = self.n.checkpoint(self.eid, 'agent-a', 'method', 'Ran 10 ns')
        self.n.checkpoint(self.eid, 'agent-a', 'method', 'Ran 100 ns', supersedes=method['checkpoint_id'])
        record = (self.directory / 'record.md').read_text(encoding='utf-8')
        # The wrong value stays visible, struck through, so the record shows the correction.
        self.assertIn('~~First reading~~', record)
        self.assertIn('已由「Re-read after recalibration」更正', record)
        self.assertIn('~~方法~~（已由第 2 条方法更正）', record)

    def test_a_conclusion_may_not_supersede_a_failure_note(self):
        failed = self.n.checkpoint(self.eid, 'agent-a', 'failure', 'Solver diverged at step 40')
        with self.assertRaises(NotebookError):
            self.n.checkpoint(self.eid, 'agent-a', 'conclusion', 'Diverged', supersedes=failed['checkpoint_id'])

    def test_implementer_can_be_added_on_resume(self):
        resumed = Notebook(self.workspace).init('task', 'agent-b', 'Regression task', 'Guard corrected behaviour',
                                                implementer={'kind': 'agent', 'name': 'Reviewer', 'model': 'claude'})
        self.assertTrue(resumed['resumed'])
        self.assertEqual(self.manifest()['implementer'], {'kind': 'agent', 'name': 'Reviewer', 'model': 'claude'})
        # A second resume must not rewrite who did the work.
        Notebook(self.workspace).init('task', 'agent-b', 'Regression task', 'Guard corrected behaviour',
                                      implementer={'kind': 'user', 'name': 'Someone else'})
        self.assertEqual(self.manifest()['implementer']['name'], 'Reviewer')

    def test_implementer_as_a_string_explains_the_expected_shape(self):
        with self.assertRaises(NotebookError) as caught:
            self.n.init('task2', 'agent-a', 'Other task', 'Explain the shape',
                        implementer='{"kind": "agent"}')
        self.assertIn('implementer must be an object', str(caught.exception))

    def test_prune_reports_keeps_the_newest_success_and_all_revisions(self):
        data = self.directory / 'data' / 'in.csv'
        data.write_text('a\n1\n', encoding='utf-8')
        self.n.register_artifact(self.eid, {'role': 'input', 'location': str(data), 'description': 'Input'})
        self.n.checkpoint(self.eid, 'agent-a', 'method', 'Ran three finalizes')
        for index in range(3):
            self.assertTrue(self.finalize_ok(f'snapshot-{index}')['finalized'])
        before = len(list((self.directory / 'reports').iterdir()))
        self.assertEqual(before, 3)
        result = self.n.prune_reports(self.eid)
        self.assertEqual(result['removed_count'], 2)
        self.assertEqual(len(list((self.directory / 'reports').iterdir())), 1)
        self.assertEqual(len(self.manifest()['reports']), 1)
        self.assertTrue(self.n.validate(self.eid)['valid'])
        self.assertGreater(len(list((self.directory / 'revisions').iterdir())), 0)
        self.assertIn(result['kept'][0], [p.name for p in (self.directory / 'reports').iterdir()])

    def test_prune_reports_dry_run_deletes_nothing(self):
        data = self.directory / 'data' / 'in.csv'
        data.write_text('a\n1\n', encoding='utf-8')
        self.n.register_artifact(self.eid, {'role': 'input', 'location': str(data), 'description': 'Input'})
        self.n.checkpoint(self.eid, 'agent-a', 'method', 'Ran two finalizes')
        for index in range(2):
            self.finalize_ok(f'snapshot-{index}')
        plan = self.n.prune_reports(self.eid, dry_run=True)
        self.assertEqual(plan['removed_count'], 1)
        self.assertEqual(len(list((self.directory / 'reports').iterdir())), 2)

    def test_prune_reports_never_empties_a_record_with_only_blocked_attempts(self):
        self.finalize_ok('no-method-yet')  # blocked: no method checkpoint recorded
        self.assertTrue((self.directory / 'reports').is_dir())
        self.n.prune_reports(self.eid)
        self.assertGreaterEqual(len(list((self.directory / 'reports').iterdir())), 1)

    def test_validate_separates_delivered_reports_from_blocked_attempts(self):
        data = self.directory / 'data' / 'in.csv'
        data.write_text('a\n1\n', encoding='utf-8')
        self.n.register_artifact(self.eid, {'role': 'input', 'location': str(data), 'description': 'Input'})
        # A blocked attempt first: no method checkpoint yet.
        blocked = self.finalize_ok('blocked-attempt')
        self.assertEqual(blocked['report']['render_state'], 'blocked')
        self.n.checkpoint(self.eid, 'agent-a', 'method', 'Recorded the procedure')
        self.assertTrue(self.finalize_ok('delivered')['finalized'])
        summary = self.n.validate(self.eid)['reports']
        self.assertEqual(summary['total'], 2)
        self.assertEqual(summary['success'], 1)
        self.assertEqual(summary['blocked'], 1)
        self.assertEqual(summary['pending_snapshots'], 1)
        self.assertEqual(summary['latest_success'], self.manifest()['reports'][-1]['id'])

    def test_a_reference_id_works_wherever_an_id_works(self):
        self.artifact('input')
        # give a second artifact a caller-chosen alias, as a real record does
        target = self.file('alias.csv')
        aliased = self.n.register_artifact(self.eid, {'role': 'input', 'location': str(target),
                                                      'description': 'Aliased input',
                                                      'reference_id': 'alt-build-data'})['artifact_id']
        script = self.file('plot.py')
        self.n.register_artifact(self.eid, {'role': 'script', 'location': str(script),
                                            'description': 'Plotter', 'reference_id': 'b5-make'})
        # a run may name its inputs by alias and be updated by alias
        run = self.n.register_run(self.eid, dict(self.run_record(input_ids=['alt-build-data']),
                                                 reference_id='run-figs'))
        self.assertTrue(run['ok'])
        # a figure may name the script by alias
        figure = self.n.register_artifact(self.eid, {'role': 'figure', 'location': str(self.file('f.svg')),
                                                     'description': 'Figure', 'input_ids': ['alt-build-data'],
                                                     'script_id': 'b5-make', 'run_id': 'run-figs'})
        self.assertTrue(figure['ok'])
        # checkpoint evidence may be named by alias too
        note = self.n.checkpoint(self.eid, 'agent-a', 'observation', 'Looked at the trace',
                                 evidence_ids=['alt-build-data'])
        self.assertTrue(note['ok'])
        stored = self.manifest()
        resolved = next(c for c in stored['checkpoints'] if c['id'] == note['checkpoint_id'])
        self.assertEqual(resolved['evidence_ids'][0], aliased)

    def test_unknown_reference_reports_what_was_expected(self):
        with self.assertRaises(NotebookError) as caught:
            self.n.register_artifact(self.eid, {'role': 'figure', 'location': str(self.file('g.svg')),
                                                'description': 'Figure', 'input_ids': ['made-up'],
                                                'script_id': self.artifact('script', 'p.py')['artifact_id'],
                                                'run_id': 'nope'})
        message = str(caught.exception)
        self.assertIn('artifact_id', message)
        self.assertIn('reference_id', message)

    def test_update_run_by_alias_and_explain_a_wrong_id(self):
        self.artifact('input')
        self.n.register_run(self.eid, dict(self.run_record(), reference_id='run-figs'))
        updated = self.n.register_run(self.eid, dict(self.run_record(), id='run-figs', command='python v2.py'))
        self.assertTrue(updated['ok'])
        with self.assertRaises(NotebookError) as caught:
            self.n.register_run(self.eid, dict(self.run_record(), id='run-does-not-exist'))
        self.assertIn('omit run.id', str(caught.exception))

    def test_checkpoint_ids_are_not_evidence(self):
        evidence = self.artifact('input')['artifact_id']
        first = self.n.checkpoint(self.eid, 'agent-a', 'observation', 'First reading', evidence_ids=[evidence])
        with self.assertRaises(NotebookError) as caught:
            self.n.checkpoint(self.eid, 'agent-a', 'conclusion', 'Concluded', evidence_ids=[first['checkpoint_id']])
        self.assertIn('not checkpoint ids', str(caught.exception))

    def test_deliverable_is_a_role(self):
        result = self.n.register_artifact(self.eid, {'role': 'deliverable',
                                                    'location': str(self.file('briefing.html')),
                                                    'description': 'Human-facing briefing'})
        self.assertTrue(result['ok'])

    def test_a_figure_inherits_provenance_from_its_run(self):
        data = self.artifact('input')['artifact_id']
        script = self.artifact('script', 'plot.py')['artifact_id']
        run = self.n.register_run(self.eid, self.run_record(input_ids=[data, script]))['run_id']
        # only the run is named; inputs and script come from the run
        figure = self.n.register_artifact(self.eid, {'role': 'figure', 'location': str(self.file('f.svg')),
                                                     'description': 'Figure', 'run_id': run})
        self.assertTrue(figure['ok'])
        stored = next(a for a in self.manifest()['artifacts'] if a['id'] == figure['artifact_id'])
        self.assertEqual(stored['input_ids'], [data, script])
        self.assertEqual(stored['script_id'], script)

    def test_a_figure_without_any_provenance_still_fails(self):
        with self.assertRaises(NotebookError) as caught:
            self.n.register_artifact(self.eid, {'role': 'figure', 'location': str(self.file('h.svg')),
                                                'description': 'Figure'})
        self.assertIn('run that produced them', str(caught.exception))

    def test_index_can_report_per_record_counts(self):
        self.artifact('input')
        self.n.checkpoint(self.eid, 'agent-a', 'method', 'Procedure recorded')
        self.finalize_ok('one')
        rows, errors = self.n.index('', include_summary=True)
        self.assertEqual(errors, [])
        summary = rows[0]['summary']
        self.assertEqual(summary['artifacts'], 1)
        self.assertEqual(summary['artifact_roles'], {'input': 1})
        self.assertEqual(summary['checkpoints']['method'], 1)
        self.assertEqual(summary['reports'], 1)
        self.assertEqual(summary['quantities'], 0)
        # the default shape stays small
        plain, _errors = self.n.index('')
        self.assertNotIn('summary', plain[0])

    def test_an_alias_is_stored_as_the_canonical_id(self):
        # Registration accepted an alias but persisted it verbatim, so the record was
        # valid on write and invalid at validate.
        script = self.artifact('script', 'plot.py', reference_id='b5-make')['artifact_id']
        data = self.artifact('input', 'trace.csv', reference_id='alt-build-data')['artifact_id']
        run = self.n.register_run(self.eid, dict(self.run_record(input_ids=['alt-build-data']),
                                                 reference_id='run-figs'))['run_id']
        figure = self.n.register_artifact(self.eid, {'role': 'figure', 'location': str(self.file('f.svg')),
                                                     'description': 'Figure', 'input_ids': ['alt-build-data'],
                                                     'script_id': 'b5-make', 'run_id': 'run-figs'})
        stored = next(a for a in self.manifest()['artifacts'] if a['id'] == figure['artifact_id'])
        self.assertEqual(stored['input_ids'], [data])
        self.assertEqual(stored['script_id'], script)
        self.assertEqual(stored['run_id'], run)
        self.assertTrue(self.n.validate(self.eid)['valid'], self.n.validate(self.eid)['errors'])

    def test_updating_a_run_keeps_its_alias(self):
        self.artifact('input')
        self.n.register_run(self.eid, dict(self.run_record(), reference_id='run-figs'))
        self.n.register_run(self.eid, dict(self.run_record(), id='run-figs', command='python v2.py'))
        stored = self.manifest()['runs'][0]
        self.assertEqual(stored['reference_id'], 'run-figs')
        # and the alias still resolves afterwards
        self.assertTrue(self.n.register_run(self.eid, dict(self.run_record(), id='run-figs',
                                                            command='python v3.py'))['ok'])

    def test_refreshing_an_artifact_keeps_its_alias(self):
        self.artifact('input', reference_id='alt-build-data')
        self.artifact('input', reference_id=None)
        stored = self.manifest()['artifacts'][0]
        self.assertEqual(stored['reference_id'], 'alt-build-data')

    def test_recovery_and_notes_are_rendered(self):
        # `resume` and `note` were accepted, given ids, and never appeared anywhere,
        # while the skill tells the author to record recovery as `resume`.
        evidence = self.artifact('input')['artifact_id']
        self.n.checkpoint(self.eid, 'agent-a', 'resume', 'Picked up after the scheduler preempted the job',
                          title='第二天续做', evidence_ids=[evidence])
        self.n.checkpoint(self.eid, 'agent-a', 'note', 'Cluster noticeboard said node7 was rebooted',
                          title='环境备注')
        record = (self.directory / 'record.md').read_text(encoding='utf-8')
        self.assertRegex(record, r'## \d+\. 恢复与备注')
        self.assertIn('Picked up after the scheduler preempted the job', record)
        self.assertIn('Cluster noticeboard said node7 was rebooted', record)
        self.assertIn('**续做**', record)
        self.assertIn('**备注**', record)

    def test_a_record_without_notes_keeps_the_plain_spine(self):
        self.artifact('input')
        self.n.checkpoint(self.eid, 'agent-a', 'method', 'Procedure recorded')
        record = (self.directory / 'record.md').read_text(encoding='utf-8')
        self.assertNotIn('恢复与备注', record)

    def test_derived_from_records_the_campaign_hierarchy(self):
        parent = Notebook(self.workspace).init('parent-task', 'agent-a', 'Parent', 'Upstream work')['experiment_id']
        child = Notebook(self.workspace).init('child-task', 'agent-a', 'Child', 'Downstream work',
                                              derived_from=[parent])['experiment_id']
        manifest = json.loads((self.workspace / 'levin_notebook' / 'experiments' / child / 'manifest.json').read_text(encoding='utf-8'))
        self.assertEqual(manifest['derived_from'], [parent])

    def test_derived_from_rejects_an_id_that_is_not_an_experiment(self):
        with self.assertRaises(NotebookError):
            self.n.init('task3', 'agent-a', 'Third', 'Bad parent id', derived_from=['parent-task'])

    def test_cross_record_reference_without_a_declared_parent_warns(self):
        other = Notebook(self.workspace).init('other-task', 'agent-a', 'Other', 'Separate work')['experiment_id']
        other_manifest = self.workspace / 'levin_notebook' / 'experiments' / other / 'manifest.json'
        other_file = other_manifest.parent / 'data' / 'shared.csv'
        other_file.write_text('x\n1\n', encoding='utf-8')
        Notebook(self.workspace).register_artifact(other, {'role': 'input', 'location': str(other_file),
                                                           'description': 'Shared input'})
        self.n.checkpoint(self.eid, 'agent-a', 'method', 'Used the shared table')
        self.n.register_artifact(self.eid, {'role': 'input', 'location': str(other_file),
                                            'description': 'Borrowed from the other record'})
        warnings = self.n.validate(self.eid)['warnings']
        self.assertTrue(any('derived_from' in w and other in w for w in warnings))

    def test_declaring_the_parent_silences_the_cross_record_warning(self):
        other = Notebook(self.workspace).init('other-task', 'agent-a', 'Other', 'Separate work')['experiment_id']
        other_file = self.workspace / 'levin_notebook' / 'experiments' / other / 'data' / 'shared.csv'
        other_file.write_text('x\n1\n', encoding='utf-8')
        Notebook(self.workspace).register_artifact(other, {'role': 'input', 'location': str(other_file),
                                                           'description': 'Shared input'})
        declared = Notebook(self.workspace).init('task', 'agent-a', 'Regression task', 'Guard corrected behaviour',
                                                 derived_from=[other])['experiment_id']
        Notebook(self.workspace).register_artifact(declared, {'role': 'input', 'location': str(other_file),
                                                              'description': 'Borrowed from the other record'})
        Notebook(self.workspace).checkpoint(declared, 'agent-a', 'method', 'Used the shared table')
        warnings = Notebook(self.workspace).validate(declared)['warnings']
        self.assertFalse(any('derived_from' in w for w in warnings))


class RecordModelTests(unittest.TestCase):
    """0.12.0: the record model a real campaign review asked for."""

    def setUp(self):
        self.workspace = Path(tempfile.mkdtemp(prefix='model-', dir=SCRATCH))
        self.n = Notebook(self.workspace)
        self.eid = self.n.init('task', 'agent-a', 'Model task', 'Exercise the record model')['experiment_id']
        self.directory = Path(self.n._load(self.eid)['manifest_path']) if False else self.n._dir(self.eid)

    def write(self, name='f.png', content=b'A'):
        target = self.directory / 'data' / name
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(content)
        return target

    def png(self, name):
        """A real PNG: the renderer refuses anything Pillow cannot open, and a stub byte
        turns a numbering assertion into an unexplained render failure."""
        from PIL import Image
        path = self.directory / 'data' / name
        path.parent.mkdir(parents=True, exist_ok=True)
        Image.new('RGB', (400, 200), (120, 140, 160)).save(path)
        return path

    def figure_run(self):
        """A figure needs the run that produced it, so every figure test registers one.

        The run declares the script as its input, which lets the figure inherit both from
        `run_id` alone — the documented way to keep figure provenance honest.
        """
        script = self.directory / 'data' / 'plot.py'
        script.parent.mkdir(parents=True, exist_ok=True)
        script.write_text('# plot\n', encoding='utf-8')
        script_id = self.n.register_artifact(self.eid, dict(role='script', location=str(script),
                                                            description='plotting script'))['artifact_id']
        return self.n.register_run(self.eid, dict(backend='local', execution_status='success',
                                                  command='python plot.py', parameters={'seed': 0},
                                                  environment={'python': '3.11'},
                                                  input_ids=[script_id]))['run_id']

    def test_conditional_renders_in_its_own_section_without_evidence(self):
        observation = self.n.checkpoint(self.eid, 'a', 'observation', '界面 pLDDT 中位数 62.4，两 decoy 一致')['checkpoint_id']
        self.n.checkpoint(self.eid, 'a', 'conditional',
                          '若该界面结论成立，则静电模型作废；若不成立，则入口柔性是唯一解释',
                          title='两条互斥预测', refers_to=observation)
        record = (self.directory / 'record.md').read_text(encoding='utf-8')
        self.assertRegex(record, r'## \d+\. 条件推演与可证伪预测')
        self.assertIn('若该界面结论成立', record)
        self.assertIn('**结论解读**' if False else '依赖：', record)

    def test_conditional_without_refers_to_is_rejected(self):
        with self.assertRaises(Exception) as caught:
            self.n.checkpoint(self.eid, 'a', 'conditional', '若该结论成立则模型需要重写，这属于条件推演')
        self.assertIn('refers_to', str(caught.exception))

    def test_a_note_can_now_be_corrected_but_cannot_replace_a_finding(self):
        note = self.n.checkpoint(self.eid, 'a', 'note', '配色规范：colormap 用 viridis')['checkpoint_id']
        # A note is the kind most likely to be written wrong, and it used to be the only
        # kind that could never be corrected.
        self.n.checkpoint(self.eid, 'a', 'note', '配色规范更正：改用 cividis', supersedes=note)
        record = (self.directory / 'record.md').read_text(encoding='utf-8')
        self.assertIn('~~配色规范：colormap 用 viridis~~', record)
        self.assertIn('配色规范更正', record)
        finding = self.n.checkpoint(self.eid, 'a', 'observation', '界面接触数与该指标无相关')['checkpoint_id']
        with self.assertRaises(Exception) as caught:
            self.n.checkpoint(self.eid, 'a', 'note', '补充说明', supersedes=finding)
        self.assertIn('cannot replace', str(caught.exception))

    def test_refers_to_a_missing_checkpoint_is_rejected(self):
        with self.assertRaises(Exception) as caught:
            self.n.checkpoint(self.eid, 'a', 'observation', '观察内容够长的一段文字',
                              refers_to='checkpoint-' + '0' * 32)
        self.assertIn('does not exist', str(caught.exception))

    def test_refresh_counts_revisions_and_reports_metadata_changes(self):
        run = self.figure_run()
        target = self.write()
        first = self.n.register_artifact(self.eid, {'role': 'figure', 'location': str(target),
                                                    'description': 'ipTM matrix', 'run_id': run})
        target.write_bytes(b'rendered again')
        second = self.n.register_artifact(self.eid, {'role': 'figure', 'location': str(target),
                                                     'description': 'ipTM matrix, wider colour bar',
                                                     'run_id': run})
        self.assertTrue(second['refreshed'])
        self.assertEqual(second['revision'], 2)
        self.assertEqual(second['changed_fields'], ['description'])
        self.assertTrue(any('revision 1 -> 2' in w for w in second['warnings']))

    def test_a_changed_figure_warns_while_changed_raw_evidence_errors(self):
        run = self.figure_run()
        figure = self.write('fig.png')
        self.n.register_artifact(self.eid, {'role': 'figure', 'location': str(figure),
                                            'description': 'plot', 'run_id': run})
        figure.write_bytes(b'redrawn')
        verdict = self.n.validate(self.eid)
        self.assertTrue(any('checksum changed since revision 1' in w for w in verdict['warnings']))
        self.assertFalse(any('checksum mismatch' in e for e in verdict['errors']))
        raw = self.write('raw.csv')
        self.n.register_artifact(self.eid, {'role': 'raw', 'location': str(raw), 'description': 'measured'})
        raw.write_bytes(b'tampered')
        self.assertTrue(any('checksum mismatch' in e for e in self.n.validate(self.eid)['errors']))

    def test_an_accepted_changed_figure_blocks_finalize_until_refreshed(self):
        from PIL import Image
        from pypdf import PdfReader
        run = self.figure_run()
        target = self.png('accepted.png')
        artifact = {'role': 'figure', 'location': str(target), 'description': 'Accepted result', 'run_id': run}
        aid = self.n.register_artifact(self.eid, artifact)['artifact_id']
        self.n.checkpoint(self.eid, 'a', 'observation', 'Measured result shown in the accepted figure.', [aid])
        visual = {'beneficial': True, 'reason': 'Shows the measured result', 'figure_ids': [aid], 'reviewed_by': 'reviewer'}
        first = self.n.finalize(self.eid, 'success', 'Supported', 'Synthetic only', visual)
        self.assertTrue(first['finalized'])
        Image.new('RGB', (400, 200), 'red').save(target)
        readiness = self.n.validate(self.eid)['final_readiness']
        self.assertFalse(readiness['valid'])
        self.assertTrue(any(aid in error and 'accepted figure' in error for error in readiness['errors']))
        blocked = self.n.finalize(self.eid, 'success', 'Supported', 'Synthetic only', visual, request_id='accepted-retry')
        self.assertFalse(blocked['finalized'])
        self.assertEqual(blocked['report']['render_state'], 'blocked')
        self.assertIsNone(blocked['report']['pdf_path'])
        self.assertNotIn('accepted-retry', self.n._load(self.eid)['requests'])
        self.n.register_artifact(self.eid, artifact)
        done = self.n.finalize(self.eid, 'success', 'Supported', 'Synthetic only', visual, request_id='accepted-retry')
        self.assertTrue(done['finalized'])
        pdf = PdfReader(self.workspace / done['report']['pdf_path'])
        self.assertEqual(sum(len(page.images) for page in pdf.pages), 1)

    def test_accepted_figures_must_be_live_verified_local_raster_files(self):
        from unittest.mock import patch
        run = self.figure_run()
        target = self.png('local.png')
        aid = self.n.register_artifact(self.eid, {'role': 'figure', 'location': str(target),
                                                'description': 'Accepted result', 'run_id': run})['artifact_id']
        self.n.checkpoint(self.eid, 'a', 'observation', 'Measured result shown in the figure.', [aid])
        base = self.n._load(self.eid)
        base['execution_status'] = 'success'
        base['interpretation'] = 'Supported'
        base['limitations'] = 'Synthetic only'
        base['visualization'] = {'beneficial': True, 'reason': 'Shows the result',
                                 'figure_ids': [aid], 'reviewed_by': 'reviewer'}
        svg = self.write('vector.svg', b'<svg xmlns="http://www.w3.org/2000/svg"/>')
        cases = [
            {'location': 'https://example.org/figure.png'},
            {'location': str(svg)},
            {'sha256': None},
            {'retired': True},
        ]
        for fields in cases:
            with self.subTest(fields=fields):
                manifest = copy.deepcopy(base)
                next(a for a in manifest['artifacts'] if a['id'] == aid).update(fields)
                verdict = self.n.validate_manifest(manifest, final=True)
                self.assertFalse(verdict['valid'])
                self.assertTrue(any(aid in error and 'accepted figure' in error for error in verdict['errors']), verdict)
        with patch.object(notebook, 'HASH_BUDGET', target.stat().st_size - 1):
            verdict = self.n.validate_manifest(base, final=True)
        self.assertFalse(verdict['valid'])
        self.assertTrue(any(aid in error and 'accepted figure' in error for error in verdict['errors']), verdict)

    def test_accepted_figure_changed_after_validation_cannot_be_silently_omitted(self):
        from unittest.mock import patch
        run = self.figure_run()
        target = self.png('race.png')
        aid = self.n.register_artifact(self.eid, {'role': 'figure', 'location': str(target),
                                                'description': 'Accepted result', 'run_id': run})['artifact_id']
        self.n.checkpoint(self.eid, 'a', 'observation', 'Measured result shown in the figure.', [aid])
        validate = self.n.validate_manifest
        def validate_then_change(manifest, final=False):
            verdict = validate(manifest, final=final)
            if final:
                target.write_bytes(b'changed after validation')
            return verdict
        with patch.object(self.n, 'validate_manifest', side_effect=validate_then_change):
            done = self.n.finalize(self.eid, 'success', 'Supported', 'Synthetic only',
                                   {'beneficial': True, 'reason': 'Shows the result',
                                    'figure_ids': [aid], 'reviewed_by': 'reviewer'})
        self.assertFalse(done['finalized'])
        self.assertEqual(done['report']['render_state'], 'failed')
        self.assertIsNone(done['report']['pdf_path'])
        self.assertIn(aid, done['report']['error'])

    def test_retiring_an_artifact_clears_its_errors(self):
        run = self.figure_run()
        figure = self.write('stale.png')
        kept = self.n.register_artifact(self.eid, {'role': 'figure', 'location': str(figure),
                                                   'description': 'stale', 'run_id': run})
        figure.unlink()
        self.assertTrue(any('missing local file' in e for e in self.n.validate(self.eid)['errors']))
        self.n.register_artifact(self.eid, {'role': 'figure', 'location': str(self.write('new.png')),
                                            'description': 'replacement', 'run_id': run,
                                            'supersedes': kept['artifact_id']})
        self.assertFalse(any('missing local file' in e for e in self.n.validate(self.eid)['errors']))

    def test_two_artifacts_may_not_share_an_alias(self):
        self.n.register_artifact(self.eid, {'role': 'derived', 'location': str(self.write('a.csv')),
                                            'description': 'one', 'reference_id': 'shared'})
        with self.assertRaises(Exception) as caught:
            self.n.register_artifact(self.eid, {'role': 'derived', 'location': str(self.write('b.csv')),
                                                'description': 'two', 'reference_id': 'shared'})
        self.assertIn('must be unique', str(caught.exception))

    def test_prune_revisions_keeps_newest_and_human_edits(self):
        for index in range(6):
            self.n.checkpoint(self.eid, 'a', 'note', f'note number {index} recorded')
        revisions = self.directory / 'revisions'
        (revisions / ('human-record-' + 'a' * 32 + '.md')).write_text('hand edit', encoding='utf-8')
        listing = self.n.prune_revisions(self.eid, keep=2, dry_run=True)
        self.assertGreater(listing['removed_count'], 0)
        self.assertEqual(len(list(revisions.glob('*.json'))), listing['kept'] + listing['removed_count'])
        self.n.prune_revisions(self.eid, keep=2)
        self.assertEqual(len(list(revisions.glob('*.json'))), 2)
        self.assertTrue((revisions / ('human-record-' + 'a' * 32 + '.md')).is_file())

    def test_a_run_may_declare_its_script_and_a_figure_inherits_it(self):
        # The documented inheritance path was unreachable: a run had no script_id field, so
        # a figure could never inherit one from run_id alone.
        script = self.n.register_artifact(self.eid, {'role': 'script', 'location': str(self.write('plot.py')),
                                                     'description': 'plotting',
                                                     'reference_id': 'script-alias'})['artifact_id']
        data = self.n.register_artifact(self.eid, {'role': 'input', 'location': str(self.write('in.csv')),
                                                   'description': 'input', 'source_origin': 'local_original'})['artifact_id']
        run = self.n.register_run(self.eid, dict(backend='local', execution_status='success',
                                                 command='python plot.py', environment={'python': '3.11'},
                                                 script_id='script-alias', input_ids=[data]))
        manifest = self.n._load(self.eid)
        stored = next(r for r in manifest['runs'] if r['id'] == run['run_id'])
        self.assertEqual(stored['script_id'], script)
        figure = self.n.register_artifact(self.eid, {'role': 'figure', 'location': str(self.write('f.png')),
                                                    'description': 'plot', 'run_id': run['run_id']})
        fresh = self.n._load(self.eid)
        entry = next(a for a in fresh['artifacts'] if a['id'] == figure['artifact_id'])
        self.assertEqual(entry['script_id'], script)
        self.assertEqual(entry['input_ids'], [data])

    def test_exclude_accepts_an_alias_like_every_other_id_field(self):
        ghost = self.n.register_artifact(self.eid, {'role': 'derived', 'location': str(self.write('probe.csv')),
                                                    'description': 'probe output', 'reference_id': 'derived-b'})
        self.n.exclude(self.eid, 'a', ['derived-b'], 'probe output from debugging the recorder')
        manifest = self.n._load(self.eid)
        entry = next(a for a in manifest['artifacts'] if a['id'] == ghost['artifact_id'])
        self.assertTrue(entry['excluded'])

    def test_restoring_keeps_the_reason_it_was_set_aside(self):
        junk = self.n.checkpoint(self.eid, 'a', 'note', 'plugin returned 500, retried twice')['checkpoint_id']
        self.n.exclude(self.eid, 'a', [junk], 'recorder debugging, not the experiment')
        self.n.exclude(self.eid, 'a', [junk], 'scope review says it belongs', restore=True)
        entry = next(c for c in self.n._load(self.eid)['checkpoints'] if c['id'] == junk)
        self.assertFalse(entry['excluded'])
        self.assertEqual(entry['exclusion_reason'], 'recorder debugging, not the experiment')
        self.assertEqual(entry['restored_reason'], 'scope review says it belongs')
        self.assertTrue(entry['restored_at'])

    def test_index_finds_a_record_by_the_quantity_it_reports(self):
        self.n.checkpoint(self.eid, 'a', 'method', 'Measured the assembly')
        self.n.finalize(self.eid, 'success', 'Inconclusive', 'Narrow', 
                        {'beneficial': False, 'reason': 'none', 'figure_ids': [], 'reviewed_by': 'a'},
                        quantities=[{'name': 'radius_of_gyration', 'value': 18, 'unit': 'Å'}],
                        request_id='q1')
        rows, _errors = self.n.index('radius_of_gyration')
        self.assertEqual([row['experiment_id'] for row in rows], [self.eid])

    def test_skills_used_are_recorded_and_rendered_in_materials(self):
        # Skills get updated and retired, so "how this was made" is not reproducible
        # unless the record says which skill, at which version.
        self.n.checkpoint(self.eid, 'a', 'method', 'Rendered the complex with a skill')
        self.n.finalize(self.eid, 'success', 'Structure looks right', 'Single conformer',
                        {'beneficial': False, 'reason': 'none', 'figure_ids': [], 'reviewed_by': 'test'},
                        skills=[{'name': 'pymol-visualization', 'scope': 'global', 'version': '1.2',
                                 'note': 'ray-traced the interface view'}], request_id='sk1')
        record = (self.directory / 'record.md').read_text(encoding='utf-8')
        self.assertIn('使用的技能', record)
        self.assertIn('pymol-visualization 1.2（global）', record)
        self.assertIn('ray-traced the interface view', record)

    def test_omitting_skills_on_a_later_finalize_keeps_them(self):
        self.n.checkpoint(self.eid, 'a', 'method', 'Ran the analysis')
        self.n.finalize(self.eid, 'success', 'First reading', 'Single conformer',
                        {'beneficial': False, 'reason': 'none', 'figure_ids': [], 'reviewed_by': 'test'},
                        skills=[{'name': 'levin-labnote', 'scope': 'plugin'}], request_id='sk2')
        self.n.checkpoint(self.eid, 'a', 'observation', 'Second look')
        self.n.finalize(self.eid, 'success', 'Second reading', 'Single conformer',
                        {'beneficial': False, 'reason': 'none', 'figure_ids': [], 'reviewed_by': 'test'},
                        request_id='sk3')
        self.assertEqual([s['name'] for s in self.n._load(self.eid)['skills']], ['levin-labnote'])

    def test_an_unknown_skill_scope_is_rejected(self):
        self.n.checkpoint(self.eid, 'a', 'method', 'Ran the analysis')
        with self.assertRaises(Exception) as caught:
            self.n.finalize(self.eid, 'success', 'Reading', 'Limit',
                            {'beneficial': False, 'reason': 'none', 'figure_ids': [], 'reviewed_by': 't'},
                            skills=[{'name': 'x', 'scope': 'wherever'}], request_id='sk4')
        self.assertIn('scope', str(caught.exception).lower())

    def test_audit_finds_claims_that_rest_on_nothing(self):
        # `validate` lets a lone observation stand; an audit must say so, because a claim
        # with no evidence is the shortest path from "we observed" to "we believe".
        self.n.checkpoint(self.eid, 'a', 'observation', '界面 pLDDT 在链界下降到 62，两 decoy 一致', title='无证据观察')
        report = self.n.audit(include_knowledge=False)
        codes = report['by_code']
        self.assertEqual(codes.get('claim_without_evidence'), 1)
        self.assertFalse(report['clean'])
        self.assertEqual(report['counts']['error'], 0)

    def test_audit_does_not_flag_evidence_that_is_actually_used(self):
        script = self.n.register_artifact(self.eid, {'role': 'script', 'location': str(self.write('plot.py')),
                                                     'description': 'plot'})['artifact_id']
        data = self.n.register_artifact(self.eid, {'role': 'input', 'location': str(self.write('in.csv')),
                                                   'description': 'input', 'source_origin': 'local_original'})['artifact_id']
        self.n.register_run(self.eid, dict(backend='local', execution_status='success',
                                          command='python plot.py', environment={'python': '3.11'},
                                          script_id=script, input_ids=[data]))
        self.n.checkpoint(self.eid, 'a', 'observation', '读数稳定', evidence_ids=[data])
        report = self.n.audit(include_knowledge=False)
        self.assertNotIn('script_never_executed', report['by_code'])
        self.assertNotIn('evidence_never_used', report['by_code'])
        self.assertNotIn('claim_without_evidence', report['by_code'])

    def test_audit_flags_a_successful_record_with_no_report(self):
        self.n.checkpoint(self.eid, 'a', 'method', 'Ran the analysis')
        manifest = self.n._load(self.eid)
        manifest['execution_status'] = 'success'
        self.n._save(manifest)
        report = self.n.audit(include_knowledge=False)
        self.assertIn('success_without_report', report['by_code'])
        self.assertEqual(report['counts']['error'], 1)

    def test_audit_flags_conclusions_with_no_figure_to_check_them(self):
        # The gap the user reported: analysis produced numbers and prose, no plot anyone could
        # look at, so every conclusion had to be taken on trust.
        table = self.n.register_artifact(self.eid, {'role': 'table', 'location': str(self.write('corridor.csv')),
                                                    'description': '廊道电位统计'})['artifact_id']
        self.n.checkpoint(self.eid, 'a', 'conclusion', '界面静电廊道是唯一幸存支柱', evidence_ids=[table])
        report = self.n.audit(include_knowledge=False)
        self.assertIn('no_visual_summary', report['by_code'])

    def test_audit_flags_a_visualization_reviewed_by_its_own_implementer(self):
        run = self.figure_run()
        self.n.register_artifact(self.eid, {'role': 'figure', 'location': str(self.write('f.png')),
                                            'description': 'plot', 'run_id': run})
        self.n.checkpoint(self.eid, 'a', 'method', 'Ran the analysis')
        manifest = self.n._load(self.eid)
        manifest['implementer'] = {'kind': 'agent', 'name': 'agent-a'}
        manifest['visualization'] = {'beneficial': True, 'reason': 'needed', 'figure_ids': [], 'reviewed_by': 'Agent-A'}
        self.n._save(manifest)
        report = self.n.audit(include_knowledge=False)
        self.assertIn('self_reviewed_visualization', report['by_code'])

    def test_audit_accepts_a_visualization_reviewed_independently(self):
        run = self.figure_run()
        self.n.register_artifact(self.eid, {'role': 'figure', 'location': str(self.write('f.png')),
                                            'description': 'plot', 'run_id': run})
        self.n.checkpoint(self.eid, 'a', 'method', 'Ran the analysis')
        manifest = self.n._load(self.eid)
        manifest['implementer'] = {'kind': 'agent', 'name': 'agent-a'}
        manifest['visualization'] = {'beneficial': True, 'reason': 'needed', 'figure_ids': [], 'reviewed_by': 'figure-reviewer'}
        self.n._save(manifest)
        report = self.n.audit(include_knowledge=False)
        self.assertNotIn('self_reviewed_visualization', report['by_code'])
        self.assertNotIn('no_visual_summary', report['by_code'])

    def test_audit_reports_that_it_is_not_a_judgement(self):
        # The boundary matters: code checks consistency, a reviewer checks inference.
        self.n.checkpoint(self.eid, 'a', 'method', 'Ran the analysis')
        report = self.n.audit(include_knowledge=False)
        self.assertIn('judgement', report['note'])
        self.assertIn('independent reviewer', report['note'])

    def skills_root(self, *names):
        root = Path(tempfile.mkdtemp(prefix='skills-', dir=SCRATCH))
        for name in names:
            (root / name).mkdir()
            (root / name / 'SKILL.md').write_text('# ' + name, encoding='utf-8')
        return root

    def test_the_catalog_is_seeded_into_the_workspace_once(self):
        # The plugin cache is replaced on upgrade, so a catalog living there would silently revert.
        catalog = self.workspace / 'levin_notebook' / 'capabilities.json'
        self.assertFalse(catalog.is_file())
        first = self.n.capabilities(self.eid)
        self.assertTrue(first['catalog']['seeded'])
        self.assertTrue(catalog.is_file())
        second = self.n.capabilities(self.eid)
        self.assertFalse(second['catalog']['seeded'])
        self.assertEqual(second['catalog']['path'], str(catalog))

    def test_editing_the_workspace_catalog_changes_the_plan(self):
        self.n.capabilities(self.eid)          # seed
        catalog = self.workspace / 'levin_notebook' / 'capabilities.json'
        data = json.loads(catalog.read_text(encoding='utf-8'))
        data['components']['lab-viewer'] = {'kind': 'skill', 'purpose': 'in-house viewer',
                                            'serves': ['molecular_visualization'],
                                            'source': {'type': 'unrecorded', 'value': ''},
                                            'keywords': ['viewer'], 'tag': {'type': 'unrecorded', 'value': ''},
                                            'depends_on': [], 'combine': []}
        data['intents']['molecular_visualization']['required_any'] = [['lab-viewer']]
        catalog.write_text(json.dumps(data, ensure_ascii=False), encoding='utf-8')
        eid = self.n.init('struct3', 'a', '界面结构', '分析蛋白界面残基与口袋')['experiment_id']
        plan = self.n.capabilities(eid)
        self.assertIn('lab-viewer', [i['id'] for i in plan['items']])

    def test_a_broken_catalog_names_the_file_instead_of_a_traceback(self):
        self.n.capabilities(self.eid)
        catalog = self.workspace / 'levin_notebook' / 'capabilities.json'
        catalog.write_text('{ not json', encoding='utf-8')
        with self.assertRaises(Exception) as caught:
            self.n.capabilities(self.eid)
        message = str(caught.exception)
        self.assertIn('not valid JSON', message)
        self.assertIn('capabilities.json', message)

    def test_a_catalog_naming_an_undefined_component_is_rejected(self):
        self.n.capabilities(self.eid)
        catalog = self.workspace / 'levin_notebook' / 'capabilities.json'
        data = json.loads(catalog.read_text(encoding='utf-8'))
        data['intents']['md_simulation']['recommended'] = ['never-defined']
        catalog.write_text(json.dumps(data, ensure_ascii=False), encoding='utf-8')
        with self.assertRaises(Exception) as caught:
            self.n.capabilities(self.eid)
        self.assertIn('never-defined', str(caught.exception))

    def test_figure_order_fixes_the_narrative_sequence_and_can_carry_labels(self):
        # Real failure: a report printed 图 1 over a caption that still said "Fig. 3", because
        # numbering followed page order and the author had no way to declare the intended one.
        run = self.figure_run()
        first = self.n.register_artifact(self.eid, {'role': 'figure', 'location': str(self.png('a.png')),
                                                    'description': 'Fig. 1 ：位点选择判据级联', 'run_id': run})['artifact_id']
        second = self.n.register_artifact(self.eid, {'role': 'figure', 'location': str(self.png('b.png')),
                                                     'description': 'Fig. 2a ：设计面三维落位', 'run_id': run})['artifact_id']
        self.n.checkpoint(self.eid, 'a', 'method', 'Ran the analysis')
        result = self.n.finalize(self.eid, 'success', 'Reading', 'Limit',
                                 {'beneficial': True, 'reason': 'needed', 'figure_ids': [second, first],
                                  'figure_order': [{'id': first, 'label': '1'}, {'id': second, 'label': '2a'}],
                                  'reviewed_by': 'reviewer'},
                                 request_id='fo1')
        self.assertTrue(result['finalized'], result.get('validation'))
        self.assertEqual(result['report']['render_state'], 'success')
        pdf = self.workspace / result['report']['pdf_path']
        self.assertTrue(pdf.is_file())
        import re as _re
        from pypdf import PdfReader
        flat = _re.sub(r'\s+', '', '\n'.join((pg.extract_text() or '') for pg in PdfReader(str(pdf)).pages))
        # The declared labels win over page order: 图 1 and 图 2a, not 图 2 and 图 1.
        self.assertIn('图1.Fig.1', flat)
        self.assertIn('图2a.Fig.2a', flat)

    def test_figure_order_must_name_declared_figures(self):
        run = self.figure_run()
        figure = self.n.register_artifact(self.eid, {'role': 'figure', 'location': str(self.png('c.png')),
                                                     'description': 'a plot', 'run_id': run})['artifact_id']
        self.n.checkpoint(self.eid, 'a', 'method', 'Ran the analysis')
        manifest = self.n._load(self.eid)
        manifest['visualization'] = {'beneficial': True, 'reason': 'needed', 'figure_ids': [figure],
                                     'figure_order': ['artifact-' + '0' * 32], 'reviewed_by': 'r'}
        self.n._save(manifest)
        verdict = self.n.validate_manifest(self.n._load(self.eid), final=True)
        self.assertTrue(any('figure_order' in e for e in verdict['errors']), verdict['errors'])

    def test_a_self_labelled_caption_is_fine_when_the_label_is_declared(self):
        run = self.figure_run()
        figure = self.n.register_artifact(self.eid, {'role': 'figure', 'location': str(self.png('d.png')),
                                                     'description': 'Fig. 2a ：落位', 'run_id': run})['artifact_id']
        self.n.checkpoint(self.eid, 'a', 'method', 'Ran the analysis')
        manifest = self.n._load(self.eid)
        manifest['visualization'] = {'beneficial': True, 'reason': 'needed', 'figure_ids': [figure],
                                     'figure_order': [{'id': figure, 'label': '2a'}], 'reviewed_by': 'r'}
        self.n._save(manifest)
        self.assertNotIn('caption_self_labelled', self.n.audit(include_knowledge=False)['by_code'])
        manifest['visualization']['figure_order'] = [figure]
        self.n._save(manifest)
        self.assertIn('caption_self_labelled', self.n.audit(include_knowledge=False)['by_code'])

    def test_a_structure_record_requires_a_viewer_but_not_an_md_runner(self):
        # "系综"/"模拟" also describe conformer ensembles; matching them once made a pure
        # structure analysis demand gromacs, i.e. ask the user to install something unusable.
        eid = self.n.init('structure', 'a', 'FoTO1–T5αH 界面结构机制',
                          '用 AF3 复合物与 BioEmu2 构象系综分析蛋白界面残基与口袋并输出报告图表')['experiment_id']
        plan = self.n.capabilities(eid)
        ids = {item['id'] for item in plan['items']}
        self.assertIn('pymol-visualization', ids)
        self.assertNotIn('gromacs', ids)
        self.assertNotIn('md_simulation', [i['intent'] for i in plan['intents']])

    def test_a_single_ambiguous_term_does_not_become_mandatory(self):
        eid = self.n.init('weak', 'a', '结构观察', '记录一次结构观察')['experiment_id']
        plan = self.n.capabilities(eid)
        required = [i['id'] for i in plan['items'] if i['tier'] == 'required']
        self.assertEqual(required, [])
        self.assertEqual(plan['blocking'], [])

    def test_an_installed_component_is_reported_available(self):
        root = self.skills_root('pymol-visualization')
        plan = self.n.capabilities(self.eid, skill_roots=[str(root)])
        item = next(i for i in plan['items'] if i['id'] == 'pymol-visualization') if any(
            i['id'] == 'pymol-visualization' for i in plan['items']) else None
        if item is None:
            eid = self.n.init('struct2', 'a', '结构机制', '分析蛋白界面残基与口袋')['experiment_id']
            item = next(i for i in self.n.capabilities(eid, skill_roots=[str(root)])['items']
                        if i['id'] == 'pymol-visualization')
        self.assertEqual(item['status'], 'available')

    def test_confirming_a_decision_needs_a_confirming_person(self):
        with self.assertRaises(Exception) as caught:
            self.n.confirm_capabilities(self.eid, 'a', 'conservative', '')
        self.assertIn('confirmed_by', str(caught.exception))

    def test_custom_mode_needs_the_ids_it_should_install(self):
        with self.assertRaises(Exception) as caught:
            self.n.confirm_capabilities(self.eid, 'a', 'custom', 'user')
        self.assertIn('custom', str(caught.exception))

    def test_conservative_installs_nothing_and_never_blocks(self):
        result = self.n.confirm_capabilities(self.eid, 'a', 'conservative', 'user')
        self.assertEqual(result['capabilities']['install'], [])
        self.assertFalse(any('still not installed' in w for w in self.n.validate(self.eid)['warnings']))

    def test_an_agreed_but_absent_required_component_blocks(self):
        eid = self.n.init('md', 'a', 'MD 模拟', 'gromacs 分子动力学模拟与轨迹分析')['experiment_id']
        self.n.confirm_capabilities(eid, 'a', 'required_only', 'user')
        errors = self.n.validate(eid)['errors']
        self.assertTrue(any('gromacs' in e and 'still not installed' in e for e in errors), errors)

    def test_a_record_without_a_capability_decision_is_flagged_at_finalize(self):
        self.n.checkpoint(self.eid, 'a', 'method', 'Ran the analysis')
        report = self.n.audit(include_knowledge=False)
        self.assertNotIn('capabilities', report['by_code'])
        verdict = self.n.validate_manifest(self.n._load(self.eid), final=True)
        self.assertTrue(any('capability decision recorded' in w for w in verdict['warnings']))

    def test_a_pause_stops_the_recorder_recording_itself(self):
        # Debugging the notebook tooling inside the same session used to write the debugging
        # process into the experiment, which then documented the recorder, not the science.
        pause = self.n.suspend(self.eid, 'a', 'pause', 'debugging the recorder itself, out of scope')
        self.assertTrue(pause['paused'])
        for call in (lambda: self.n.checkpoint(self.eid, 'a', 'note', 'MCP call failed, retried'),
                     lambda: self.n.register_artifact(self.eid, {'role': 'derived', 'location': str(self.write('dbg.csv')),
                                                                 'description': 'probe output'}),
                     lambda: self.n.register_run(self.eid, dict(backend='local', execution_status='success',
                                                               command='python probe.py',
                                                               environment={'python': '3.11'}))):
            with self.assertRaises(Exception) as caught:
                call()
            self.assertIn('Recording is paused', str(caught.exception))
        self.n.suspend(self.eid, 'a', 'resume')
        self.n.checkpoint(self.eid, 'a', 'note', 'recorded again after resume')
        record = (self.directory / 'record.md').read_text(encoding='utf-8')
        self.assertIn('recorded again after resume', record)

    def test_a_pause_needs_a_reason_and_cannot_nest(self):
        with self.assertRaises(Exception) as caught:
            self.n.suspend(self.eid, 'a', 'pause', 'debug')
        self.assertIn('reason', str(caught.exception))
        self.n.suspend(self.eid, 'a', 'pause', 'debugging the recorder itself')
        with self.assertRaises(Exception) as caught:
            self.n.suspend(self.eid, 'a', 'pause', 'debugging the recorder itself')
        self.assertIn('already paused', str(caught.exception))

    def test_the_suspension_window_is_stated_in_the_report(self):
        self.n.suspend(self.eid, 'a', 'pause', 'debugging the recorder itself')
        self.n.suspend(self.eid, 'a', 'resume')
        self.n.checkpoint(self.eid, 'a', 'method', 'Ran the real analysis')
        record = (self.directory / 'record.md').read_text(encoding='utf-8')
        self.assertIn('记录范围', record)
        self.assertIn('debugging the recorder itself', record)

    def test_excluding_an_entry_hides_it_without_deleting_it(self):
        junk = self.n.checkpoint(self.eid, 'a', 'note', 'plugin returned 500, retried twice')['checkpoint_id']
        self.n.checkpoint(self.eid, 'a', 'method', 'Ran the real analysis')
        self.n.exclude(self.eid, 'a', [junk], 'this is recorder debugging, not the experiment')
        record = (self.directory / 'record.md').read_text(encoding='utf-8')
        self.assertNotIn('plugin returned 500', record)
        self.assertIn('Ran the real analysis', record)
        # Not deleted: the manifest keeps it, and the report says it was set aside and why.
        self.assertTrue(any(c['id'] == junk and c.get('excluded')
                            for c in self.n._load(self.eid)['checkpoints']))
        self.assertIn(junk, record)
        self.assertIn('this is recorder debugging, not the experiment', record)
        self.n.exclude(self.eid, 'a', [junk], 'restoring after scope review', restore=True)
        self.assertIn('plugin returned 500', (self.directory / 'record.md').read_text(encoding='utf-8'))

    def test_exclusion_needs_a_reason(self):
        junk = self.n.checkpoint(self.eid, 'a', 'note', 'plugin returned 500, retried twice')['checkpoint_id']
        with self.assertRaises(Exception) as caught:
            self.n.exclude(self.eid, 'a', [junk], 'noise')
        self.assertIn('reason', str(caught.exception))

    def test_an_excluded_artifact_is_no_longer_citable(self):
        run = self.figure_run()
        ghost = self.n.register_artifact(self.eid, {'role': 'derived', 'location': str(self.write('ghost.csv')),
                                                    'description': 'probe output'})['artifact_id']
        self.n.exclude(self.eid, 'a', [ghost], 'probe output from debugging the recorder')
        with self.assertRaises(Exception) as caught:
            self.n.register_artifact(self.eid, {'role': 'figure', 'location': str(self.write('f.png')),
                                                'description': 'plot', 'run_id': run, 'input_ids': [ghost]})
        self.assertIn('Unknown artifact input reference', str(caught.exception))

    def test_excluded_artifacts_and_runs_do_not_prevent_finalize(self):
        run = self.n.register_run(self.eid, {'backend': 'local', 'execution_status': 'success',
                                            'command': 'python tooling_probe.py',
                                            'environment': {'python': '3.11'}})['run_id']
        artifact = self.n.register_artifact(self.eid, {'role': 'log', 'location': str(self.write('probe.log')),
                                                      'description': 'Recorder debug log'})['artifact_id']
        self.n.checkpoint(self.eid, 'a', 'method', 'Ran the actual scientific analysis.')
        for target in (artifact, run):
            self.n.exclude(self.eid, 'a', [target], 'Recorder debugging outside scientific scope')
            self.assertTrue(self.n.validate(self.eid)['valid'])
        manifest = self.n._load(self.eid)
        manifest['artifacts'].append(copy.deepcopy(manifest['artifacts'][0]))
        self.assertIn('Duplicate evidence identifiers', self.n.validate_manifest(manifest)['errors'])
        done = self.n.finalize(self.eid, 'success', 'Inconclusive', 'Synthetic only',
                               {'beneficial': False, 'reason': 'No quantitative result',
                                'figure_ids': [], 'reviewed_by': 'reviewer'})
        self.assertTrue(done['finalized'])
        for target in (artifact, run):
            self.assertIn(target, (self.workspace / done['report']['source_path']).read_text(encoding='utf-8'))

    def test_evidence_a_live_conclusion_leans_on_cannot_be_set_aside(self):
        run = self.figure_run()
        table = self.n.register_artifact(self.eid, {'role': 'table', 'location': str(self.write('t.csv')),
                                                    'description': 'measured values'})['artifact_id']
        self.n.checkpoint(self.eid, 'a', 'conclusion', '界面静电廊道是唯一幸存支柱', evidence_ids=[table])
        with self.assertRaises(Exception) as caught:
            self.n.exclude(self.eid, 'a', [table], 'tidying up the record')
        self.assertIn('cited by conclusion', str(caught.exception))

    def test_a_cited_figure_is_placed_next_to_the_finding_that_cites_it(self):
        run = self.figure_run()
        figure = self.n.register_artifact(self.eid, {'role': 'figure', 'location': str(self.write('cited.png')),
                                                     'description': '界面热图', 'run_id': run})['artifact_id']
        self.n.checkpoint(self.eid, 'a', 'observation', '界面 pLDDT 中位数 62.4，两 decoy 一致',
                          title='界面可信', evidence_ids=[figure])
        record = (self.directory / 'record.md').read_text(encoding='utf-8')
        marker = record.index(f'\\figure{{{figure}}}')
        claim = record.index('界面 pLDDT 中位数 62.4')
        # The plot follows the sentence that leans on it, before the next subsection.
        self.assertLess(claim, marker)
        self.assertLess(marker, record.index('### ', claim))

    def test_uncited_figures_are_named_once_in_a_single_warning(self):
        run = self.figure_run()
        for index in range(3):
            self.n.register_artifact(self.eid, {'role': 'figure', 'location': str(self.write(f'f{index}.png')),
                                                'description': f'图 {index}', 'run_id': run})
        warnings = [w for w in self.n.validate(self.eid)['warnings'] if '未被正文' in w]
        self.assertEqual(len(warnings), 1)
        self.assertIn('3 个图', warnings[0])
        self.assertIn('\\fig{', warnings[0])

    def test_materials_list_only_raw_and_input_evidence(self):
        run = self.figure_run()
        for index in range(4):
            self.n.register_artifact(self.eid, {'role': 'input', 'location': str(self.write(f'in{index}.csv')),
                                                'description': f'输入 {index}', 'source_origin': 'local_original'})
        self.n.register_artifact(self.eid, {'role': 'derived', 'location': str(self.write('out.csv')),
                                            'description': '派生结果'})
        self.n.register_artifact(self.eid, {'role': 'figure', 'location': str(self.write('p.png')),
                                            'description': '图', 'run_id': run})
        record = (self.directory / 'record.md').read_text(encoding='utf-8')
        section = record.split('## 4. ')[1].split('## 5. ')[0]
        self.assertIn('4 项，逐项见下', section)
        # A derived table is a result, not a material; it belongs to the results and the
        # appendix, not to the list of what the work consumed.
        self.assertNotIn('out.csv', section)
        self.assertNotIn('p.png', section)
        self.assertIn('in0.csv', section)

    def test_run_parameters_are_pointed_at_instead_of_pasted_into_a_cell(self):
        self.n.register_run(self.eid, dict(backend='local', execution_status='success', command='python a.py',
                                          parameters={'key_%d' % index: 'x' * 40 for index in range(6)},
                                          environment={'python': '3.11'}))
        record = (self.directory / 'record.md').read_text(encoding='utf-8')
        section = record.split('## 4. ')[1].split('## 5. ')[0]
        self.assertIn('逐条见附录「执行溯源」', section)
        self.assertNotIn('key_5', section)
        self.assertIn('key_5', record.split('## 工件与溯源')[1])

    def test_init_resumes_by_explicit_id_even_when_the_wording_changed(self):
        again = self.n.init('task', 'agent-b', 'Rewritten title by the parent session',
                            'The parent cannot reproduce the subagent wording', experiment_id=self.eid)
        self.assertEqual(again['experiment_id'], self.eid)
        self.assertTrue(again['resumed'])


if __name__ == '__main__':
    unittest.main(verbosity=2)
