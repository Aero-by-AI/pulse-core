"""Writes a Pulse program from a case of the Pulse tab of live-weights: the layers that it loosened or tightened to correct an answer
become a circuit. It adds nothing of its own: the layers, the side and the strength are those of the case; NAME.npy, beside it, has
the directions."""
import json
from pathlib import Path

from from_trace import TraceError, make_name


def assemble(path):
    """NAME.json of the Pulse tab -> source of a .pulse program"""
    path = Path(path)
    case = json.loads(path.read_text(encoding='utf-8'))
    chosen = case.get('ajuste') if isinstance(case, dict) else None     # the fields of live-weights are in Portuguese
    if not chosen:
        raise TraceError('this case ended with no layer changed')
    if case.get('base'):
        raise TraceError(f"this case starts from another one, {case['base']}: put the two together by hand")
    strength = f"{float(case['dose']):.9g}"
    strength = (strength if '.' in strength else strength + '.0') + 'f'
    question, right = (' '.join(str(case[k]).split()) for k in ('pergunta', 'certa'))
    return '\n'.join([f'// Assembled from the case {path.stem} of the Pulse tab.', f'// Question: {question}', f'// Right answer: {right}',
                      f'Circuit {make_name("Case-" + path.stem)}', '{', f'\tConcept wrong = Region("{path.stem}");', '',
                      *(f"\t{'Remove' if a['modo'] == 'afrouxar' else 'Reinforce'}({a['camada']}, wrong, {strength});" for a in chosen), '',
                      '\t// Add unrelated questions before compiling.', '\t// Keep({ "...", "..." }, 24);', '}', ''])
