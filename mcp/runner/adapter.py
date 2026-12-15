"""Thin Levin adapter; filesystem implementation also runs without MCP."""
from __future__ import annotations
import importlib.metadata
from levin_plugin_sdk import PluginError
from governance import CAPABILITIES


def preflight(context, arguments):
    checks=[]
    for package in ('jsonschema','filelock','reportlab','matplotlib','python-pptx'):
        try: checks.append({'name':package,'ready':True,'version':importlib.metadata.version(package)})
        except importlib.metadata.PackageNotFoundError: checks.append({'name':package,'ready':False})
    ready=all(c['ready'] for c in checks)
    # Font availability has to be visible before a report is rendered: a host with no
    # CJK face produces [U+XXXX] boxes, and that is not something to discover from the PDF.
    fonts=None
    try:
        from reporting import font_report
        fonts=font_report('scientific-cjk')
    except Exception as error:
        fonts={'error':str(error)}
    return {'ready':ready,'runtime_ready':ready,'model_ready':True,'source_ready':True,'checks':checks,'execution_location':context.execution_location,'integration':'project opt-in instructions; host hooks unavailable','governance':CAPABILITIES,'renderer':'reportlab','fonts':fonts,'remote_policy':'references only; notebook writes use selected filesystem'}


def invoke(operation, arguments, execution_location=None):
    a=dict(arguments)
    preview=a.pop('preview',False)
    workspace=a.pop('workspace_dir')
    if preview:
        return {'ok':True,'preview':True,'operation':operation,'note':'Schema-valid plan only; no record read, created or finalized. Domain execution is separately tested.'}
    try:
        from notebook import Notebook, NotebookError
        n=Notebook(workspace)
        if operation=='publish':
            from publication import publish
            return publish(n, a['sources'], a['brief'])
        if operation=='init': return n.init(**a)
        if operation=='checkpoint':
            a['eid']=a.pop('experiment_id'); a['body']=a.pop('text')
            return n.checkpoint(**a)
        if operation=='register_artifact':
            return n.register_artifact(a['experiment_id'],a['artifact'],a.get('request_id'))
        if operation=='register_run': return n.register_run(a['experiment_id'],a['run'],a.get('request_id'))
        if operation=='validate': return n.validate(a['experiment_id'])
        if operation=='finalize':
            a['eid']=a.pop('experiment_id')
            if execution_location is not None:
                # A symlink in the workspace cannot be handed back from a Remote deployment,
                # so there the readable directory is a plain index of relative paths.
                if execution_location != 'local':
                    a['readable_links']=False
            return n.finalize(**a)
        if operation=='prune_reports':
            return n.prune_reports(a['experiment_id'], a.get('keep','last-success'), a.get('dry_run',False))
        if operation=='suspend':
            return n.suspend(a['experiment_id'], a['agent_id'], a['action'], a.get('reason',''))
        if operation=='exclude':
            return n.exclude(a['experiment_id'], a['agent_id'], a['targets'], a['reason'], a.get('restore',False))
        if operation=='prune_revisions':
            return n.prune_revisions(a['experiment_id'], a.get('keep',20), a.get('dry_run',False))
        if operation=='capabilities':
            return n.capabilities(a['experiment_id'], a.get('skill_roots') or (), a.get('plugin_roots') or ())
        if operation=='confirm_capabilities':
            a['eid']=a.pop('experiment_id')
            return n.confirm_capabilities(**a)
        if operation=='audit':
            return n.audit(a.get('include_knowledge',True))
        if operation=='index':
            rows,errors=n.index(**a); return {'ok':True,'experiments':rows,'errors':errors,'count':len(rows)}
        raise NotebookError('Unknown operation')
    except PluginError:
        raise
    except Exception as e:
        raise PluginError(str(e),code='notebook_validation_error',stage=operation) from e


def invoke_workspace(operation, arguments):
    a = dict(arguments)
    workspace = a.pop('workspace_dir')
    if a.pop('preview', False):
        return {'ok': True, 'preview': True, 'operation': operation}
    try:
        from notebook import Notebook
        import governance
        return getattr(governance, operation)(Notebook(workspace), **a)
    except Exception as error:
        raise PluginError(str(error), code='workspace_governance_error', stage=operation) from error


def research_workspace_enable(context, arguments): return invoke_workspace('enable', arguments)
def research_workspace_begin(context, arguments): return invoke_workspace('begin', arguments)
def research_workspace_check(context, arguments): return invoke_workspace('check', arguments)
def research_workspace_audit(context, arguments): return invoke_workspace('audit', arguments)


def research_record_publish(context,arguments): return invoke('publish',arguments)
def research_record_init(context,arguments): return invoke('init',arguments)
def research_record_checkpoint(context,arguments): return invoke('checkpoint',arguments)
def research_record_register_artifact(context,arguments): return invoke('register_artifact',arguments)
def research_record_register_run(context,arguments): return invoke('register_run',arguments)
def research_record_validate(context,arguments): return invoke('validate',arguments)
def research_record_finalize(context,arguments): return invoke('finalize',arguments,getattr(context,'execution_location',None))
def research_record_capabilities(context,arguments): return invoke('capabilities',arguments)
def research_record_confirm_capabilities(context,arguments): return invoke('confirm_capabilities',arguments)
def research_record_audit(context,arguments): return invoke('audit',arguments)
def research_record_index(context,arguments): return invoke('index',arguments)
def research_record_prune_reports(context,arguments): return invoke('prune_reports',arguments)
def research_record_prune_revisions(context,arguments): return invoke('prune_revisions',arguments)
def research_record_suspend(context,arguments): return invoke('suspend',arguments)
def research_record_exclude(context,arguments): return invoke('exclude',arguments)

def invoke_knowledge(operation, arguments):
    """Knowledge lives beside the notebook and shares its workspace, so it needs its own
    entry point rather than another `if` inside invoke(): the two classes have different
    invariants and mixing them invites calling one with the other's ids."""
    a=dict(arguments)
    preview=a.pop('preview',False)
    workspace=a.pop('workspace_dir')
    if preview:
        return {'ok':True,'preview':True,'operation':operation,'note':'Schema-valid plan only; no knowledge entry read or written. Domain execution is separately tested.'}
    try:
        from notebook import NotebookError
        from knowledge import Knowledge
        k=Knowledge(workspace)
        if operation=='knowledge_upsert':
            return k.upsert(a.pop('entry'), a.pop('topic',None), a.pop('request_id',None))
        if operation=='knowledge_query':
            return k.query(a.pop('query',''), a.pop('kind',None), a.pop('tag',None),
                           a.pop('confidence',None), a.pop('basis',None), a.pop('topic',None),
                           a.pop('include_retired',False), a.pop('limit',50), a.pop('offset',0))
        if operation=='knowledge_candidates':
            return k.candidates(a.pop('include_promoted',False), a.pop('limit',100))
        if operation=='knowledge_validate': return k.validate()
        if operation=='knowledge_export': return k.export()
        raise NotebookError('Unknown knowledge operation')
    except PluginError:
        raise
    except Exception as e:
        raise PluginError(str(e),code='knowledge_validation_error',stage=operation) from e


def research_knowledge_upsert(context,arguments): return invoke_knowledge('knowledge_upsert',arguments)
def research_knowledge_query(context,arguments): return invoke_knowledge('knowledge_query',arguments)
def research_knowledge_candidates(context,arguments): return invoke_knowledge('knowledge_candidates',arguments)
def research_knowledge_validate(context,arguments): return invoke_knowledge('knowledge_validate',arguments)
def research_knowledge_export(context,arguments): return invoke_knowledge('knowledge_export',arguments)
