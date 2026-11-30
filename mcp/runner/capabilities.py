"""Capability catalog: what a record needs, what is installed, and what to do about it.

A record's needs are not knowable from the plugin alone — an MD campaign needs a runner, a structural
analysis needs a viewer, a figure-heavy report needs figure skills. This module turns "what does this
record intend to do" into an explicit, tiered list of components, checks which are actually installed,
and proposes an install plan.

It never installs anything. Installation changes the user's machine, so the plugin's job ends at a
proposal; the agent asks, the user decides, and `confirm_capabilities` records that decision in the
manifest. A record that silently acquired dependencies is not reproducible.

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

from pathlib import Path

# One entry per component. `serves` names the intents it helps with; `substitutes` names other
# components that can take its place when it is absent.
CATALOG = {
    'pymol-visualization': {
        'kind': 'skill', 'purpose': 'Render molecular structures and complexes to publication figures.',
        'serves': ('molecular_visualization',), 'substitutes': ('levin-molstar-presentation',),
    },
    'levin-molstar-presentation': {
        'kind': 'skill', 'purpose': 'Interactive Mol* scenes and 4K stills for a complex.',
        'serves': ('molecular_visualization',), 'substitutes': ('pymol-visualization',),
    },
    'figure-style': {
        'kind': 'skill', 'purpose': 'Publication-grade correctness and legibility for one shipped figure.',
        'serves': ('figure_report', 'quantitative_analysis'), 'substitutes': ('scientific-figure-making',),
    },
    'figure-composer': {
        'kind': 'skill', 'purpose': 'Compose a multi-panel figure that carries one claim.',
        'serves': ('figure_report',), 'substitutes': (),
    },
    'scientific-figure-making': {
        'kind': 'skill', 'purpose': 'figures4papers house look for matplotlib figures (CC BY-NC 4.0).',
        'serves': ('figure_report',), 'substitutes': ('figure-style',),
    },
    'baoyu-dataviz': {
        'kind': 'skill', 'purpose': 'Chart selection and styling for quantitative data.',
        'serves': ('quantitative_analysis',), 'substitutes': ('figure-style',),
    },
    'paper-narrative': {
        'kind': 'skill', 'purpose': 'Order and frame a whole paper\'s figure arc.',
        'serves': ('figure_report',), 'substitutes': (),
    },
    'gromacs': {
        'kind': 'plugin', 'purpose': 'Run MD prep/minimisation/equilibration/production and analyses.',
        'serves': ('md_simulation',), 'substitutes': (),
    },
}

# Intent profiles. Matching is deliberately dumb and explainable: keyword hits over the record's own
# text. The plan returns the matched terms so a user can see why a component was proposed, and can
# override it — an opaque classifier here would be worse than no classifier.
INTENT_PROFILES = {
    'molecular_visualization': {
        'label': '分子结构可视化',
        'terms': ('结构', '蛋白', '复合物', '晶体', 'pdb', 'cif', '界面', '残基', '口袋', '结合位点',
                  'structure', 'protein', 'complex', 'residue', 'interface', 'pocket'),
        'required_any': (('pymol-visualization', 'levin-molstar-presentation'),),
        'recommended': ('figure-style',),
        'require_score': 2,
    },
    'md_simulation': {
        'label': '分子动力学与系综',
        # Only MD-specific tokens. "系综"/"ensemble"/"模拟" also describe conformer ensembles and
        # generic modelling, and matching them made a pure structure analysis demand a MD runner —
        # a false positive that asks the user to install something they will never use.
        'terms': ('分子动力学', 'gromacs', 'amber', '轨迹', 'trajectory', 'xtc', 'tpr',
                  'minimis', 'equilibrat', '力场', 'force field', 'pmemd'),
        'required_any': (('gromacs',),),
        'recommended': ('figure-style',),
        # A single stray token is not enough to declare something mandatory.
        'require_score': 2,
    },
    'quantitative_analysis': {
        'label': '定量分析与统计',
        'terms': ('统计', '相关', '回归', '分布', 'pca', '聚类', '误差', '置信', '显著性',
                  'correlation', 'regression', 'distribution', 'statistics', 'significance'),
        'required_any': (),
        'recommended': ('figure-style', 'baoyu-dataviz'),
    },
    'figure_report': {
        'label': '成图与报告交付',
        'terms': ('报告', '图', '可视化', '汇报', '论文', '排版', 'figure', 'report', 'plot',
                  'visualis', 'visualiz', 'manuscript'),
        'required_any': (),
        'recommended': ('figure-style', 'figure-composer'),
    },
    'literature_review': {
        'label': '文献调研',
        'terms': ('文献', '综述', '引用', 'doi', 'bibtex', 'literature', 'review', 'citation'),
        'required_any': (),
        'recommended': (),
    },
}

MODES = ('required_only', 'recommended', 'conservative', 'custom', 'cancelled')
MODE_LABELS = {
    'required_only': '默认：只安装不装就无法开展的部分',
    'recommended': '推荐：连推荐项一起安装，进一步提升质量与效率',
    'conservative': '保守：只用当前已装的兼容替代，不安装新组件',
    'custom': '自定义：由你指定装哪些',
    'cancelled': '取消：不安装任何组件，照现状继续',
}


def _haystack(manifest):
    parts = [manifest.get('title') or '', manifest.get('objective') or '',
             manifest.get('purpose') or '', manifest.get('hypothesis') or '',
             manifest.get('expected_result') or '', manifest.get('record_type') or '']
    for entry in manifest.get('strategy') or []:
        parts.append(str(entry.get('text') or ''))
    return ' '.join(parts).lower()


def detect_intents(manifest, limit=3):
    """Which intents this record's own words point at, with the terms that matched."""
    haystack = _haystack(manifest)
    scored = []
    for name, profile in INTENT_PROFILES.items():
        matched = [term for term in profile['terms'] if term in haystack]
        if matched:
            scored.append({'intent': name, 'label': profile['label'],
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
        # Cached plugin versions live one level down: <root>/<id>/<version>/
        if (base / component_id).is_dir():
            return True
    return False


def plan(manifest, skill_roots=(), plugin_roots=()):
    """Tiered component plan for this record. Read-only; proposes, never installs."""
    intents = detect_intents(manifest)
    skill_roots = [str(r) for r in skill_roots if str(r).strip()]
    plugin_roots = [str(r) for r in plugin_roots if str(r).strip()]
    status = {}
    for component_id, meta in CATALOG.items():
        status[component_id] = installed(component_id, meta['kind'], skill_roots, plugin_roots)

    items, blocking = [], []
    seen = set()

    def add(component_id, tier, intent, via=None):
        if component_id in seen or component_id not in CATALOG:
            return
        seen.add(component_id)
        meta = CATALOG[component_id]
        items.append({'id': component_id, 'kind': meta['kind'], 'tier': tier,
                      'purpose': meta['purpose'], 'intent': intent,
                      'status': 'available' if status[component_id] else 'missing',
                      'substitute_of': via})

    for entry in intents:
        profile = INTENT_PROFILES[entry['intent']]
        # One ambiguous word must never turn into a mandatory install.
        strong = entry['score'] >= profile.get('require_score', 2)
        for group in (profile['required_any'] if strong else ()):
            available = [c for c in group if status.get(c)]
            if available:
                add(available[0], 'required', entry['intent'])
            else:
                # Nothing in the group is installed: name the first as required and record the
                # alternatives, so the proposal says what would satisfy it rather than one arbitrary id.
                add(group[0], 'required', entry['intent'])
                blocking.append({'intent': entry['intent'], 'needs_any_of': list(group),
                                 'why': f"{INTENT_PROFILES[entry['intent']]['label']} 需要其中至少一个"})
            for alternative in group[1:]:
                if status.get(alternative):
                    add(alternative, 'substitute', entry['intent'], via=group[0])
        if not strong:
            for group in profile['required_any']:
                add(group[0], 'recommended', entry['intent'])
        for component_id in profile['recommended']:
            add(component_id, 'recommended', entry['intent'])

    # Anything installed and related that we did not propose is offered as a substitute, so the
    # conservative mode has something to fall back on.
    for component_id, meta in CATALOG.items():
        if component_id in seen or not status[component_id]:
            continue
        if any(intent['intent'] in meta['serves'] for intent in intents):
            add(component_id, 'substitute', next(i['intent'] for i in intents if i['intent'] in meta['serves']))

    return {'intents': intents, 'items': items, 'blocking': blocking,
            'probe': {'skill_roots': skill_roots, 'plugin_roots': plugin_roots},
            'modes': {mode: MODE_LABELS[mode] for mode in MODES},
            'counts': {'required': sum(1 for i in items if i['tier'] == 'required'),
                       'recommended': sum(1 for i in items if i['tier'] == 'recommended'),
                       'substitute': sum(1 for i in items if i['tier'] == 'substitute'),
                       'missing': sum(1 for i in items if i['status'] == 'missing')},
            'note': '检测只读取调用方给出的根目录；未给出根目录时一律视为未安装。'
                    '本工具不安装任何组件——安装会改变用户机器，必须由用户确认后由执行方完成。'}


def select_for_mode(items, mode, custom_ids=()):
    """Which component ids a mode implies, given the plan. `conservative` installs nothing."""
    if mode == 'cancelled' or mode == 'conservative':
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
