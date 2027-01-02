"""Tests of the language: programs, errors, weights, rules, programs assembled from a measurement, the examples and every program of
the documentation.
No model needed.    test_language.py [FOLDER]   also leaves .circuit files there, for test_proof and test_rules"""
import json
import math
import random
import re
import struct
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

HERE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(HERE / 'compiler'))
import from_case  # noqa: E402
import from_trace  # noqa: E402
import pulse_front as pulse  # noqa: E402
from directions import Directions  # noqa: E402
from words import Words as ModelWords  # noqa: E402

done, failures = 0, []


class Words:
    """A tokenizer that only serves these tests: each word is a number, and a longer one is cut in two."""
    stop = 5
    thinking = (3, 4)

    def __init__(self):
        self.known = []

    def cut(self, text):
        if text == '\n\n':
            return [6]
        parts = [p for w in text.split() for p in ([w[:4], w[4:]] if len(w) > 4 else [w])]
        self.known += [p for p in dict.fromkeys(parts) if p not in self.known]
        return [10 + self.known.index(p) for p in parts]

    def read(self, tokens):
        return ' '.join(self.known[t - 10] for t in tokens)

    def ask(self, question):
        return [1, *self.cut(question), 7]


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
    class Tokens:
        def cut(self, text):
            return [9] if text == 'yes' else [1, 2]

        def ask(self, text):
            return [ord(text)]

    source = in_circuit(KEY + OFF + 'Prove(key, Random(5, 2), { "a", "b", "c", "d" }, "yes");')
    single = pulse.compile_program(in_circuit(KEY + OFF + 'Prove(key, Random(19), "yes");'))
    check(pulse.needs_words(single) and 'target 9' in pulse.write_circuits(single, Tokens()), 'target on the supplied text')
    result = pulse.write_circuits(pulse.compile_program(source), Tokens())
    check('prove key 39\ntarget 9\n' in result, result)
    wrong(source.replace('5, 2', '5, 0'), 'attempts', 5)
    wrong(source.replace('5, 2', '5, 51'), 'attempts', 5)
    try:
        pulse.write_circuits(pulse.compile_program(source.replace('yes', 'two words')), Tokens())
        check(False, 'accepted a split target')
    except pulse.SourceError as e:
        check('one target token' in str(e), str(e))
    for wake in ('Fire', 'Write'):
        program = in_circuit('Memory u = Remember(64);\nMemory m = Remember(64);\nAt(WakeUp) { ' + wake + '(m); }')
        warnings = pulse.compile_program(program).get('warnings', [])
        check(len(warnings) == 1 and warnings[0][0] == 3 and 'never used' in warnings[0][1], str(warnings))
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
    check(text == 'pulse 1\ncircuit A\nbetween 10 11\nstop 5\nprove key 5\nlast_word expert 3 7 0\nlast_word head 2 1 0\nlast_word shared 0 0\n'
          'question 1 12 7\nquestion 1 13 7\nquestion 1 14 7\nquestion 1 15 7\nkeep 3 1 16 7\nkeep 24 1 17 7\nend\n', f'questions: {text}')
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
    wrong(in_circuit(KEY + 'At(SecondWord) { Scale(key, 0.0f); }\n' + PROVE), 'expected LastWord, FirstWord or Always', 4)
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
    damage(in_circuit(KEY + OFF + PROVE, 'Group g = { Head(1, 1) };\n'))
    damage(TOP + in_circuit('Signal s = Along(3, a);\nRemove(4, a - 2 * b, 2.0f);\nWhen(s > 0.2f && s < 0.9f, Last(2), Fade(3)) { Scale(Head(5, 1), 1.0f - s); Push(6, b, -0.3f); }'))


def damage(source):
    for i in range(len(source)):
        for text in (source[:i], source[:i] + source[i + 1:], source[:i] + ' } ' + source[i:], source[:i] + ' ( ' + source[i:]):
            plan, errors = pulse.check_program(text)
            check((plan is None) == bool(errors), f'neither a plan nor an error: {text}')


# ---------------------------------------------------------------- directions, weights and rules

LAYERS, HIDDEN = 12, 8
TOP = 'Concept a = Region("a");\nConcept b = Region("b");\n'             # the body of the circuit starts on line 5
FOLDER = tempfile.TemporaryDirectory()


def write_table(path, layers, hidden, seed):
    """a .npy [layers][hidden], written by hand"""
    draw = random.Random(seed)
    values = [draw.gauss(0, 1) for _ in range(layers * hidden)]
    head = repr({'descr': '<f4', 'fortran_order': False, 'shape': (layers, hidden)}).encode().ljust(117) + b'\n'
    raw = b'\x93NUMPY\x01\x00' + struct.pack('<H', len(head)) + head + struct.pack(f'<{len(values)}f', *values)
    if path.suffix == '.npy':
        path.write_bytes(raw)
    else:
        with zipfile.ZipFile(path, 'w') as z:
            z.writestr('dir.npy', raw)
    return [struct.unpack(f'<{hidden}f', struct.pack(f'<{hidden}f', *values[i * hidden:(i + 1) * hidden])) for i in range(layers)]


TABLES = {'a': write_table(Path(FOLDER.name) / 'a.npy', LAYERS, HIDDEN, 1), 'b': write_table(Path(FOLDER.name) / 'b.npz', LAYERS, HIDDEN, 2)}
CASES = Directions(FOLDER.name)


def bent(body, top=TOP):
    if 'Keep(' not in body:
        body += '\nKeep({ "x" });'
    return pulse.write_circuits(pulse.compile_program(f'{top}Circuit A\n{{\n{body}\n}}\n', CASES.names), Words(), CASES)


def unit(values):
    size = math.sqrt(sum(v * v for v in values))
    return [v / size for v in values]


def bits(name, layer):
    return struct.pack(f'>{HIDDEN}f', *unit(TABLES[name][layer])).hex()


def gives(body, *lines):
    try:
        got = [x for x in bent(body).splitlines()[2:-1] if not x.startswith(('stop ', 'keep '))]
    except pulse.SourceError as e:
        got = [str(e)]
    check(got == list(lines), f'{body}\n  wanted {lines}\n  came   {got}')


def refuses(body, part, line, top=TOP):
    plan, errors = pulse.check_program(f'{top}Circuit A\n{{\n{body}\n}}\n', CASES.names)
    check(plan is None and len(errors) == 1 and part in str(errors[0]) and errors[0].line == line, f'{body}\n  wanted "{part}" on line {line}, came {list(map(str, errors))}')


def test_weights():
    for command in ('Remove(3, a);', 'At(Always) ' + REST, 'At(FirstWord) ' + REST):
        refuses(command, 'has no Keep', 3)
    refuses('Remove(3, a); Route(3, a, b);', 'nothing is left', 5)
    refuses('Remove(3, a); Reinforce(3, -2 * a);', 'already changes', 5)
    refuses('At(Always) ' + REST + ' When(Along(3, a) > 0.1f) ' + REST, 'also changed At(Always)', 5)
    refuses('At(FirstWord) { Push(3, a, 500); }', 'out of range', 5)
    plan = pulse.compile_program(in_circuit('When(Along(7, a) > 0.2f, Once) ' + REST + ' Keep({ "x" });', TOP))
    check('next word' in plan['warnings'][0][1], 'late rule')
    for order in ('ab', 'ba'):
        result = bent(''.join(f'Remove(3, {name});' for name in order))
        vector = list(range(HIDDEN))
        for line in result.splitlines()[3:5]:
            kind, _, _, strength, _, up, start = line.split()
            check(kind == 'route', line)
            amount = float(strength) * sum(x*y for x, y in zip(vector, struct.unpack('>8f', bytes.fromhex(start))))
            vector = [x + amount*y for x, y in zip(vector, struct.unpack('>8f', bytes.fromhex(up)))]
        for name in order:
            check(abs(sum(x*y for x, y in zip(vector, unit(TABLES[name][3])))) < 1e-5, result)
    gives('Remove(4, a);', f"remove 4 all 1 1 {bits('a', 4)}")
    gives('Remove(4, a, 2);\nReinforce(5, b, 0.5f);', f"remove 4 all 2 1 {bits('a', 4)}", f"remove 5 all -0.5 1 {bits('b', 5)}")
    gives('for (int i = 0; i < 2; i++) { Remove(i, -3.0f * a); }', *(f"remove {i} all 1 1 {struct.pack('>8f', *(-v for v in unit(TABLES['a'][i]))).hex()}" for i in range(2)))
    mixed = unit([x - 0.5 * y for x, y in zip(unit(TABLES['a'][3]), unit(TABLES['b'][3]))])
    came = struct.unpack('>8f', bytes.fromhex(bent('Remove(3, a - 0.5f * b);').splitlines()[3].split()[-1]))
    check(max(abs(x - y) for x, y in zip(came, mixed)) < 1e-6, 'a sum of concepts')
    gives('At(Always) { Scale({ Expert(3, 7), Shared(2) }, 0.5f); }', 'always expert 3 7 0.5', 'always shared 2 0.5')
    check(printed_with('Print(2 * a - b / 4, a - a, Along(3, a) * 2 > 0.5f);') == ['2*a - 0.25*b 0 Along(3, 1*a) > 0.25'], str(printed_with('Print(2 * a - b / 4, a - a, Along(3, a) * 2 > 0.5f);')))
    gives('Route(4, a, b, 0.5f);\nRemove(4, a);', f"route 4 all 0.5 1 {bits('b', 4)} {bits('a', 4)}", f"remove 4 all 1 1 {bits('a', 4)}")
    for between in ('', 'Route(3, b, -1 * b);', 'Route(4, b, a);'):
        refuses('Remove(3, a); ' + between + ' Route(3, a, b);', 'nothing is left', 5)
    for back in ('a', 'a + b'):
        errors = pulse.check_program(f'{TOP}Circuit A\n{{\nRemove(3, a); Route(3, b, {back}); Route(3, a, b); Keep({{ "x" }});\n}}\n', CASES.names)[1]
        check(errors == [], f'Route put back {back}: {list(map(str, errors))}')
    refuses('Route(3, a, a);', 'needs two different concepts', 5)
    refuses('Route(3, a, b - b);', 'cancelled out', 5)
    refuses('Route(3, a, b, 4.0f);', 'out of range', 5)
    refuses('Route(-1, a, b);', 'layer -1 does not exist', 5)
    refuses('At(Always) { Route(3, a, b); }', 'Route goes outside At', 5)
    refuses('At(FirstWord) { Route(3, a, b); }', 'Route goes outside At(FirstWord)', 5)
    refuses('Remove(3, a, 0.0f);', 'out of range', 5)
    refuses('Remove(3, a, 3.5f);', 'out of range', 5)
    refuses('Reinforce(3, a, -1.0f);', 'Reinforce already sets the side', 5)
    refuses('Remove(-1, a);', 'layer -1 does not exist', 5)
    refuses('Remove(3, a - a);', 'cancelled out', 5)
    refuses('Remove(3, "a");', 'write Region("...")', 5)
    refuses('Remove(3, a * b);', 'multiplied or divided by a number', 5)
    refuses('Remove(3, a / 0);', 'division by zero', 5)
    refuses('Remove(3, Region("bb"));', 'there is no region "bb" (did you mean "b"?)', 5)
    refuses('Remove(3, Region("other"));', 'there is no region "other" (measured: a, b)', 5)
    refuses('Remove(3, Region(" "));', 'cannot be empty', 5)
    refuses('At(Always) { Remove(3, a); }', 'Remove goes outside At', 5)
    refuses('At(Always) { Scale(Head(1, 1), 0.0f); }\nProve(Head(1, 1), Random(5));', 'changed At(Always) and a proof is only of the last word', 6)
    refuses('At(Always) { Scale(Head(1, 1), 0.0f); }\nAt(LastWord) { Scale(Head(1, 1), 0.5f); }', 'already changed on line 5', 6)
    refuses('Remove(3, a, Along(2, a));', 'expected float but found Signal', 5)
    wrong('Group g = Make();\nGroup Make() { Remove(1, Region("a")); return Head(1, 1); }\nCircuit A { }\n', 'only works inside a Circuit', 2)


def printed_with(body):
    return [text for _, text in pulse.compile_program(f'{TOP}Circuit A\n{{\nRemove(1, a); Keep({{ "x" }});\n{body}\n}}\n')['prints']]


def test_memory():
    fire = 'At(WakeUp) { Fire(m); }'
    check(compiled(in_circuit('Memory m = Remember(16);\n' + fire)) == 'pulse 1\ncircuit A\nremember 16\nend\n', 'the compiled memory')
    check('remember 32\n' in compiled(in_circuit('At(WakeUp) { Fire(Remember()); }')), 'without the number')
    for body, part in (('Fire(m);', 'only works inside At(WakeUp)'), (fire + fire, 'already fires a memory'), (fire + 'At(Always) { Scale(Shared(1), 0.5f); }', 'has nothing else'),
                       (fire + 'Keep({ "a" });', 'has nothing else'), ('At(WakeUp) { Fire(m); Scale(Shared(1), 0.5f); }', 'cannot be inside At(WakeUp)'),
                       ('At(WakeUp, Last(2)) { Fire(m); }', 'takes no time'), ('', 'changes nothing'), ('Memory n = Remember(257);' + fire, 'from 4 to 256 places'),
                       ('At(WakeUp) { Fire(32); }', 'write Remember(32)'), ('At(WakeUp) { }', 'changes nothing')):
        said = list_errors(in_circuit('Memory m = Remember();\n' + body))
        check(part in said, f'{body}: wanted "{part}", came "{said}"')
    for bits, line in (('', '16 32'), (', 32', '32 32'), (', 32, 16', '32 16'), (', 16, 16', '16 16')):
        check(compiled(in_circuit(f'Memory m = Remember(128);\nAt(WakeUp) {{ Write(m{bits}); }}')) == f'pulse 1\ncircuit A\nremember 128\nwrite {line}\nend\n', f'Write(m{bits})')
    for body, part in (('Write(m);', 'only works inside At(WakeUp)'), ('At(WakeUp) { Write(m, 8); }', 'the attention in 16 or 32 bits, not 8'),
                       ('At(WakeUp) { Write(m, 16, 1); }', 'the linear memories in 16 or 32 bits, not 1'), ('At(WakeUp) { Write(m); Fire(m); }', 'already fires a memory'),
                       ('At(WakeUp) { Fire(m); Write(m); }', 'already wakes a memory'), ('At(WakeUp) { Write(m); }\nKeep({ "a" });', 'has nothing else'),
                       ('At(WakeUp) { Write(m); Skip(1); }', 'only Fire or Write')):
        said = list_errors(in_circuit('Memory m = Remember();\n' + body))
        check(part in said, f'{body}: wanted "{part}", came "{said}"')
    check('only circuit of its program' in list_errors(in_circuit('At(WakeUp) { Fire(Remember()); }') + 'Circuit B { At(Always) { Scale(Shared(1), 0.5f); } Keep({ "x" }); }'), 'a memory beside another circuit')


def test_directions():
    def fails(body, part, cases=CASES):
        body += '\nKeep({ "x" });'
        try:
            pulse.write_circuits(pulse.compile_program(f'{TOP}Circuit A\n{{\n{body}\n}}\n'), Words(), cases)
            check(False, f'accepted: {part}')
        except (pulse.SourceError, ValueError) as e:
            check(part in str(e), f'wanted "{part}", came {e}')
    fails('Remove(12, a);', 'line 5: layer 12 does not exist: "a" goes from 0 to 11')
    fails('Remove(3, a - 0.9999999999f * a);', 'line 5: the concept a has no direction in layer 3')
    fails('Remove(3, a);', 'needs the directions', None)
    with tempfile.TemporaryDirectory() as folder:
        write_table(Path(folder) / 'a.npy', 4, 8, 1)
        write_table(Path(folder) / 'b.npy', 4, 6, 1)
        fails('Remove(3, a);\nRemove(3, b);', 'line 6: "b" is of another model: 4 layers of 6, and here there are 4 of 8', Directions(folder))
        (Path(folder) / 'a.npy').write_bytes(b'nothing')
        fails('Remove(3, a);', 'it is not a .npy file', Directions(folder))


S = 'Signal s = Along(3, a);\n'                                         # what follows is on line 6
REST = '{ Scale(Head(5, 1), 0.0f); }'
A3, B7 = f"signal 3 {bits('a', 3)}", f"signal 7 {bits('b', 7)}"


def test_rules():
    off = 'scale head 5 1 0'
    gives(S + 'When(s > 0.25f) ' + REST, A3, 'rule 0 1 0 again', 'when 0 above 0.25', off)
    gives(S + 'When(0.25f > s) ' + REST, A3, 'rule 0 1 0 again', 'when 0 below 0.25', off)
    gives(S + 'When(1.0f - 2.0f * s > 0.5f) ' + REST, A3, 'rule 0 1 0 again', 'when 0 below 0.25', off)
    gives(S + 'When(-s / 2.0f < 0.25f) ' + REST, A3, 'rule 0 1 0 again', 'when 0 above -0.5', off)
    gives(S + 'When(s > 0.25f, Wait(1 + 1), Last(8), Fade(4), Once) ' + REST, A3, 'rule 2 8 4 once', 'when 0 above 0.25', off)
    gives(S + 'When(s > 0.25f, ToTheEnd) ' + REST, A3, 'rule 0 0 0 again', 'when 0 above 0.25', off)
    gives(S + 'When(s > 0.25f && Along(7, b) < 0.5f && s < 0.75f) ' + REST, A3, B7, 'rule 0 1 0 again', 'when 0 above 0.25', 'when 1 below 0.5', 'when 0 below 0.75', off)
    gives('At(FirstWord) ' + REST, 'rule 0 0 0 again', off)
    gives('At(FirstWord, Last(3)) ' + REST, 'rule 0 3 0 again', off)
    gives('At(FirstWord, Fade(3)) ' + REST, 'rule 0 1 3 again', off)
    gives('At(FirstWord, Wait(5)) ' + REST, 'rule 5 0 0 again', off)
    gives(S + 'At(FirstWord) { Scale(Shared(9), 1.0f - 0.5f * s); Push(8, b, s * 2); }', A3, 'rule 0 0 0 again', 'scale shared 9 1 -0.5 0', f"push 8 {bits('b', 8)} 0 2 0")
    gives(S + 'At(FirstWord) { Scale(Shared(9), 0.5f + s - s.x); }'.replace(' - s.x', ' * 0.0f'), 'rule 0 0 0 again', 'scale shared 9 0.5')
    gives('At(FirstWord) { Push(8, 2.0f * b, -1); Skip(9); Skip(2); }', 'rule 0 0 0 again', f"push 8 {bits('b', 8)} -1", 'skip 9', 'skip 2')
    gives(S + 'When(s > 0.25f, Once) { EndThinking(); }\nAt(FirstWord, Wait(40)) EndAnswer();', A3, 'rule 0 1 0 once', 'when 0 above 0.25', 'end_of thinking 3 4 6', 'rule 40 0 0 again', 'end_of answer 5')
    gives('for (int i = 0; i < 2; i++) { When(Along(3, a) > 0.25f * i) { Scale(Head(5, i), 0.0f); } }', A3, 'rule 0 1 0 again', 'when 0 above 0', 'scale head 5 0 0', 'rule 0 1 0 again', 'when 0 above 0.25', 'scale head 5 1 0')
    gives('At(FirstWord) ' + REST + '\nAt(Always) { Scale(Shared(1), 0.5f); }', 'always shared 1 0.5', 'rule 0 0 0 again', off)
    whole = bent('Group k = { Head(2, 1) };\nAt(LastWord) { Scale(k, 0.0f); }\nProve(k, Random(5));\nRemove(4, a);\nKeep({ "x" });\nAt(FirstWord) ' + REST)
    check([x.split()[0] for x in whole.splitlines()] == ['pulse', 'circuit', 'stop', 'remove', 'prove', 'last_word', 'keep', 'rule', 'scale', 'end'], whole)
    check([pulse.needs_words(pulse.compile_program(f'Circuit A {{ At(FirstWord) {{ {x}; }} Keep({{ "x" }}); }}')) for x in ('Skip(1)', 'EndAnswer()', 'EndThinking()')] == [True, True, True], 'rules with Keep need the tokenizer')
    gives('Limit x = Along(3, a) > 0.25f;\nWhen(x) ' + REST, A3, 'rule 0 1 0 again', 'when 0 above 0.25', off)


def test_rule_errors():
    refuses(S + 'When(s) ' + REST, 'When expected a comparison with a Signal but found Signal', 6)
    refuses(S + 'When(true) ' + REST, 'found bool', 6)
    refuses(S + 'When(s > 0.2f || s < 0.1f) ' + REST, 'one When for each side', 6)
    refuses(S + 'When(!(s > 0.2f)) ' + REST, '< in the place of >', 6)
    refuses(S + 'When(s >= 0.2f) ' + REST, 'compared with < or >', 6)
    refuses(S + 'When(s > Along(7, b)) ' + REST, 'one signal at a time', 6)
    refuses(S + 'When(s > 0.2f && true) ' + REST, 'decided in each word', 6)
    refuses(S + 'if (s > 0.2f) ' + REST, 'write When(...)', 6)
    refuses(S + 'When(s > 1.0f) ' + REST, 'this never happens', 6)
    refuses(S + 'When(s > 0.5f && s < 0.4f) ' + REST, 'this never happens', 6)
    refuses(S + 'When(s > -1.5f) ' + REST, 'this always happens', 6)
    refuses(S + 'When(s * 0 > 0.5f) ' + REST, 'nothing is left of the signal', 6)
    refuses(S + 'When(s > 0.2f, Soon) ' + REST, 'expected a time', 6)
    refuses(S + 'When(s > 0.2f, Last(2), Last(3)) ' + REST, 'Last is twice', 6)
    refuses(S + 'When(s > 0.2f, Last(0)) ' + REST, 'Last takes from 1', 6)
    refuses(S + 'When(s > 0.2f, Wait(-1)) ' + REST, 'Wait takes from 0', 6)
    refuses(S + 'When(s > 0.2f, Last(1.5f)) ' + REST, 'expected int but found float', 6)
    refuses(S + 'When(s > 0.2f, ToTheEnd, Fade(2)) ' + REST, 'do not go together', 6)
    refuses('At(FirstWord, Once) ' + REST, 'already happens only once', 5)
    refuses(S + 'When(s > 0.2f) { }', 'changes nothing', 6)
    refuses(S + 'When(s > 0.2f) { When(s > 0.3f) ' + REST + ' }', 'inside another moment (join the conditions with &&)', 6)
    refuses('At(Always) { At(FirstWord) ' + REST + ' }', 'inside another moment', 5)
    refuses('At(FirstWord) { At(Always) ' + REST + ' }', 'At cannot be inside At(FirstWord)', 5)
    refuses('At(FirstWord) { Remove(3, a); }', 'Remove goes outside At(FirstWord)', 5)
    refuses('At(FirstWord) { Keep({ "x" }); }', 'Keep goes outside', 5)
    refuses('Push(3, a, 1.0f);', 'only works inside When', 5)
    refuses('At(Always) { Skip(3); }', 'only works inside When', 5)
    refuses(S + 'At(Always) { Scale(Shared(1), s); }', 'needs When or At(FirstWord)', 6)
    refuses('At(FirstWord) { Scale(Shared(1), 1.0f); }', 'strength 1 leaves', 5)
    refuses('At(FirstWord) { Scale(Shared(1), 0.5f); Scale(Shared(1), 0.2f); }', 'already changed on line 5', 5)
    refuses('At(FirstWord) { Skip(1); Skip(1); }', 'already skipped', 5)
    refuses('At(FirstWord) { Push(1, a, 0.0f); }', 'pushes nothing', 5)
    refuses('At(FirstWord) { Push(1, a - a, 1.0f); }', 'cancelled out', 5)
    refuses('At(FirstWord) { EndAnswer(); EndThinking(); }', 'already has a stop', 5)
    refuses('Signal s = Along(3, "a");\nAt(FirstWord) ' + REST, 'expected Concept but found Text', 5)
    refuses('Signal s = 1.0f;\nAt(FirstWord) ' + REST, 'expected Signal but found float', 5)
    refuses('At(FirstWord) ' + REST + '\nProve(Head(5, 1), Random(5));', 'a proof is only of what changes At(LastWord)', 6)
    refuses('At(FirstWord) ' + REST + '\nAt(Always) { Scale(Shared(1), 0.5f); }\nProve(Head(5, 1), Random(5));', 'a proof is only of what changes At(LastWord)', 7)
    refuses('At(LastWord) ' + REST + '\nProve(Head(5, 1), Random(5));\nAt(FirstWord) ' + REST, 'its proof would not count this rule', 7)
    refuses('At(FirstWord) { Skip(-1); }', 'layer -1 does not exist', 5)
    refuses('Signal s = Along(-1, a);\nAt(FirstWord) ' + REST, 'layer -1 does not exist', 5)
    refuses('At(LastWord) { Push(3, a, 1.0f); }', 'only works inside When', 5)
    wrong('void Start() { At(FirstWord) { Skip(1); } }\nint n = Go();\nint Go() { Start(); return 1; }\nCircuit A { }\n', 'only works inside a Circuit', 1)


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


CASE = {'pergunta': 'How  many?', 'certa': 'Many.', 'dose': 2.0, 'ajuste': [{'camada': 3, 'modo': 'afrouxar'}, {'camada': 4, 'modo': 'tensionar'}]}


def test_case(folder):
    with tempfile.TemporaryDirectory() as place:
        path = Path(place) / 'a.json'
        path.write_text(json.dumps(CASE), encoding='utf-8')
        source = from_case.assemble(path)
        check(source.startswith('// Assembled from the case a of the Pulse tab.\n// Question: How many?\n// Right answer: Many.\nCircuit CaseA\n'), source)
        check("has no Keep" in list_errors(source), "a case needs real questions")
        source = source.replace('// Keep({ "...", "..." }, 24);', 'Keep({ "2+2?" });')
        text = pulse.write_circuits(pulse.compile_program(source, CASES.names), Words(), CASES)
        check(text == f"pulse 1\ncircuit CaseA\nstop 5\nremove 3 all 2 1 {bits('a', 3)}\nremove 4 all -2 1 {bits('a', 4)}\nkeep 24 1 10 7\nend\n", text)
        for change, part in (({'ajuste': []}, 'no layer changed'), ({'base': 'x'}, 'starts from another one')):
            path.write_text(json.dumps({**CASE, **change}), encoding='utf-8')
            try:
                from_case.assemble(path)
                check(False, f'accepted a case: {part}')
            except from_trace.TraceError as e:
                check(part in str(e), str(e))
    if folder:
        (folder / 'weights.circuit').write_text(text, encoding='utf-8', newline='\n')
        body = 'Signal s = Along(3, a);\nRemove(4, a);\nWhen(s > 0.25f && Along(7, b) < 0.5f, Wait(1), Last(8), Fade(4), Once) { Scale({ Head(5, 1), Shared(6) }, 1.0f - 2.0f * s); Push(6, b, -0.3f); }\n'
        body += 'At(FirstWord, Last(20)) { Skip(9); }\nWhen(s > 0.6f) { EndThinking(); }\nAt(FirstWord, Wait(90)) { EndAnswer(); }\nKeep({ "x" });'
        only = bent('At(FirstWord) { Skip(2); }').removeprefix('pulse 1\n').replace('circuit A', 'circuit OnlyRules')
        (folder / 'rules.circuit').write_text(bent(body) + only, encoding='utf-8', newline='\n')


def test_examples_and_pages(folder):
    for path in sorted((HERE / 'examples').glob('*.pulse')):
        check(list_errors(path.read_text(encoding='utf-8')) == '', f'{path.name}: {list_errors(path.read_text(encoding="utf-8"))}')
    cases = Directions(HERE / 'examples' / 'directions')
    shown = {}                                                          # name of the circuit -> its compiled file
    for path in sorted((HERE / 'examples').glob('*.pulse')):
        plan = pulse.compile_program(path.read_text(encoding='utf-8'), cases.names)
        shown[plan['circuits'][0]['name']] = pulse.write_circuits(plan, Words() if pulse.needs_words(plan) else None, cases)
    first = compiled((HERE / 'examples' / 'fact.pulse').read_text(encoding='utf-8'))
    pages = 0
    for page in [HERE / 'README.md', *sorted((HERE / 'docs').glob('*.md'))]:
        for kind, source in re.findall(r'```(\w*)\n(.*?)```', page.read_text(encoding='utf-8'), re.S):
            if kind == 'cpp' and re.search(r'^Circuit ', source, re.M) and source.endswith('}\n'):     # the first line may be the error it gives
                wanted = source.split('\n', 1)[0].removeprefix('// ') if source.startswith('// line ') else ''
                check(list_errors(source) == wanted, f'{page.name}: wanted "{wanted}", came "{list_errors(source)}"\n{source}')
                pages += 1
            elif kind == '' and source.startswith('pulse 1') and '...' not in source:
                check(source == shown.get(source.split()[3]), f'{page.name}: the compiled file shown is not the real one\n{source}')
                pages += 1
            elif kind == 'cpp' and 'int main' in source and folder:
                (folder / 'page.cpp').write_text(source, encoding='utf-8', newline='\n')
                (folder / 'page.circuit').write_text(first, encoding='utf-8', newline='\n')
    check(pages >= 15, f'only {pages} programs found in the pages')


def write_model(path, layers=4, hidden=8, cut='qwen4'):
    """the header of a GGUF file with a small vocabulary: each byte is a word, and so are `hi` and the four marks"""
    shown = [*range(33, 127), *range(161, 173), *range(174, 256)]
    others = [b for b in range(256) if b not in shown]
    letter = {b: chr(b) for b in shown} | {b: chr(256 + i) for i, b in enumerate(others)}
    tokens = [letter[b] for b in range(256)] + ['hi', '<|im_start|>', '<|im_end|>', '<think>', '</think>']
    text = lambda s: struct.pack('<Q', len(s.encode())) + s.encode()
    texts = lambda items: struct.pack('<IIQ', 9, 8, len(items)) + b''.join(map(text, items))
    keys = {'general.architecture': struct.pack('<I', 8) + text('tiny'), 'tiny.block_count': struct.pack('<II', 4, layers), 'tiny.embedding_length': struct.pack('<II', 4, hidden),
            'tokenizer.ggml.model': struct.pack('<I', 8) + text('gpt2'), 'tokenizer.ggml.pre': struct.pack('<I', 8) + text(cut), 'tokenizer.ggml.tokens': texts(tokens),
            'tokenizer.ggml.token_type': struct.pack('<IIQ', 9, 5, len(tokens)) + struct.pack(f'<{len(tokens)}i', *[1] * 257, *[3] * 4), 'tokenizer.ggml.merges': texts(['h i'])}
    path.write_bytes(b'GGUF' + struct.pack('<IQQ', 3, 0, len(keys)) + b''.join(text(k) + v for k, v in keys.items()))


def test_model():
    with tempfile.TemporaryDirectory() as folder:
        model = Path(folder) / 'tiny.gguf'
        write_model(model)
        words = ModelWords(model)
        hi, start, stop, opens, closes = range(256, 261)
        check((words.layers, words.hidden, words.stop, words.thinking) == (4, 8, stop, (opens, closes)), 'what the header says')
        check(words.cut('hi!\n') == [hi, 33, 10] and words.read(words.cut('olá 你好 <think>')) == 'olá 你好 <think>', 'text to numbers and back')
        check(opens not in words.cut('<think>'), 'the name of a mark inside a text stays text')
        asked = [start, *b'user\n', hi, stop, 10, start, *b'assistant\n', opens, 10, 10, closes, 10, 10]
        check(words.ask('hi') == asked, f'the question: {words.ask("hi")}')
        source = in_circuit('At(Always) { Scale(Shared(1), 0.5f); }\nAt(FirstWord) { EndThinking(); }\nKeep({ "hi" }, 3);')
        text = pulse.write_circuits(pulse.compile_program(source), words)
        check(f'stop {stop}\n' in text and f'keep 3 {" ".join(map(str, asked))}\n' in text and f'end_of thinking {opens} {closes} 10 10\n' in text, text)
        write_model(model, cut='another')
        try:
            ModelWords(model)
            check(False, 'accepted a model that cuts its text in an unknown way')
        except ValueError as e:
            check('does not know how the file cuts its text' in str(e), str(e))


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
    check(code == 1 and out == '' and 'no errors, but it has questions' in err and '--model' in err, err)
    with tempfile.TemporaryDirectory() as folder:
        model, program = Path(folder) / 'tiny.gguf', Path(folder) / 'q.pulse'
        write_model(model)
        program.write_text(in_circuit('At(Always) { Scale(Shared(1), 0.5f); }\nKeep({ "hi" }, 3);'), encoding='utf-8')
        code, out, err = run('compile', program, '--model', model)
        check(code == 0 and '\nkeep 3 257 ' in out and err == '', f'with --model: {out}{err}')
        code, out, err = run('compile', HERE / 'examples' / 'weights.pulse', '--directions', HERE / 'examples' / 'directions', '--model', model)
        check(code == 1 and out == '' and 'is of another model' in err, f'directions of another model: {out}{err}')
    code, out, err = run('compile', HERE / 'examples' / 'guard.pulse')
    check(code == 1 and out == '' and '--model' in err, err)


if __name__ == '__main__':
    target = Path(sys.argv[1]) if len(sys.argv) > 1 else None
    if target:
        target.mkdir(parents=True, exist_ok=True)
    test_programs()
    test_values()
    test_questions(target)
    test_errors()
    test_weights()
    test_memory()
    test_model()
    test_directions()
    test_rules()
    test_rule_errors()
    test_broken_sources()
    test_trace()
    test_case(target)
    test_examples_and_pages(target)
    test_command_line()
    for failure in failures:
        print('FAIL', failure)
    print(f'{done - len(failures)} of {done} passed')
    sys.exit(bool(failures))
