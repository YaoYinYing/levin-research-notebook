"""Capability catalog: what a record needs, what is installed, and what to do about it.

The catalog itself lives in JSON, not in this module, because it is the part a user edits: adding a
skill their lab uses, or retiring one, must not require forking the plugin. Two files matter:

    <plugin>/mcp/runner/capabilities.default.json   the shipped default, replaced on upgrade
    <workspace>/levin_notebook/capabilities.json    the working copy, seeded once, never overwritten

Seeding into the workspace is the whole point: the plugin cache is replaced on every upgrade, so a
catalog edited there would silently revert. A missing working copy is created from the default on
first use, and reported as `seeded` so the caller knows where to go and edit.

This module never installs anything. Installation changes the user's machine, so its job ends at a
proposal; the agent asks, the user decides, and `confirm_capabilities` records that decision.

Tiers, in the user's words:

    required      without it the task cannot start, or degrades so far it is not worth starting
    recommended   further improves record quality and efficiency
    substitute    an already-installed component that can serve the same role
    optional      everything else that serves this intent

Modes, recorded verbatim so a reader knows what was agreed:

    required_only  install only what the task cannot start without
    recommended    required plus recommended
    conservative   prefer what is already installed, install nothing
    custom         the exact set the user picked
    cancelled      proceed without installing anything
"""
from __future__ import annotations

import json
from pathlib import Path

from notebook import NotebookError

MODES = ('required_only', 'recommended', 'conservative', 'custom', 'cancelled')
# Where a component came from. `unrecorded` is a first-class answer: guessing an origin is worse
# than saying it is unknown, because a record citing the component inherits the claim.
SOURCE_TYPES = ('github_repo', 'adapted_from', 'built_in', 'unrecorded')
TAG_TYPES = ('version', 'tag', 'commit', 'branch', 'unrecorded')
MODE_LABELS = {
    'required_only': '默认：只安装不装就无法开展的部分',
    'recommended': '推荐：连推荐项一起安装，进一步提升质量与效率',
    'conservative': '保守：只用当前已装的兼容替代，不安装新组件',
    'custom': '自定义：由你指定装哪些',
    'cancelled': '取消：不安装任何组件，照现状继续',
}

DEFAULT_CATALOG = Path(__file__).resolve().parent / 'capabilities.default.json'


def _read(path):
    try:
        raw = path.read_text(encoding='utf-8')
    except OSError as error:
        raise NotebookError(f'capability catalog cannot be read at {path}: {error}')
    try:
        return json.loads(raw)
    except json.JSONDecodeError as error:
        # A hand-edited catalog is the expected case, so the error has to point at the file and line.
        raise NotebookError(f'capability catalog at {path} is not valid JSON: {error}')


def validate_catalog(data, path='capabilities.json'):
    """Shape and cross-reference check. A catalog that names a component it never defines would
    otherwise surface as a mysterious 'missing' entry rather than a broken file."""
    if not isinstance(data, dict):
        raise NotebookError(f'{path}: top level must be an object with "components" and "intents"')
    components = data.get('components')
    intents = data.get('intents')
    if not isinstance(components, dict) or not components:
        raise NotebookError(f'{path}: "components" must be a non-empty object')
    if not isinstance(intents, dict) or not intents:
        raise NotebookError(f'{path}: "intents" must be a non-empty object')
    for component_id, meta in components.items():
        if not isinstance(meta, dict):
            raise NotebookError(f'{path}: component {component_id!r} must be an object')
        if meta.get('kind') not in ('skill', 'plugin'):
            raise NotebookError(f'{path}: component {component_id!r} needs kind "skill" or "plugin"')
        for key in ('serves', 'keywords', 'depends_on', 'combine'):
            value = meta.get(key, [])
            if not isinstance(value, list):
                raise NotebookError(f'{path}: component {component_id!r} field {key!r} must be a list')
        # Cross-references must resolve: a dangling id would otherwise show up much later as a
        # component that is mysteriously never proposed.
        for key in ('depends_on', 'combine'):
            unknown = [c for c in meta.get(key, []) if c not in components]
            if unknown:
                raise NotebookError(f'{path}: component {component_id!r} field {key!r} names unknown '
                                    'component(s): ' + ', '.join(unknown))
        source = meta.get('source')
        if source is not None:
            if not isinstance(source, dict) or source.get('type') not in SOURCE_TYPES:
                raise NotebookError(f'{path}: component {component_id!r} source must be an object with '
                                    f'type in {SOURCE_TYPES}')
            if not isinstance(source.get('value'), str):
                raise NotebookError(f'{path}: component {component_id!r} source.value must be a string '
                                    '(use "unrecorded" when the origin could not be established)')
        tag = meta.get('tag')
        if tag is not None:
            if not isinstance(tag, dict) or tag.get('type') not in TAG_TYPES:
                raise NotebookError(f'{path}: component {component_id!r} tag must be an object with '
                                    f'type in {TAG_TYPES}')
            if not isinstance(tag.get('value'), str):
                raise NotebookError(f'{path}: component {component_id!r} tag.value must be a string')
    for name, profile in intents.items():
        if not isinstance(profile, dict):
            raise NotebookError(f'{path}: intent {name!r} must be an object')
        terms = profile.get('terms')
        if not isinstance(terms, list) or not terms:
            raise NotebookError(f'{path}: intent {name!r} needs a non-empty "terms" list')
        for group in profile.get('required_any') or []:
            if not isinstance(group, list) or not group:
                raise NotebookError(f'{path}: intent {name!r} "required_any" entries must be non-empty lists')
            unknown = [c for c in group if c not in components]
            if unknown:
                raise NotebookError(f'{path}: intent {name!r} requires unknown component(s): ' + ', '.join(unknown))
        unknown = [c for c in profile.get('recommended') or [] if c not in components]
        if unknown:
            raise NotebookError(f'{path}: intent {name!r} recommends unknown component(s): ' + ', '.join(unknown))
    return {'components': components, 'intents': intents}


def load(catalog_path):
    """Read the working catalog, seeding it from the shipped default when absent.

    Returns (catalog, intents, seeded, path).
    """
    path = Path(catalog_path).expanduser()
    seeded = False
    if not path.is_file():
        if not DEFAULT_CATALOG.is_file():
            raise NotebookError(f'no capability catalog at {path} and no shipped default at {DEFAULT_CATALOG}')
        data = _read(DEFAULT_CATALOG)
        validate_catalog(data, str(DEFAULT_CATALOG))
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
        seeded = True
    data = _read(path)
    checked = validate_catalog(data, str(path))
    return checked['components'], checked['intents'], seeded, str(path)


def _haystack(manifest):
    parts = [manifest.get('title') or '', manifest.get('objective') or '',
             manifest.get('purpose') or '', manifest.get('hypothesis') or '',
             manifest.get('expected_result') or '', manifest.get('record_type') or '']
    for entry in manifest.get('strategy') or []:
        parts.append(str(entry.get('text') or ''))
    return ' '.join(parts).lower()


def detect_intents(manifest, intents, limit=4):
    # Four, not three: a record that both predicts structures and runs MD would otherwise
    # lose one of them to an arbitrary tie-break between equal scores.
    """Which intents this record's own words point at, with the terms that matched.

    Keyword matching, deliberately: the plan returns the matched terms so a user can see why a
    component was proposed and override the tiering. An opaque classifier here would be worse than
    no classifier, because nobody could argue with it.
    """
    haystack = _haystack(manifest)
    scored = []
    for name, profile in intents.items():
        matched = [term for term in profile['terms'] if term in haystack]
        if matched:
            scored.append({'intent': name, 'label': profile.get('label') or name,
                           'matched': matched[:8], 'score': len(matched)})
    scored.sort(key=lambda item: (-item['score'], item['intent']))
    return scored[:limit]


def installed(component_id, kind, skill_roots, plugin_roots):
    """Is this component present under any root the caller told us about?

    The host decides where skills and plugins live; guessing an application-support path would make
    this module silently wrong on another machine, so roots are passed in.
    """
    if kind == 'skill':
        for root in skill_roots:
            if (Path(root).expanduser() / component_id / 'SKILL.md').is_file():
                return True
        return False
    for root in plugin_roots:
        base = Path(root).expanduser()
        if (base / component_id).is_dir() and any((base / component_id).iterdir()):
            return True
    return False


def plan(manifest, skill_roots=(), plugin_roots=(), catalog_path=DEFAULT_CATALOG):
    """Tiered component plan for this record. Read-only; proposes, never installs."""
    catalog, intents, seeded, path = load(catalog_path)
    detected = detect_intents(manifest, intents)
    skill_roots = [str(r) for r in skill_roots if str(r).strip()]
    plugin_roots = [str(r) for r in plugin_roots if str(r).strip()]
    status = {cid: installed(cid, meta['kind'], skill_roots, plugin_roots)
              for cid, meta in catalog.items()}

    items, blocking, seen = [], [], set()

    def add(component_id, tier, intent, via=None):
        if component_id in seen or component_id not in catalog:
            return
        seen.add(component_id)
        meta = catalog[component_id]
        items.append({'id': component_id, 'kind': meta['kind'], 'tier': tier,
                      'purpose': meta.get('purpose', ''), 'intent': intent,
                      'status': 'available' if status[component_id] else 'missing',
                      'substitute_of': via,
                      'source': meta.get('source') or {},
                      'keywords': list(meta.get('keywords') or []),
                      'tag': meta.get('tag') or {},
                      'depends_on': list(meta.get('depends_on') or []),
                      'combine': list(meta.get('combine') or [])})

    for entry in detected:
        profile = intents[entry['intent']]
        # One ambiguous word must never turn into a mandatory install: "系综"/"ensemble" describe
        # conformer ensembles as well as MD, and matching them once made a structure analysis demand
        # a GROMACS runner.
        strong = entry['score'] >= int(profile.get('require_score', 2))
        for group in (profile.get('required_any') or []) if strong else []:
            available = [c for c in group if status.get(c)]
            if available:
                add(available[0], 'required', entry['intent'])
            else:
                add(group[0], 'required', entry['intent'])
                blocking.append({'intent': entry['intent'], 'needs_any_of': list(group),
                                 'why': f"{profile.get('label') or entry['intent']} 需要其中至少一个"})
            for alternative in group[1:]:
                if status.get(alternative):
                    add(alternative, 'substitute', entry['intent'], via=group[0])
        if not strong:
            for group in profile.get('required_any') or []:
                add(group[0], 'recommended', entry['intent'])
        for component_id in profile.get('recommended') or []:
            add(component_id, 'recommended', entry['intent'])

    # Anything installed and related that we did not propose is offered as a substitute, so the
    # conservative mode has something to fall back on.
    for component_id, meta in catalog.items():
        if component_id in seen or not status[component_id]:
            continue
        for entry in detected:
            if entry['intent'] in (meta.get('serves') or []):
                add(component_id, 'substitute', entry['intent'])
                break

    return {'intents': detected, 'items': items, 'blocking': blocking,
            'probe': {'skill_roots': skill_roots, 'plugin_roots': plugin_roots, 'catalog_path': path},
            'catalog': {'path': path, 'seeded': seeded,
                        'components': len(catalog), 'intents': len(intents),
                        'editable': 'edit this file to add or retire components; it is never overwritten by a plugin upgrade'},
            'modes': {mode: MODE_LABELS[mode] for mode in MODES},
            'counts': {'required': sum(1 for i in items if i['tier'] == 'required'),
                       'recommended': sum(1 for i in items if i['tier'] == 'recommended'),
                       'substitute': sum(1 for i in items if i['tier'] == 'substitute'),
                       'missing': sum(1 for i in items if i['status'] == 'missing')},
            'note': '检测只读取调用方给出的根目录；未给出根目录时一律视为未安装。'
                    '本工具不安装任何组件——安装会改变用户机器，必须由用户确认后由执行方完成。'}


def select_for_mode(items, mode, custom_ids=()):
    """Which component ids a mode implies, given the plan. `conservative` installs nothing."""
    if mode in ('cancelled', 'conservative'):
        return []
    if mode == 'custom':
        allowed = {i['id'] for i in items}
        return [c for c in custom_ids if c in allowed]
    if mode == 'required_only':
        return [i['id'] for i in items if i['tier'] == 'required' and i['status'] == 'missing']
    if mode == 'recommended':
        return [i['id'] for i in items
                if i['tier'] in ('required', 'recommended') and i['status'] == 'missing']
    return []


def catalog_at(catalog_path):
    """The catalog alone, for callers that only need component kinds (e.g. validation)."""
    components, _intents, _seeded, _path = load(catalog_path)
    return components
