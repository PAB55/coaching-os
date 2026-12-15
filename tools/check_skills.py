"""Static validation; not a Claude runtime test."""
from pathlib import Path
import re
ROOT=Path(__file__).resolve().parents[1]
ROUTES={"business":{"growth-studio","weekly-business-review","learning-studio"},"clients":{"client-onboarding","companion-quality"},"technology":{"local-demo","product-build","verify-product","privacy-security","provider-validation","release-readiness","backup-recovery"}}
def links(p,text):
    paths={(p.parent/ref).resolve() for ref in re.findall(r'\]\(([^)]+)\)',text)}
    for path in paths:
        if not path.is_relative_to(ROOT) or not path.is_file():raise ValueError(f'{p}: unresolved reference {path}')
    return paths
def validate():
    skills=ROOT/'.claude'/'skills';actual={p.parent.name for p in skills.glob('*/SKILL.md')}
    if actual!=set(ROUTES):raise ValueError(f'Skill inventory differs: {actual ^ set(ROUTES)}')
    playbooks=ROOT/'docs'/'claude-playbooks'
    if {p.parent.name for p in playbooks.glob('*/PLAYBOOK.md')}!=set.union(*ROUTES.values()):raise ValueError('Playbook inventory differs')
    for name in sorted(actual):
        p=skills/name/'SKILL.md';parts=p.read_text().split('---\n',2)
        if len(parts)!=3 or parts[0]!='':raise ValueError(f'{name}: missing frontmatter')
        fields=dict(line.split(': ',1) for line in parts[1].splitlines())
        if fields.get('name')!=name or fields.get('disable-model-invocation')=='true' or not fields.get('description'):raise ValueError(f'{name}: invalid metadata')
        refs=links(p,parts[2]); expected={playbooks/item/'PLAYBOOK.md' for item in ROUTES[name]}
        if {r for r in refs if r.name=='PLAYBOOK.md'}!=expected:raise ValueError(f'{name}: routing differs')
        for path in expected:links(path,path.read_text())
    return len(actual)
if __name__=='__main__':print(f'{validate()} project skills and 12 supporting playbooks validated (static files only).')
