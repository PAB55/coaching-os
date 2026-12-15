"""Static validation; not a Claude runtime test."""
from pathlib import Path
import re
ROOT=Path(__file__).resolve().parents[1]
EXPECTED=set('product-build verify-product companion-quality growth-studio weekly-business-review client-onboarding learning-studio privacy-security provider-validation release-readiness local-demo backup-recovery'.split())
def validate():
    skills=ROOT/'.claude'/'skills';actual={p.parent.name for p in skills.glob('*/SKILL.md')}
    if actual!=EXPECTED:raise ValueError(f'Skill inventory differs: {actual ^ EXPECTED}')
    for name in sorted(actual):
        p=skills/name/'SKILL.md';s=p.read_text();parts=s.split('---\n',2)
        if len(parts)!=3 or parts[0]!='':raise ValueError(f'{name}: missing frontmatter')
        fields=dict(line.split(': ',1) for line in parts[1].splitlines())
        if fields.get('name')!=name or fields.get('disable-model-invocation')!='true' or not fields.get('description') or not re.fullmatch('[a-z0-9-]+',name):raise ValueError(f'{name}: invalid metadata')
        for ref in re.findall(r'\]\(([^)]+)\)',parts[2]):
            if not (p.parent/ref).resolve().is_file():raise ValueError(f'{name}: unresolved reference {ref}')
    return len(actual)
if __name__=='__main__':print(f'{validate()} project skills validated (static files only).')
