"""Tests of the language: programs, errors, a program assembled from a trace, the examples and every program of the documentation.
No model needed.    test_language.py [FOLDER]   also leaves .circuit files there, for test_proof"""
import json
import re
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(HERE / 'compiler'))
import from_trace  # noqa: E402
import pulse_front as pulse  # noqa: E402

done, failures = 0, []


class Words:
    """A tokenizer that only serves these tests: each word is a number, and a longer one is cut in two."""
    stop = 2

    def __init__(self):
        self.known = []

    def cut(self, text):
        parts = [p for w in text.split() for p in ([w[:4], w[4:]] if len(w) > 4 else [w])]
        self.known += [p for p in dict.fromkeys(parts) if p not in self.known]
        return [10 + self.known.index(p) for p in parts]

    def read(self, tokens):
        return ' '.join(self.known[t - 10] for t in tokens)

    def ask(self, question):
        return [1, *self.cut(question), 3]


def check(good, what):
    global done
    done += 1
    if not good:
        failures.append(what)


def compiled(source):
    return pulse.write_circuits(pulse.compile_program(source), Words())


def list_errors(source):
    return '; '.join(map(str, pulse.check_program(source)[1]))


def wrong(source, part, line):
    plan, errors = pulse.check_program(source)
    check(plan is None and len(errors) == 1 and part in str(errors[0]) and errors[0].line == line, f'wanted "{part}" on line {line}, came {list(map(str, errors))}\n{source}')


def in_circuit(body, top=''):
    return f'{top}Circuit A\n{{\n{body}\n}}\n'


KEY = 'Group key = { Expert(3, 7), Head(2, 1), Shared(0) };\n'
OFF = 'At(LastWord) { Scale(key, 0.0f); }\n'
PROVE = 'Prove(key, Random(5));'
PLAIN = 'pulse 1\ncircuit A\nprove key 5\nlast_word expert 3 7 0\nlast_word head 2 1 0\nlast_word shared 0 0\nend\n'


def test_programs():
    check(compiled(in_circuit(KEY + OFF + PROVE)) == PLAIN, 'plain')
    check(compiled(in_circuit(KEY + PROVE + OFF)) == PLAIN, 'the proof may come first')
    check(compiled(in_circuit(OFF + PROVE, KEY)) == PLAIN, 'global group')
    check(compiled(in_circuit(KEY + OFF + PROVE).replace('\n', '\r\n')) == PLAIN, 'line ends of Windows')
    check(compiled(in_circuit('Group key = {};\nfor (int i = 0; i < 3; i++) { key += Head(1, i); }\n' + OFF + PROVE)).count('last_word head 1') == 3, 'group made in a loop')
    check('last_word expert 1 2 0.300000012' in compiled(in_circuit('At(LastWord) Scale(Expert(1, 2), 0.3f);\nProve(Expert(1, 2), Random(9));')), 'one piece, strength of 32 bits')
    check('prove group 9' in compiled(in_circuit('At(LastWord) Scale(Expert(1, 2), 0.3f);\nProve(Expert(1, 2), Random(9));')), 'proof without a name')
    check(' -1\n' in compiled(in_circuit(KEY + 'At(LastWord) { Scale(key, -1); }' + PROVE)), 'whole number as strength')
    helper = 'void TurnOff(Group g)\n{\n\tScale(g, 0.0f);\n}\n'
    check(compiled(in_circuit(KEY + 'At(LastWord) { TurnOff(key); }\n' + PROVE, helper)) == PLAIN, 'function called by the circuit')
    two = in_circuit('Group a = { Head(1, 0) };\nGroup b = { Head(1, 1) };\nAt(LastWord) { Scale(a + b, 0.5f); }\nProve(a, Random(5));\nProve(b, Random(7));')
    check(compiled(two) == 'pulse 1\ncircuit A\nprove a 5\nlast_word head 1 0 0.5\nprove b 7\nlast_word head 1 1 0.5\nend\n', 'two proofs')
    check(compiled(in_circuit(KEY + OFF + PROVE) + in_circuit(KEY + OFF + PROVE).replace('Circuit A', 'Circuit B')).count('circuit') == 2, 'two circuits')


def printed(body):
    return [text for _, text in pulse.compile_program(in_circuit(KEY + OFF + PROVE + '\n' + body))['prints']]


def test_values():
    check(printed('Print(key, Expert(1, 2), Random(5));') == ['{ Expert(3, 7), Head(2, 1), Shared(0) } Expert(1, 2) Random(5)'], 'pieces')
    check(printed('Print(7 / 2, -7 / 2, -7 % 2, 7 / 2.0f, 1 + 2 * 3);') == ['3 -3 -1 3.5 7'], 'numbers')
    check(printed('Print(1 < 2 && !(2 < 1), false || 1 == 2, "a" == "a");') == ['true false true'], 'logic')
    check(printed('Text t = "layer " + 3;\nPrint(t, "\\"\\n");') == ['layer 3 "\n'], 'texts')
    check(printed('Table t = { { "a", "b" }, { "c", "d" } };\nfor (Row r : t) { Print(r[1]); }') == ['b', 'd'], 'table')
    check(printed('Samples s = { "a", "b" };\nfor (Text x : s) { Print(x); }\nPrint(s[1], s);') == ['a', 'b', 'b { "a", "b" }'], 'samples')
    check(printed('int i = 5;\nwhile (i > 3) { Print(i); i--; }\nif (i == 3) { Print("end"); } else { Print("no"); }') == ['5', '4', 'end'], 'while and if')


ASK = 'Samples ask = { "a?", "b?", "c?", "d?" };\n'
OVER = 'Prove(key, Random(5), ask);\n'


def test_questions(folder):
    source = in_circuit(KEY + 'Between("one", "two");\n' + OFF + OVER + 'Keep({ "e?" }, 3);\nKeep({ "f?" });', ASK)
    text = compiled(source)
    check(text == 'pulse 1\ncircuit A\nbetween 10 11\nstop 2\nprove key 5\nlast_word expert 3 7 0\nlast_word head 2 1 0\nlast_word shared 0 0\n'
          'question 1 12 3\nquestion 1 13 3\nquestion 1 14 3\nquestion 1 15 3\nkeep 3 1 16 3\nkeep 24 1 17 3\nend\n', f'questions: {text}')
    if folder:
        (folder / 'questions.circuit').write_text(text, encoding='utf-8', newline='\n')
        (folder / 'plain.circuit').write_text(PLAIN, encoding='utf-8', newline='\n')
    check(pulse.needs_words(pulse.compile_program(source)) and not pulse.needs_words(pulse.compile_program(in_circuit(KEY + OFF + PROVE))), 'when the tokenizer is needed')
    try:
        pulse.write_circuits(pulse.compile_program(source))
        check(False, 'questions were written without a tokenizer')
    except ValueError:
        check(True, 'needs a tokenizer')
    check(compiled(in_circuit(KEY + OFF + 'Prove(key, Random(5), { "a?", "b?", "c?", "d?" });')).count('question') == 4, 'questions written in place')
    wrong(in_circuit(KEY + OFF + 'Prove(key, Random(5), { "a?", "b?" });'), 'at least 4, not 2', 5)
    wrong(in_circuit(KEY + OFF + 'Prove(key, Random(5), { "a?", "b?", "c?", "a?" });'), "'a?' is twice", 5)
    wrong(in_circuit(KEY + OFF + OVER + 'Keep({ "x?", "b?" });', ASK), "'b?' is also a question of the proof on line 6", 7)
    wrong(in_circuit(KEY + OFF + OVER + 'Keep({ "x?" });\nKeep({ "x?" });', ASK), "'x?' is twice", 8)
    wrong(in_circuit(KEY + OFF + OVER + 'Keep({ "x?" }, 0);', ASK), 'from 1 to 200', 7)
    wrong(in_circuit(KEY + OFF + OVER + 'Keep("x?");', ASK), 'expected Samples', 7)
    wrong(in_circuit(KEY + 'Between("a", "a");\n' + OFF + OVER, ASK), 'two different words', 5)
    wrong(in_circuit(KEY + 'Between("a", "b");\nBetween("a", "c");\n' + OFF + OVER, ASK), 'already has a Between on line 5', 6)
    wrong(in_circuit(KEY + 'At(LastWord) { Between("a", "b"); }\n' + OFF + OVER, ASK), 'Between goes outside At', 5)
    wrong(in_circuit(KEY + 'At(LastWord) { Keep(ask); }\n' + OFF + OVER, ASK), 'Keep goes outside At', 5)
    wrong(in_circuit('Group a = { Head(1, 0) };\nGroup b = { Head(1, 1) };\nAt(LastWord) { Scale(a + b, 0.5f); }\nProve(a, Random(5), ask);\nProve(b, Random(5));', ASK), 'either all the proofs', 8)
    try:
        compiled(in_circuit(KEY + 'Between("Camberra", "Can");\n' + OFF + PROVE))
        check(False, 'a word in two parts was accepted')
    except pulse.SourceError as e:
        check(str(e) == "line 4: this model writes 'Camberra' in 2 parts and Between compares one (the first part is 'Camb')", str(e))


def test_errors():
    wrong(in_circuit(KEY + OFF), 'Expert(3, 7) is changed but never proved', 4)
    wrong(in_circuit(KEY + PROVE), 'changes nothing', 1)
    wrong(in_circuit(''), 'changes nothing', 1)
    wrong('int n = 3;\n', 'the program has no Circuit', 1)
    wrong(in_circuit(KEY + OFF + 'Prove(Expert(3, 7), Random(5));'), 'Head(2, 1) is changed but never proved', 4)
    wrong(in_circuit(KEY + OFF + PROVE + '\nProve(Expert(9, 9), Random(5));'), 'Expert(9, 9) is proved here but the circuit does not change it', 6)
    wrong(in_circuit(KEY + OFF + PROVE + '\nProve(Shared(0), Random(5));'), 'Shared(0) already has a proof on line 5', 6)
    wrong(in_circuit(KEY + OFF + 'Prove(key, Random(4));'), 'from 5 to 1000', 5)
    wrong(in_circuit(KEY + OFF + 'Prove(key, 5);'), 'write Random(5)', 5)
    wrong(in_circuit(KEY + 'Scale(key, 0.0f);\n' + PROVE), 'Scale needs a moment', 4)
    wrong(in_circuit(KEY + 'At(LastWord) { Scale(key, 1.0f); }\n' + PROVE), 'as they are', 4)
    wrong(in_circuit(KEY + 'At(LastWord) { Scale(key, 1.00000000001f); }\n' + PROVE), 'as they are', 4)
    wrong(in_circuit(KEY + f'At(LastWord) {{ Scale(key, 1{"0" * 40}.0f); }}\n' + PROVE), 'too big', 4)
    wrong(in_circuit(KEY + OFF + 'At(LastWord) { Scale(Shared(0), 2.0f); }\n' + PROVE), 'already changed on line 4', 5)
    wrong(in_circuit(KEY + 'At(LastWord) { At(LastWord) { Scale(key, 0.0f); } }\n' + PROVE), 'already inside', 4)
    wrong(in_circuit(KEY + 'At(LastWord) { Scale(key, 0.0f); Prove(key, Random(5)); }'), 'Prove goes outside At', 4)
    wrong(in_circuit(KEY + 'At(FirstWord) { Scale(key, 0.0f); }\n' + PROVE), 'expected LastWord', 4)
    wrong(in_circuit('Group key = { Expert(3, 7), Expert(3, 7) };\n' + OFF + PROVE), 'twice in this Group', 3)
    wrong(in_circuit('Group key = { Expert(3, 7) };\nkey += Expert(3, 7);\n' + OFF + PROVE), 'twice in this Group', 4)
    wrong(in_circuit('Group key = {};\n' + OFF + PROVE), 'this Group is empty', 4)
    wrong(in_circuit('Group key = { 3 };\n' + OFF + PROVE), 'expected Piece but found int', 3)
    wrong(in_circuit('Group key = 3;\n' + OFF + PROVE), 'expected Group but found int', 3)
    wrong(in_circuit('Group key = { Expert(0 - 1, 7) };\n' + OFF + PROVE), 'does not exist', 3)
    wrong(in_circuit('Group key = { Expert(3) };\n' + OFF + PROVE), "'Expert' takes 2 values but got 1", 3)
    wrong(in_circuit(KEY + OFF + PROVE, 'Group g = Make();\nGroup Make() { Prove(Head(1, 1), Random(5)); return Head(1, 1); }\n'), 'only works inside a Circuit', 2)
    wrong(in_circuit(KEY + OFF + PROVE) + in_circuit(KEY + OFF + PROVE), "already a circuit 'A'", 7)
    wrong(in_circuit(KEY + OFF + PROVE).replace('Circuit A', 'Circuit Scale'), 'already has another use', 1)
    wrong('void Start()\n{\nCircuit A { }\n}\n', 'goes outside', 3)
    wrong(in_circuit(KEY + 'while (true) { }\n' + OFF + PROVE), 'never ends', 4)
    wrong(in_circuit(KEY + 'Loop();\n' + OFF + PROVE, 'void Loop() { Loop(); }\n'), 'levels deep', 1)
    wrong(in_circuit(KEY + 'int n = 1 / 0;\n' + OFF + PROVE), 'division by zero', 4)
    wrong(in_circuit(KEY + 'int n = 2\n' + OFF + PROVE), "add ';'", 4)


def test_broken_sources():
    """any damaged piece of a program gives a plan or a list of errors, never another exception"""
    source = in_circuit(KEY + OFF + PROVE, 'Group g = { Head(1, 1) };\n')
    for i in range(len(source)):
        for text in (source[:i], source[:i] + source[i + 1:], source[:i] + ' } ' + source[i:], source[:i] + ' ( ' + source[i:]):
            plan, errors = pulse.check_program(text)
            check((plan is None) == bool(errors), f'neither a plan nor an error: {text}')


TRACE = [{'event': 'start', 'words': 12, 'seed': 7, 'a': 50, 'b': 60, 'margin': 2.5},
         {'event': 'piece', 'kind': 'expert', 'layer': 9, 'index': 4, 'size': 0.5, 'direct': 1.25, 'path': 0.1},
         {'event': 'piece', 'kind': 'shared', 'layer': 8, 'index': 0, 'size': 0.75, 'direct': 2.0, 'path': 0.3},
         {'event': 'piece', 'kind': 'attention_head', 'layer': 7, 'index': 3, 'size': 0.25, 'direct': -1.0, 'path': 0.2}]


def test_trace():
    source = from_trace.assemble(TRACE, 'my-trace')
    check(source.startswith('// Assembled from the trace my-trace: 12 words read, seed 7.\n// Word 50 won over word 60 by 2.50.\nCircuit MyTrace\n'), source)
    check(compiled(source) == 'pulse 1\ncircuit MyTrace\nprove key 5\nlast_word shared 8 0\nlast_word expert 9 4 0\nend\n', f'direct: {source}')
    check(re.findall('last_word (.*)', compiled(from_trace.assemble(TRACE, 'x', 'path', 2, 0.5, 19))) == ['shared 8 0.5', 'head 7 3 0.5'], 'path')
    check(from_trace.make_name('7 x') == 'Trace7X', 'name that starts with a digit')
    for events, part in ((TRACE[1:], 'not a trace'), ([{'event': 'barred', 'margin': 0.1}], 'barred'), (TRACE[:1], 'no piece')):
        try:
            from_trace.assemble(events, 'x')
            check(False, f'accepted a trace: {part}')
        except from_trace.TraceError as e:
            check(part in str(e), str(e))


def test_examples_and_pages(folder):
    for path in sorted((HERE / 'examples').glob('*.pulse')):
        check(list_errors(path.read_text(encoding='utf-8')) == '', f'{path.name}: {list_errors(path.read_text(encoding="utf-8"))}')
    first = compiled((HERE / 'examples' / 'fact.pulse').read_text(encoding='utf-8'))
    pages = 0
    for page in [HERE / 'README.md', *sorted((HERE / 'docs').glob('*.md'))]:
        for kind, source in re.findall(r'```(\w*)\n(.*?)```', page.read_text(encoding='utf-8'), re.S):
            if kind == 'cpp' and re.search(r'^Circuit ', source, re.M) and source.endswith('}\n'):     # the first line may be the error it gives
                wanted = source.split('\n', 1)[0].removeprefix('// ') if source.startswith('// line ') else ''
                check(list_errors(source) == wanted, f'{page.name}: wanted "{wanted}", came "{list_errors(source)}"\n{source}')
                pages += 1
            elif kind == '' and source.startswith('pulse 1') and '...' not in source:
                check(source == first, f'{page.name}: the compiled file shown is not the real one')
                pages += 1
            elif kind == 'cpp' and 'int main' in source and folder:
                (folder / 'page.cpp').write_text(source, encoding='utf-8', newline='\n')
                (folder / 'page.circuit').write_text(first, encoding='utf-8', newline='\n')
    check(pages >= 15, f'only {pages} programs found in the pages')


def test_command_line():
    def run(*args):
        r = subprocess.run([sys.executable, str(HERE / 'pulse.py'), *map(str, args)], capture_output=True, text=True, encoding='utf-8', stdin=subprocess.DEVNULL, timeout=60)
        return r.returncode, r.stdout, r.stderr
    with tempfile.TemporaryDirectory() as folder:
        trace, program, circuit = (Path(folder) / n for n in ('t.jsonl', 't.pulse', 't.circuit'))
        trace.write_text('\n'.join(map(json.dumps, TRACE)), encoding='utf-8')
        check(run('assemble', trace, '--take', 1, '-o', program)[0] == 0 and run('compile', program, '-o', circuit)[0] == 0, 'assemble and compile')
        check(circuit.read_text(encoding='utf-8') == 'pulse 1\ncircuit T\nprove key 5\nlast_word shared 8 0\nend\n', 'file of the command line')
        program.write_text(in_circuit(KEY + OFF), encoding='utf-8')
        code, out, err = run('compile', program)
        check(code == 1 and out == '' and err.strip() == 't.pulse: line 4: Expert(3, 7) is changed but never proved (add Prove(..., Random(5)))', err)
    code, out, err = run('compile', HERE / 'examples' / 'spelling.pulse')
    check(code == 1 and out == '' and 'no errors, but it has questions' in err, err)


if __name__ == '__main__':
    target = Path(sys.argv[1]) if len(sys.argv) > 1 else None
    if target:
        target.mkdir(parents=True, exist_ok=True)
    test_programs()
    test_values()
    test_questions(target)
    test_errors()
    test_broken_sources()
    test_trace()
    test_examples_and_pages(target)
    test_command_line()
    for failure in failures:
        print('FAIL', failure)
    print(f'{done - len(failures)} of {done} passed')
    sys.exit(bool(failures))
