"""The compiler of Pulse: reads a .pulse program and gives the plan, or the compiled .circuit file.

    Circuit Fact1
    {
        Group key = { Expert(38, 125), Shared(36) };

        At(LastWord) { Scale(key, 0.0f); }
        Prove(key, Random(5));
    }

A circuit can hold four kinds of things:

    Remove, Reinforce, Route            distort the weights of a layer while the circuit is in
    At(Always) { Scale(...); }          pieces changed in every word
    At(LastWord) { Scale(...); }        pieces changed on the last word of the text, each one under a proof
    When(...) { }, At(FirstWord) { }    rules, decided in each word while the model answers

A memory circuit holds only At(WakeUp) { Fire(...); }: its weights come from a conversation, so the engine finishes it.
With Write in the place of Fire, what the fire left is kept in a file and written straight from it.

The whole program runs here, at compile time. What is left is a list with nothing to calculate.

Four steps: split_source (text -> tokens), Reader (tokens -> tree), Checker (types, without running) and Runner (plan).
Only the standard library is used, and no model is needed, except to turn questions into numbers: see write_circuits."""
import difflib
import math
import re
import struct
import sys
from collections import namedtuple

from directions import write_bits

MAX_STEPS = 200_000        # loop turns + calls
MAX_DEPTH = 200            # function inside function
MAX_ERRORS = 20
MAX_TEXT = 20_000          # letters in a text put together
MIN_DRAWS, MAX_DRAWS = 5, 1000
MIN_QUESTIONS, MAX_KEPT_WORDS = 4, 200
MAX_DUAL = 10              # refuse near-parallel directions
MAX_DISTORTION = 3         # strength of Remove, Reinforce and Route
MAX_RULE_WORDS = 100_000   # in Wait, Last and Fade
MIN_PLACES, MAX_PLACES = 4, 256
MEMORY_BITS = (16, 32)

Piece = namedtuple('Piece', 'kind layer index')
Line = namedtuple('Line', 'base gain signal')                           # base + gain * signal; signal: (layer, ((region, weight), ...)) or None
Limit = namedtuple('Limit', 'signal above value')


class SourceError(Exception):
    def __init__(self, line, column, message, hint=''):
        super().__init__(f'line {line}: {message}' + (f' ({hint})' if hint else ''))
        self.line, self.column, self.message, self.hint = line, column, message, hint


def find_similar(name, options):
    """the option most like the name (upper and lower case count the same), or None"""
    known = {o.lower(): o for o in options}
    found = difflib.get_close_matches(name.lower(), list(known), 1, 0.6)
    return known[found[0]] if found else None


# ---------------------------------------------------------------- tokens

TYPES = ('int', 'float', 'bool', 'Text', 'Layer', 'Samples', 'Table', 'Row', 'Piece', 'Group', 'Concept', 'Signal', 'Limit', 'Memory')
RESERVED = set(TYPES) | {'void', 'const', 'if', 'else', 'for', 'while', 'return', 'true', 'false', 'Circuit', 'At', 'When', 'LastWord', 'FirstWord', 'Always', 'WakeUp'}
FROM_OTHERS = {'string': 'Text', 'char': 'Text', 'double': 'float', 'long': 'int', 'boolean': 'bool'}   # habits from other languages

Token = namedtuple('Token', 'kind value line column raw')               # kind: name, reserved, int, float, text, sign, end

PATTERN = re.compile(r'''
    (?P<empty>\s+ | //[^\n]*)
  | (?P<block>/\*.*?\*/)
  | (?P<float>(?:\d+\.\d*|\.\d+)f?|\d+f)(?![A-Za-z0-9_.])
  | (?P<int>\d+)(?![A-Za-z0-9_.])
  | (?P<name>[A-Za-z_][A-Za-z0-9_]*)
  | (?P<text>"(?:[^"\\\n]|\\[^\n])*")
  | (?P<sign>(?!/\*)(?:\+\+|--|[+\-*/=!<>]=|&&|\|\||[+\-*/%=!<>(){}\[\],;:]))
''', re.X | re.S)
ESCAPES = {'"': '"', '\\': '\\', 'n': '\n', 't': '\t'}


def split_source(source):
    """(tokens, errors) of the whole program; the last token is always the end"""
    tokens, errors = [], []
    i, line, start = 0, 1, 0                                            # start = where the current line begins
    while i < len(source):
        column = i - start + 1
        m = PATTERN.match(source, i)
        if not m:
            i = skip_unknown(source, i, line, column, errors)
            continue
        raw, kind = m.group(), m.lastgroup
        if kind == 'name':
            tokens.append(Token('reserved' if raw in RESERVED else 'name', raw, line, column, raw))
        elif kind == 'int':
            if len(raw) > 18:
                errors.append(SourceError(line, column, 'this number is too big'))
            else:
                tokens.append(Token('int', int(raw), line, column, raw))
        elif kind == 'float':
            tokens.append(Token('float', float(raw.rstrip('f')), line, column, raw))
        elif kind == 'text':
            tokens.append(Token('text', read_escapes(raw, line, column, errors), line, column, raw))
        elif kind == 'sign':
            tokens.append(Token('sign', raw, line, column, raw))
        if '\n' in raw:
            line += raw.count('\n')
            start = i + raw.rindex('\n') + 1
        i = m.end()
    tokens.append(Token('end', '', line, len(source) - start + 1, ''))
    return tokens, errors


def skip_unknown(source, i, line, column, errors):
    """notes the error of something that is not of the language and gives where to go on"""
    c = source[i]
    line_end = source.find('\n', i)
    line_end = len(source) if line_end < 0 else line_end
    if source.startswith('/*', i):
        errors.append(SourceError(line, column, 'this comment never ends', "add '*/'"))
        return len(source)
    if c == '"':
        errors.append(SourceError(line, column, 'this text never ends', 'close it with " on the same line'))
        return line_end
    if c.isdigit():
        raw = re.match(r'[\w.]+', source[i:]).group()
        errors.append(SourceError(line, column, f'"{raw}" is not a number', 'write numbers like 3, 0.5 or 1.0f'))
        return i + len(raw)
    hint = {"'": 'texts use double quotes', '&': 'write && for "and"', '|': 'write || for "or"', '#': 'comments start with //',
            '.': 'write a decimal like 0.5'}.get(c, '')
    errors.append(SourceError(line, column, f'"{c}" is not part of the language', hint))
    if c == "'":                                                        # skips the whole text, or each word would be an error
        close = source.find("'", i + 1, line_end)
        return close + 1 if close > 0 else line_end
    return i + 1


def read_escapes(raw, line, column, errors):
    def change(m):
        if m.group(1) not in ESCAPES:
            errors.append(SourceError(line, column + m.start(), f'"{m.group()}" means nothing inside a text', r'use \" \\ \n or \t'))
        return ESCAPES.get(m.group(1), '')
    return re.sub(r'\\(.)', change, raw)[1:-1]


# ---------------------------------------------------------------- tree

class Node:
    """kind says which fields exist; type (of the value), widen (int that becomes float) and single (one Piece where a Group goes)
    come from the Checker."""

    def __init__(self, kind, where, **fields):
        self.kind, self.line, self.column = kind, where.line, where.column
        self.type, self.widen, self.single = None, False, False
        self.__dict__.update(fields)


LEVEL = {'||': 1, '&&': 2, '==': 3, '!=': 3, '<': 4, '<=': 4, '>': 4, '>=': 4, '+': 5, '-': 5, '*': 6, '/': 6, '%': 6}
ASSIGN = ('=', '+=', '-=', '*=', '/=')
TIMES = ('Wait', 'Last', 'Fade', 'Once', 'ToTheEnd')                    # of a rule; the last two take no number


class Reader:
    """Tokens -> {'globals', 'functions', 'circuits'}. An error does not stop the reading: it skips to the next statement."""

    def __init__(self, tokens):
        self.tokens, self.i = tokens, 0
        self.errors = []
        self.broken = False                                             # something was left unread: no use in checking the types

    # ---- walking through the tokens
    @property
    def now(self):
        return self.tokens[self.i]

    def peek(self, n=1):
        return self.tokens[min(self.i + n, len(self.tokens) - 1)]

    def step(self):
        t = self.now
        if t.kind != 'end':
            self.i += 1
        return t

    def sees(self, *values):
        return self.now.kind in ('sign', 'reserved') and self.now.value in values

    def accept(self, value):
        return self.step() if self.sees(value) else None

    def expect(self, value, hint=''):
        if self.sees(value):
            return self.step()
        self.fail(f"expected '{value}' but found {self.show()}", hint)

    def show(self):
        t = self.now
        return 'the end of the program' if t.kind == 'end' else f'the text {t.raw}' if t.kind == 'text' else f"'{t.raw}'"

    def fail(self, message, hint='', where=None):
        where = where or self.now
        raise SourceError(where.line, where.column, message, hint)

    def read_semicolon(self):
        """a ';' missing at the end of a line is noted in its place, and the reading goes on as if it were there"""
        if self.accept(';'):
            return
        before = self.tokens[self.i - 1]
        e = SourceError(before.line, before.column + len(before.raw), f"expected ';' but found {self.show()}", "add ';'")
        if self.now.line == before.line and not self.sees('}'):
            raise e
        self.errors.append(e)

    def recover(self, e, start):
        """notes the error and skips to the end of the statement (or of its block)"""
        self.errors.append(e)
        self.broken = True
        if self.i == start and not self.sees('}'):
            self.step()
        depth = sum((t.value == '{') - (t.value == '}') for t in self.tokens[start:self.i] if t.kind == 'sign')      # already open
        while self.now.kind != 'end':
            new_line = self.now.line > self.tokens[self.i - 1].line
            if depth == 0 and (self.sees('}') or new_line and self.now.kind == 'reserved' and self.now.value != 'else'):
                return
            t = self.step()
            if t.kind != 'sign':
                continue
            depth += (t.value == '{') - (t.value == '}')
            if depth == 0 and (t.value == ';' or t.value == '}' and not self.sees(';', ',', ')', 'else')):
                return

    # ---- top level
    def read_program(self):
        program = {'globals': [], 'functions': [], 'circuits': []}
        place = {'function': 'functions', 'circuit': 'circuits', 'declare': 'globals'}
        while self.now.kind != 'end':
            start = self.i
            try:
                node = self.read_top()
                program[place[node.kind]].append(node)
            except SourceError as e:
                self.recover(e, start)
                self.accept('}')
        return program

    def read_top(self):
        if self.accept('Circuit'):
            name = self.read_name('circuit')
            return Node('circuit', name, name=name.value, body=self.read_block())
        if self.sees('}'):
            self.fail("this '}' closes nothing", 'remove it')
        if not self.starts_declaration():
            self.fail(f'expected a variable, a function or a Circuit but found {self.show()}', 'commands go inside a circuit, like Circuit Name { ... }')
        const = self.accept('const')
        kind = self.read_type(with_void=True)
        name = self.read_name('function' if kind.value == 'void' else 'variable or function')
        if not self.sees('('):
            return self.read_variable(kind, name, bool(const))
        if const:
            self.fail('a function cannot be const', "remove 'const'", const)
        params = self.read_list(')', self.read_parameter)
        if not self.sees('{'):
            self.fail(f"expected '{{' but found {self.show()}", 'write the body here; functions can be called before they are written')
        return Node('function', name, name=name.value, gives=kind.value, params=params, body=self.read_block())

    def starts_declaration(self):
        """a type or const; two names in a row are a declaration with the type misspelled"""
        return self.sees('const', 'void', *TYPES) or self.now.kind == 'name' and self.peek().kind == 'name'

    def read_type(self, with_void=False):
        t = self.now
        if self.sees(*TYPES) or with_void and self.sees('void'):
            return self.step()
        if self.sees('void'):
            self.fail('void is only for functions that give back nothing')
        if t.kind == 'name':
            right = FROM_OTHERS.get(t.value.lower()) or find_similar(t.value, TYPES + ('void',))
            self.fail(f"there is no type called '{t.value}'", f"did you mean '{right}'?" if right else 'types: ' + ', '.join(TYPES))
        self.fail(f'expected a type but found {self.show()}', 'types: ' + ', '.join(TYPES))

    def read_name(self, what):
        if self.now.kind == 'name':
            return self.step()
        self.fail(f'expected the name of the {what} but found {self.show()}',
                  f"'{self.now.value}' is a word of the language, pick another name" if self.now.kind == 'reserved' else '')

    def read_parameter(self):
        const = self.accept('const')
        kind = self.read_type()
        name = self.read_name('parameter')
        return Node('parameter', name, name=name.value, holds=kind.value, const=bool(const))

    def read_variable(self, kind, name, const):
        """after `Type name`: the first value and the ';'"""
        if kind.value == 'void':
            self.fail('a variable cannot be void', 'void is only for functions that give back nothing', kind)
        if self.sees('('):
            self.fail(f"expected '=' but found {self.show()}", 'functions cannot be written inside another function')
        if not self.sees('='):
            self.fail(f"'{name.value}' needs a first value", f'write {kind.value} {name.value} = ...;', name)
        self.step()
        node = Node('declare', name, name=name.value, holds=kind.value, const=const, value=self.read_expression())
        self.read_semicolon()
        return node

    def read_list(self, close, read_item):
        """items between commas, from the sign that opens to the one that closes"""
        opened, items = self.step(), []
        while not self.sees(close):
            items.append(read_item())
            if self.accept(','):
                if close == ')' and self.sees(')'):
                    self.fail("expected a value after ',' but found ')'", "remove the ','")
            elif not self.sees(close):
                self.fail(f"expected ',' or '{close}' but found {self.show()}", f"the '{opened.value}' is on line {opened.line}")
        self.step()
        return items

    # ---- statements
    def read_block(self):
        opened, out = self.expect('{'), []
        while not self.sees('}'):
            if self.now.kind == 'end':
                self.broken = True
                self.fail("this '{' is never closed", "add '}'", opened)
            start = self.i
            try:
                node = self.read_statement()
                if node:
                    out.append(node)
            except SourceError as e:
                if self.now.kind == 'end':
                    raise
                self.recover(e, start)
        self.step()
        return out

    def read_body(self):
        """a block, or one statement without braces"""
        if self.sees('{'):
            return self.read_block()
        node = self.read_statement()
        return [node] if node else []

    def read_statement(self):
        t = self.now
        if self.sees('Circuit'):
            self.fail('a Circuit goes outside the functions and the other circuits')
        if self.accept('At'):
            return self.read_moment(t)
        if self.accept('When'):
            self.expect('(')
            return self.read_rule(t, self.read_expression())
        if self.accept(';'):
            return None
        if self.sees('{'):
            return Node('block', t, body=self.read_block())
        if self.sees('if'):
            return self.read_if()
        if self.sees('for'):
            return self.read_for()
        if self.accept('while'):
            self.expect('(')
            condition = self.read_expression()
            self.close_condition()
            return Node('while', t, condition=condition, body=self.read_body())
        if self.accept('return'):
            value = None if self.sees(';', '}') else self.read_expression()
            self.read_semicolon()
            return Node('return', t, value=value)
        if self.sees('else'):
            self.fail("this 'else' has no 'if' before it", "'else' comes right after the body of an 'if'")
        node = self.read_declaration() if self.starts_declaration() else None
        if node is None:
            node = self.read_simple()
            self.read_semicolon()
        return node

    def read_moment(self, at):
        self.expect('(')
        if self.accept('FirstWord'):
            return self.read_rule(at, None)
        name = self.now.value
        if name == 'WakeUp' and self.accept(name) and self.sees(','):
            self.fail('At(WakeUp) takes no time', 'the circuit fires once and goes out')
        if name != 'WakeUp' and not self.accept('LastWord') and not self.accept('Always'):
            self.fail(f'At expected LastWord, FirstWord or Always but found {self.show()}',
                      'LastWord: only the last word of the text; FirstWord: from the first word of the answer; Always: every word while the circuit is in; WakeUp: once, when a memory fires')
        self.expect(')')
        return Node('moment', at, when=name, body=self.read_body())

    def read_rule(self, at, condition):
        """after the condition of When, or after At(FirstWord: the times and the body"""
        times = {}
        while self.accept(','):
            self.read_time(times)
        self.close_condition()
        return Node('rule', at, condition=condition, times=times, body=self.read_body())

    def read_time(self, times):
        t = self.now
        if t.kind != 'name' or t.value not in TIMES:
            self.fail(f'expected a time but found {self.show()}', 'Wait(2), Last(8), Fade(4), Once or ToTheEnd')
        self.step()
        if t.value in times:
            self.fail(f'{t.value} is twice here', where=t)
        value = None
        if t.value not in ('Once', 'ToTheEnd'):
            self.expect('(')
            value = self.read_expression()
            self.expect(')')
        times[t.value] = t, value

    def read_declaration(self):
        const = self.accept('const')
        kind = self.read_type(with_void=True)
        return self.read_variable(kind, self.read_name('variable'), bool(const))

    def close_condition(self):
        self.expect(')', "use '==' to compare" if self.sees('=') else '')

    def read_if(self):
        t = self.step()
        self.expect('(')
        condition = self.read_expression()
        self.close_condition()
        then = self.read_body()
        other = self.read_body() if self.accept('else') else None
        return Node('if', t, condition=condition, then=then, other=other)

    def read_for(self):
        t = self.step()
        self.expect('(')
        k = 1 if self.sees('const') else 0
        if self.peek(k + 2).value == ':' and self.peek(k + 2).kind == 'sign':
            variable = self.read_parameter()
            self.step()
            items = self.read_expression()
            self.expect(')')
            return Node('each', t, variable=variable, items=items, body=self.read_body())
        first = condition = after = None
        if self.starts_declaration():
            first = self.read_declaration()
        elif not self.accept(';'):
            first = self.read_simple()
            self.expect(';', 'write for (start; condition; step)')
        if not self.sees(';'):
            condition = self.read_expression()
        self.expect(';', 'write for (start; condition; step)')
        if not self.sees(')'):
            after = self.read_simple()
        self.expect(')')
        return Node('for', t, first=first, condition=condition, after=after, body=self.read_body())

    def read_simple(self):
        """an assignment, ++/-- or a call. a += b becomes a = a + b right here."""
        if self.sees('++', '--'):
            self.fail(f"'{self.now.value}' goes after the name", f'write i{self.now.value}')
        t = self.now
        node = self.read_expression()
        op = self.now
        if self.sees(*ASSIGN, '++', '--'):
            self.step()
            if node.kind != 'name':
                self.fail('only a variable can receive a value', where=t)
            if op.value == '=':
                return Node('assign', t, name=node.name, value=self.read_expression(), op=None)
            value = Node('int', op, value=1) if op.value in ('++', '--') else self.read_expression()
            return Node('assign', t, name=node.name, value=Node('binary', op, op=op.value[0], a=node, b=value), op=op.value)
        if node.kind != 'call':
            if node.kind == 'name' and node.name in ('break', 'continue'):
                self.fail(f"the language has no '{node.name}'", 'use the condition of the loop, or return', t)
            self.fail('this line does nothing', 'call a function or give a value to a variable', t)
        return Node('run', t, call=node)

    # ---- expressions
    def read_expression(self, lowest=1):
        a = self.read_unary()
        while self.now.kind == 'sign' and LEVEL.get(self.now.value, 0) >= lowest:
            op = self.step()
            a = Node('binary', op, op=op.value, a=a, b=self.read_expression(LEVEL[op.value] + 1))
        return a

    def read_unary(self):
        if self.sees('-', '!'):
            op = self.step()
            return Node('unary', op, op=op.value, a=self.read_unary())
        node = self.read_value()
        while self.sees('['):
            t = self.step()
            node = Node('item', t, a=node, i=self.read_expression())
            self.expect(']')
        return node

    def read_value(self):
        t = self.now
        if t.kind in ('int', 'float', 'text'):
            self.step()
            return Node(t.kind, t, value=t.value)
        if self.sees('true', 'false'):
            return Node('bool', self.step(), value=t.value == 'true')
        if t.kind == 'name':
            self.step()
            return Node('call', t, name=t.value, args=self.read_list(')', self.read_expression)) if self.sees('(') else Node('name', t, name=t.value)
        if self.accept('('):
            node = self.read_expression()
            self.expect(')')
            return node
        if self.sees('{'):
            return Node('braces', t, items=self.read_list('}', self.read_expression))
        self.fail(f'expected a value but found {self.show()}')


# ---------------------------------------------------------------- words of the language

# name: (gives back, [(type, name)], how many are needed). Print takes anything and is treated apart.
WORDS = {
    'Head': ('Piece', [('Layer', 'layer'), ('int', 'index')], 2),
    'Expert': ('Piece', [('Layer', 'layer'), ('int', 'index')], 2),
    'Shared': ('Piece', [('Layer', 'layer')], 1),
    'Scale': ('void', [('Group', 'pieces'), ('float', 'strength')], 2),
    'Random': ('Control', [('int', 'draws'), ('int', 'attempts')], 1),
    'Prove': ('void', [('Group', 'pieces'), ('Control', 'against'), ('Samples', 'questions'), ('Text', 'target')], 2),
    'Between': ('void', [('Text', 'word'), ('Text', 'other')], 2),
    'Keep': ('void', [('Samples', 'questions'), ('int', 'words')], 1),
    'Region': ('Concept', [('Text', 'name')], 1),
    'Remove': ('void', [('Layer', 'layer'), ('Concept', 'concept'), ('float', 'strength')], 2),
    'Reinforce': ('void', [('Layer', 'layer'), ('Concept', 'concept'), ('float', 'strength')], 2),
    'Route': ('void', [('Layer', 'layer'), ('Concept', 'from'), ('Concept', 'to'), ('float', 'strength')], 3),
    'Remember': ('Memory', [('int', 'places')], 0),
    'Fire': ('void', [('Memory', 'memory')], 1),
    'Write': ('void', [('Memory', 'memory'), ('int', 'bits'), ('int', 'linear')], 1),
    'Along': ('Signal', [('Layer', 'layer'), ('Concept', 'concept')], 2),
    'Push': ('void', [('Layer', 'layer'), ('Concept', 'concept'), ('float', 'strength')], 3),
    'Skip': ('void', [('Layer', 'layer')], 1),
    'EndThinking': ('void', [], 0),
    'EndAnswer': ('void', [], 0),
    'Print': ('void', None, 0),
}
STEADY_WORDS = ('Prove', 'Between', 'Keep', 'Remove', 'Reinforce', 'Route')      # in a circuit, never in a rule
RULE_WORDS = ('Push', 'Skip', 'EndThinking', 'EndAnswer')               # only in a rule
WAKE_WORDS = ('Fire', 'Write')                                          # only in At(WakeUp)
CIRCUIT_WORDS = ('Scale', *WAKE_WORDS, *STEADY_WORDS, *RULE_WORDS)


# ---------------------------------------------------------------- types

NUMBERS = ('int', 'Layer', 'float')
ITEM = {'Samples': 'Text', 'Table': 'Row', 'Row': 'Text'}


def get_result_type(op, a, b):
    """type of `a op b`, or None if there is no such operation"""
    if op == '+' and a in ('Group', 'Piece') and b in ('Group', 'Piece'):
        return 'Group'
    if a == b == 'Limit':
        return 'Limit' if op == '&&' else None
    numbers = a in NUMBERS and b in NUMBERS
    if (a == 'Signal' and b in NUMBERS) or (b == 'Signal' and a in NUMBERS):
        if op in ('+', '-', '*') or op == '/' and a == 'Signal':
            return 'Signal'
        return 'Limit' if op in ('<', '>') else None
    if op in ('&&', '||'):
        return 'bool' if a == b == 'bool' else None
    if op in ('==', '!='):
        return 'bool' if numbers or a == b and a in ('Text', 'bool') else None
    if op in ('<', '<=', '>', '>='):
        return 'bool' if numbers else None
    if numbers:
        if 'float' in (a, b):
            return None if op == '%' else 'float'
        return 'int'
    if op == '+' and 'Text' in (a, b) and all(x == 'Text' or x in NUMBERS for x in (a, b)):
        return 'Text'
    if op in ('+', '-') and a == b == 'Concept' or op in ('*', '/') and a == 'Concept' and b in NUMBERS or op == '*' and a in NUMBERS and b == 'Concept':
        return 'Concept'
    return None


def hint_operation(op, a, b):
    if a == b == 'Limit':
        return 'write one When for each side' if op == '||' else ''
    if a == b == 'Signal':
        return 'a rule looks at one signal at a time: compare each one with a number and join them with &&'
    if 'Signal' in (a, b) and op in ('<=', '>=', '==', '!='):
        return 'a signal is compared with < or >'
    if {a, b} == {'Limit', 'bool'}:
        return 'a comparison with a Signal is decided in each word, so it only joins others of the same kind'
    if 'Concept' in (a, b):
        return 'concepts can be added, subtracted and multiplied or divided by a number'
    if op == '%':
        return '% works on whole numbers'
    if op in ('&&', '||'):
        return 'both sides must be bool'
    return ''


def hint_type(found, wanted):
    """hint for a value of type `found` where `wanted` was expected"""
    if wanted == 'Control':
        return 'write Random(5)'
    if wanted == 'Group':
        return 'write { Expert(3, 7), Head(4, 1) }'
    if wanted == 'Memory':
        return 'write Remember(32)'
    if wanted == 'Concept' and found == 'Text':
        return 'write Region("...")'
    if wanted in ('int', 'Layer') and found == 'float':
        return f'{wanted} is a whole number'
    if wanted == 'float' and found == 'Layer':
        return 'multiply it by 1.0f'
    if wanted == 'Text' and found in NUMBERS:
        return 'write "" + the number'
    if wanted == 'Samples' and found == 'Text':
        return 'write { "..." }'
    return ''


def always_returns(body):
    """does every way through the body pass by a return?"""
    for node in body:
        if node.kind == 'return':
            return True
        if node.kind == 'block' and always_returns(node.body):
            return True
        if node.kind == 'if' and node.other is not None and always_returns(node.then) and always_returns(node.other):
            return True
        if node.kind in ('while', 'for') and (node.condition is None or node.condition.kind == 'bool' and node.condition.value):
            return True                                                 # an endless loop: the only way out is a return
    return False


class Checker:
    """Checks everything before running, also what will never run. A type None means "there was already an error here":
    it does not make another one on top."""

    def __init__(self, program):
        self.program, self.errors = program, []
        self.functions = {}
        self.scopes = [{}]                                              # name -> (type, const)
        self.gives = None

    def note(self, where, message, hint=''):
        self.errors.append(SourceError(where.line, where.column, message, hint))

    def check_all(self):
        for f in self.program['functions']:
            if f.name in WORDS:
                self.note(f, f"'{f.name}' already exists in the language", 'pick another name')
            elif f.name in self.functions:
                self.note(f, f"there is already a function '{f.name}' on line {self.functions[f.name].line}", 'pick another name')
            else:
                self.functions[f.name] = f
        for g in self.program['globals']:
            if g.name in WORDS or g.name in self.functions:
                self.note(g, f"'{g.name}' is already the name of a function", 'pick another name')
            self.check_declare(g)
        for f in self.program['functions']:
            self.check_function(f)
        self.check_circuits()

    def check_circuits(self):
        if not self.program['circuits']:
            self.errors.append(SourceError(1, 1, 'the program has no Circuit', 'write Circuit Name { ... }'))
        seen = {}
        for c in self.program['circuits']:
            if c.name in WORDS or c.name in self.functions or c.name in self.scopes[0]:
                self.note(c, f"'{c.name}' already has another use", 'pick another name')
            elif c.name in seen:
                self.note(c, f"there is already a circuit '{c.name}' on line {seen[c.name]}", 'pick another name')
            seen.setdefault(c.name, c.line)
            self.gives = 'void'
            self.check_inside(c.body)

    def check_function(self, f):
        self.gives = f.gives
        self.scopes.append({})
        for p in f.params:
            self.declare(p, p.name, p.holds, p.const)
        self.check_statements(f.body)
        self.scopes.pop()
        if f.gives != 'void' and not always_returns(f.body):
            self.note(f, f"'{f.name}' can end without giving back a {f.gives}", "add 'return ...;' at the end")

    # ---- names
    def declare(self, where, name, holds, const):
        if name in self.scopes[-1]:
            self.note(where, f"'{name}' already exists here", 'pick another name, or drop the type to change its value')
        else:
            self.scopes[-1][name] = (holds, const)

    def find_variable(self, node):
        for scope in reversed(self.scopes):
            if node.name in scope:
                return scope[node.name]
        if node.name in self.functions or node.name in WORDS:
            self.note(node, f"'{node.name}' is a function", f'call it: {node.name}(...)')
        else:
            near = find_similar(node.name, [n for scope in self.scopes for n in scope])
            self.note(node, f"'{node.name}' does not exist here", f"did you mean '{near}'?" if near else 'declare it first')
        return None, False

    # ---- statements
    def check_statements(self, body):
        for node in body:
            getattr(self, 'check_' + node.kind)(node)

    def check_inside(self, body):
        self.scopes.append({})
        self.check_statements(body)
        self.scopes.pop()

    def check_block(self, node):
        self.check_inside(node.body)

    check_moment = check_block

    def check_rule(self, node):
        if node.condition is not None:
            t = self.get_type(node.condition)
            if t not in (None, 'Limit'):
                self.note(node.condition, f'When expected a comparison with a Signal but found {t}',
                          'compare it, like x > 0.3f' if t == 'Signal' else 'write Signal x = Along(21, concept); and When(x > 0.3f)')
        for name, (_, value) in node.times.items():
            if value is not None:
                self.fit(value, 'int', name)
        self.check_inside(node.body)

    def check_declare(self, node):
        self.fit(node.value, node.holds, f"'{node.name}'", braces=True)
        self.declare(node, node.name, node.holds, node.const)

    def check_assign(self, node):
        holds, const = self.find_variable(node)
        if holds is None:
            return
        if const:
            self.note(node, f"'{node.name}' is const and cannot change", "remove 'const' from its declaration")
        elif node.op in ('++', '--') and holds not in NUMBERS:
            self.note(node, f"'{node.op}' works on numbers, and '{node.name}' is {holds}")
            return
        self.fit(node.value, holds, f"'{node.name}'")

    def check_run(self, node):
        self.check_arguments(node.call)

    def check_return(self, node):
        if self.gives == 'void':
            if node.value:
                self.note(node, 'a void function gives back nothing', "write only 'return;'")
        elif node.value is None:
            self.note(node, f'expected a {self.gives} after return')
        else:
            self.fit(node.value, self.gives, 'return')

    def check_condition(self, condition, word):
        t = self.get_type(condition)
        if t not in (None, 'bool'):
            self.note(condition, f"'{word}' expected a bool but found {t}", 'compare it, like x > 0' if t in NUMBERS else
                      'it is decided in each word of the answer: write When(...) { ... }' if t == 'Limit' else '')

    def check_if(self, node):
        self.check_condition(node.condition, 'if')
        self.check_inside(node.then)
        self.check_inside(node.other or [])

    def check_while(self, node):
        self.check_condition(node.condition, 'while')
        self.check_inside(node.body)

    def check_for(self, node):
        self.scopes.append({})
        if node.first:
            self.check_statements([node.first])
        if node.condition:
            self.check_condition(node.condition, 'for')
        if node.after:
            self.check_statements([node.after])
        self.check_inside(node.body)
        self.scopes.pop()

    def check_each(self, node):
        t = self.get_type(node.items)
        if t not in (None, 'Samples', 'Table'):
            self.note(node.items, f"'for' can only walk through Samples or a Table, not {t}")
        elif t and node.variable.holds != ITEM[t]:
            self.note(node.variable, f'each item of a {t} is a {ITEM[t]}, not {node.variable.holds}', f'write {ITEM[t]} {node.variable.name}')
        self.scopes.append({node.variable.name: (node.variable.holds, node.variable.const)})
        self.check_inside(node.body)
        self.scopes.pop()

    # ---- expressions
    def fit(self, node, wanted, where, braces=False, follows=False):
        """checks that the expression goes where `wanted` is expected and notes the conversion. braces: { ... } may come here;
        follows: so may a Signal, for a strength that follows it"""
        if node.kind == 'braces' and braces:
            self.check_braces(node, wanted)
            return
        t = self.get_type(node)
        if where == "'questions' of Prove" and t == 'Text':
            return
        if t is None or t == wanted or {t, wanted} == {'int', 'Layer'} or follows and t == 'Signal':
            return
        if (t, wanted) == ('int', 'float'):
            node.widen = True
            return
        if (t, wanted) == ('Piece', 'Group'):
            node.single = True
            return
        self.note(node, f'{where} expected {wanted} but found {t}', hint_type(t, wanted))

    def check_braces(self, node, wanted):
        node.type = wanted
        if wanted == 'Group':                                           # { } is an empty group, to be filled in a loop
            for x in node.items:
                self.fit(x, 'Piece', wanted)
        elif wanted == 'Samples':
            if not node.items:
                self.note(node, 'Samples needs at least one text')
            for x in node.items:
                self.fit(x, 'Text', wanted)
        elif wanted == 'Table':
            self.check_rows(node)
        else:
            self.note(node, f'{wanted} cannot be written with {{ }}', '{ } makes a Group, Samples or a Table')

    def check_rows(self, node):
        if not node.items:
            self.note(node, 'a Table needs at least one row')
        width = None
        for x in node.items:
            if x.kind != 'braces':
                self.note(x, 'each row of a Table goes inside { }', 'write { { "a", "b" }, { "c", "d" } }')
                continue
            x.type = 'Row'
            width = len(x.items) if width is None else width
            if not x.items:
                self.note(x, 'this row is empty')
            elif len(x.items) != width:
                self.note(x, f'this row has {len(x.items)} texts and the first one has {width}', 'all rows have the same size')
            for y in x.items:
                self.fit(y, 'Text', 'Table')

    def get_type(self, node):
        node.type = getattr(self, 'type_' + node.kind)(node)
        return node.type

    def type_int(self, node):
        return 'int'

    def type_float(self, node):
        return 'float'

    def type_bool(self, node):
        return 'bool'

    def type_text(self, node):
        return 'Text'

    def type_name(self, node):
        return self.find_variable(node)[0]

    def type_braces(self, node):
        self.note(node, '{ } only works in a declaration or as a value of a call', 'declare a variable with it first')

    def type_unary(self, node):
        t = self.get_type(node.a)
        if t is None:
            return None
        if node.op == '!' and t == 'bool' or node.op == '-' and t in ('float', 'Concept', 'Signal'):
            return t
        if node.op == '-' and t in NUMBERS:
            return 'int'
        if t == 'Limit':
            self.note(node, f"'{node.op}' does not work on a comparison with a Signal", 'turn it around: < in the place of >' if node.op == '!' else '')
            return None
        self.note(node, f"'{node.op}' does not work on {t}")

    def type_item(self, node):
        t, i = self.get_type(node.a), self.get_type(node.i)
        if i not in (None, 'int', 'Layer'):
            self.note(node.i, f'the position inside [ ] expected int but found {i}')
        if t is None or t in ITEM:
            return ITEM.get(t)
        self.note(node, f'[ ] does not work on {t}', 'it works on Row, Samples and Table')

    def type_binary(self, node):
        a, b = self.get_type(node.a), self.get_type(node.b)
        if a is None or b is None:
            return None
        t = get_result_type(node.op, a, b)
        if t is None:
            self.note(node, f"'{node.op}' does not work between {a} and {b}", hint_operation(node.op, a, b))
        return t

    def type_call(self, node):
        t = self.check_arguments(node)
        if t == 'void':
            self.note(node, f"'{node.name}' gives back nothing, so it cannot be used as a value")
            return None
        return t

    def check_arguments(self, node):
        """checks the name, the count and the types of a call; gives the type of its result"""
        if node.name == 'Print':
            for a in node.args:
                self.get_type(a)
            return 'void'
        if node.name in WORDS:
            gives, params, needed = WORDS[node.name]
        elif node.name in self.functions:
            f = self.functions[node.name]
            gives, params, needed = f.gives, [(p.holds, p.name) for p in f.params], len(f.params)
        else:
            near = find_similar(node.name, list(WORDS) + list(self.functions))
            self.note(node, f"there is no function called '{node.name}'", f"did you mean '{near}'?" if near else '')
            for a in node.args:
                if a.kind != 'braces':
                    self.get_type(a)
            return None
        if not needed <= len(node.args) <= len(params):
            count = f'{needed}' if needed == len(params) else '2, 3 or 4' if node.name == 'Prove' else f'{needed} or {len(params)}'
            self.note(node, f"'{node.name}' takes {count} value{'' if count == '1' else 's'} but got {len(node.args)}",
                      f'{node.name}({", ".join(f"{t} {n}" for t, n in params)})')
        for a, (t, n) in zip(node.args, params):
            self.fit(a, t, f"'{n}' of {node.name}", braces=True, follows=n == 'strength' and node.name in ('Scale', 'Push'))
        return gives


# ---------------------------------------------------------------- values

def write_piece(p):
    return f'Shared({p.layer})' if p.kind == 'shared' else f'{p.kind.capitalize()}({p.layer}, {p.index})'


def add_concepts(a, b, times=1.0):
    """a + times * b, two concepts {region: weight}; what comes to zero leaves"""
    out = dict(a)
    for region, weight in b.items():
        out[region] = out.get(region, 0.0) + times * weight
    return {region: weight for region, weight in out.items() if abs(weight) > 1e-12}


def write_concept(concept):
    out = ''
    for region, weight in concept.items():
        out += (' - ' if weight < 0 else ' + ') if out else '-' if weight < 0 else ''
        out += f'{abs(weight):g}*{region}'
    return out or '0'


def write_signal(signal):
    return f'Along({signal[0]}, {write_concept(dict(signal[1]))})'


def write_value(v, t):
    """a value of type t as text, for Print and to join texts"""
    if t == 'Text':
        return v
    if t == 'bool':
        return 'true' if v else 'false'
    if t == 'Table':
        return '{ ' + ', '.join(write_value(x, 'Row') for x in v) + ' }'
    if t in ('Samples', 'Row'):
        return '{ ' + ', '.join(f'"{x}"' for x in v) + ' }'
    if t == 'Piece':
        return write_piece(v)
    if t == 'Group':
        return '{ ' + ', '.join(map(write_piece, v)) + ' }'
    if t == 'Concept':
        return write_concept(v)
    if t == 'Signal':
        return f'{v.base:g} + {v.gain:g} * {write_signal(v.signal)}'
    if t == 'Limit':
        return ' && '.join(f"{write_signal(x.signal)} {'>' if x.above else '<'} {x.value:g}" for x in v)
    if t == 'Memory':
        return f'Remember({v})'
    return f'Random({v})' if t == 'Control' else repr(v)


COMPARE = {'==': lambda a, b: a == b, '!=': lambda a, b: a != b, '<': lambda a, b: a < b, '<=': lambda a, b: a <= b,
           '>': lambda a, b: a > b, '>=': lambda a, b: a >= b}


# ---------------------------------------------------------------- running

class Memory(int):
    """Equal slot counts can belong to different Remember calls."""


class Runner:
    """Runs a checked program and puts the plan together. A statement gives None, or (value,) when it passed by a return.
    Values: Samples, Row, Table and Group are tuples, Control is the number of draws, Concept is {region: weight}, Signal is a Line
    and Limit is a tuple of them. regions: the names that exist, or None if they are not known."""

    def __init__(self, program, regions=None):
        self.program, self.regions = program, regions
        self.functions = {f.name: f for f in program['functions']}
        self.globals = {}
        self.memories = []
        self.scopes = [self.globals]
        self.steps = self.depth = 0
        self.circuit, self.moment, self.rule = None, None, None         # moment: LastWord, Always or WakeUp
        self.plan = {'circuits': [], 'prints': []}

    @staticmethod
    def fail(where, message, hint=''):
        raise SourceError(where.line, where.column, message, hint)

    def run(self):
        for g in self.program['globals']:
            self.run_declare(g)
        for c in self.program['circuits']:
            self.run_circuit(c)
        for c in self.plan['circuits']:
            if c['memory'] and len(self.plan['circuits']) > 1:
                raise SourceError(c['line'], 1, f"'{c['name']}' is a memory and has to be the only circuit of its program", 'the others go in and out by themselves, from another file')
        for memory, where in self.memories:
            if not any(c.get('memory') is memory for c in self.plan['circuits']):
                self.warn(where, f'Remember({memory}) is never used by Fire or Write')
        return self.plan

    def run_circuit(self, node):
        self.circuit = {'changes': {}, 'always': {}, 'distortions': [], 'rules': [], 'proofs': [], 'between': None, 'keep': [], 'memory': None}
        self.scopes = [self.globals, {}]
        self.run_statements(node.body)
        changes, always, rules, under = self.circuit['changes'], self.circuit['always'], self.circuit['rules'], {}
        memory = self.circuit['memory']
        if memory and any(self.circuit[k] for k in ('changes', 'always', 'distortions', 'rules', 'proofs', 'between', 'keep')):
            self.fail(memory[1], 'a circuit that fires a memory has nothing else', 'the memory goes out after it fires; write the rest in another program')
        if not (memory or changes or always or rules or self.circuit['distortions']):
            self.fail(node, f"the circuit '{node.name}' changes nothing", 'write At(LastWord) { Scale(..., 0.0f); }')
        for proof in self.circuit['proofs']:
            for p in proof['pieces']:
                if p in always:
                    self.fail(proof['node'], f'{write_piece(p)} is changed At(Always) and a proof is only of the last word', 'use Keep to see what else it changes')
                if p not in changes and any(p in rule['scales'] for rule in rules):
                    self.fail(proof['node'], 'a proof is only of what changes At(LastWord)', 'use Keep to see what else a rule changes')
                if p not in changes:
                    self.fail(proof['node'], f'{write_piece(p)} is proved here but the circuit does not change it')
                if p in under:
                    self.fail(proof['node'], f'{write_piece(p)} already has a proof on line {under[p]}', 'one proof for each piece')
                under[p] = proof['node'].line
        for p, (_, where) in changes.items():
            if p not in under:
                self.fail(where, f'{write_piece(p)} is changed but never proved', 'add Prove(..., Random(5))')
        for rule in rules:
            for p, (_, where) in rule['scales'].items():
                if p in always:
                    self.fail(where, f'{write_piece(p)} is also changed At(Always), and the two strengths would multiply')
                if p in changes:
                    self.fail(where, f'{write_piece(p)} is also changed At(LastWord), and its proof would not count this rule', 'use one of the two')
        for proof in self.circuit['proofs'][1:]:
            if bool(proof['questions']) != bool(self.circuit['proofs'][0]['questions']):
                self.fail(proof['node'], 'either all the proofs of a circuit have questions or none has')
        for proof in self.circuit['proofs']:
            for q, _, where in self.circuit['keep']:
                if q in proof['questions']:
                    self.fail(where, f"'{q}' is also a question of the proof on line {proof['node'].line}", 'keep the answers of other questions')
        if (always or rules or self.circuit['distortions']) and not self.circuit['keep']:
            self.fail(node, f"the circuit '{node.name}' acts beyond the last word and has no Keep", 'add Keep with an unrelated question')
        self.plan['circuits'].append({
            'name': node.name, 'line': node.line, 'between': self.circuit['between'], 'keep': [k[:2] for k in self.circuit['keep']],
            'always': [(p, strength) for p, (strength, _) in always.items()], 'distortions': self.circuit['distortions'], 'rules': rules, 'memory': memory and memory[0], 'write': memory and memory[2],
            'proofs': [{'name': f['name'], 'draws': f['draws'], 'questions': f['questions'], **({'target': f['target'], 'line': f['node'].line} if f['target'] is not None else {}), 'actions': [(p, changes[p][0]) for p in f['pieces']]}
                       for f in self.circuit['proofs']]})
        self.circuit = None

    def count_step(self, where):
        self.steps += 1
        if self.steps > MAX_STEPS:
            self.fail(where, f'the program ran more than {MAX_STEPS} steps', 'is there a loop that never ends?')

    def call(self, f, values, where):
        self.count_step(where)
        if self.depth > MAX_DEPTH:
            self.fail(where, f"'{f.name}' was called more than {MAX_DEPTH} levels deep", 'is there a function that never stops calling itself?')
        before, self.scopes = self.scopes, [self.globals, {p.name: v for p, v in zip(f.params, values)}]
        self.depth += 1
        r = self.run_statements(f.body)
        self.depth -= 1
        self.scopes = before
        return r[0] if r else None

    # ---- statements
    def run_statements(self, body):
        for node in body:
            r = getattr(self, 'run_' + node.kind)(node)
            if r:
                return r
        return None

    def run_inside(self, body):
        self.scopes.append({})
        r = self.run_statements(body)
        self.scopes.pop()
        return r

    def run_block(self, node):
        return self.run_inside(node.body)

    def run_moment(self, node):
        if not self.circuit:
            self.fail(node, 'At only works inside a Circuit')
        if self.rule:
            self.fail(node, f"At cannot be inside {self.rule['word']}")
        if self.moment:
            self.fail(node, 'this At is already inside another one')
        self.moment = node.when
        r = self.run_inside(node.body)
        self.moment = None
        return r

    def run_rule(self, node):
        word = 'At(FirstWord)' if node.condition is None else 'When'
        if not self.circuit:
            self.fail(node, f'{word} only works inside a Circuit', 'write Circuit Name { ... }')
        if self.moment or self.rule:
            self.fail(node, f'{word} cannot be inside another moment', 'join the conditions with &&' if self.rule and node.condition is not None else '')
        when = () if node.condition is None else self.join_limits(node, self.get(node.condition))
        self.rule = rule = {**self.read_times(node), 'word': word, 'line': node.line, 'when': when, 'scales': {}, 'pushes': [], 'skips': [], 'stop': None}
        r = self.run_inside(node.body)
        self.rule = None
        if not (rule['scales'] or rule['pushes'] or rule['skips'] or rule['stop']):
            self.fail(node, f'this {word} changes nothing', 'write Scale, Push, Skip, EndThinking or EndAnswer inside it')
        self.warn_late(node, rule)
        self.circuit['rules'].append(rule)
        return r

    def warn(self, node, text):
        self.plan.setdefault('warnings', []).append((node.line, text))

    def warn_late(self, node, rule):
        """a rule is decided after the last layer it reads; that one and the ones before it are already done in this word"""
        read = max([x.signal[0] for x in rule['when']] + [x.signal[0] for x in list_strengths(rule) if x.signal], default=-1)
        late = sorted({layer for layer in [p.layer for p in rule['scales']] + [p[0] for p in rule['pushes']] + rule['skips'] if layer <= read})
        if rule['once'] and late:
            self.warn(node, f"this rule is decided after layer {read}, so {'layer' if len(late) == 1 else 'layers'} {', '.join(map(str, late))} only {'changes' if len(late) == 1 else 'change'} in the next word")

    def read_times(self, node):
        times, got = node.times, {}
        for name, (where, value) in times.items():
            if value is None:
                continue
            got[name] = n = self.get(value)
            least = 0 if name == 'Wait' else 1
            if not least <= n <= MAX_RULE_WORDS:
                self.fail(where, f'{name} takes from {least} to {MAX_RULE_WORDS} words, not {n}')
        for name in ('Last', 'Fade'):
            if name in times and 'ToTheEnd' in times:
                self.fail(times['ToTheEnd'][0], f'ToTheEnd and {name} do not go together')
        if 'Once' in times and node.condition is None:
            self.fail(times['Once'][0], 'At(FirstWord) already happens only once')
        to_the_end = 'ToTheEnd' in times or node.condition is None and not got.keys() & {'Last', 'Fade'}
        return {'wait': got.get('Wait', 0), 'last': 0 if to_the_end else got.get('Last', 1), 'fade': got.get('Fade', 0), 'once': 'Once' in times}

    def join_limits(self, node, limits):
        """a signal goes from -1 to 1: refuses what never happens and what always does"""
        for signal in dict.fromkeys(x.signal for x in limits):
            low = max([x.value for x in limits if x.signal == signal and x.above], default=-math.inf)
            high = min([x.value for x in limits if x.signal == signal and not x.above], default=math.inf)
            if low >= 1 or high <= -1 or low >= high:
                self.fail(node.condition, 'this never happens', f'{write_signal(signal)} goes from -1 to 1')
            if low < -1 and high > 1:
                self.fail(node.condition, 'this always happens', 'At(FirstWord) { ... } is from the first word to the end')
        return limits

    def run_declare(self, node):
        self.scopes[-1][node.name] = self.get(node.value)

    def run_assign(self, node):
        v = self.get(node.value)
        self.find_scope(node)[node.name] = v

    def find_scope(self, node):
        for scope in reversed(self.scopes):
            if node.name in scope:
                return scope
        self.fail(node, f"'{node.name}' is used before it gets its first value", 'move its declaration up')

    def run_run(self, node):
        self.get_call(node.call)

    def run_return(self, node):
        return (self.get(node.value) if node.value else None,)

    def run_if(self, node):
        return self.run_inside(node.then if self.get(node.condition) else node.other or [])

    def run_while(self, node):
        while self.get(node.condition):
            self.count_step(node)
            r = self.run_inside(node.body)
            if r:
                return r
        return None

    def run_for(self, node):
        self.scopes.append({})
        r = None
        if node.first:
            self.run_statements([node.first])
        while not r and (node.condition is None or self.get(node.condition)):
            self.count_step(node)
            r = self.run_inside(node.body)
            if node.after and not r:
                self.run_statements([node.after])
        self.scopes.pop()
        return r

    def run_each(self, node):
        for item in self.get(node.items):
            self.count_step(node)
            self.scopes.append({node.variable.name: item})
            r = self.run_inside(node.body)
            self.scopes.pop()
            if r:
                return r
        return None

    # ---- expressions
    def get(self, node):
        v = getattr(self, 'get_' + node.kind)(node)
        return float(v) if node.widen else (v,) if node.single else v

    def get_literal(self, node):
        return node.value

    get_int = get_float = get_bool = get_text = get_literal

    def get_name(self, node):
        return self.find_scope(node)[node.name]

    def get_braces(self, node):
        items = tuple(self.get(x) for x in node.items)
        if node.type == 'Samples':
            for x, v in zip(node.items, items):
                if not v.strip():
                    self.fail(x, 'a text of Samples cannot be empty')
        return self.refuse_repeats(node, items) if node.type == 'Group' else items

    def refuse_repeats(self, node, pieces):
        for i, p in enumerate(pieces):
            if p in pieces[:i]:
                self.fail(node, f'{write_piece(p)} is twice in this Group')
        return pieces

    def get_unary(self, node):
        a = self.get(node.a)
        if node.type == 'Concept':
            return add_concepts({}, a, -1.0)
        if node.type == 'Signal':
            return Line(-a.base, -a.gain, a.signal)
        return not a if node.op == '!' else -a

    def get_item(self, node):
        items, i = self.get(node.a), self.get(node.i)
        if not 0 <= i < len(items):
            self.fail(node.i, f'position {i} does not exist in this {node.a.type}', f'it goes from 0 to {len(items) - 1}')
        return items[i]

    def get_binary(self, node):
        op = node.op
        a = self.get(node.a)
        if node.type == 'Limit':
            return a + self.get(node.b) if op == '&&' else self.make_limit(node, a, self.get(node.b))
        if op in ('&&', '||'):
            return self.get(node.b) if a == (op == '&&') else a
        b = self.get(node.b)
        if node.type == 'Group':
            a, b = ((v,) if isinstance(v, Piece) else v for v in (a, b))
            return self.refuse_repeats(node, a + b)
        if op in COMPARE:
            return COMPARE[op](a, b)
        if op in ('/', '%') and b == 0:
            self.fail(node, 'division by zero')
        if node.type == 'Text':
            s = write_value(a, node.a.type) + write_value(b, node.b.type)
            if len(s) > MAX_TEXT:
                self.fail(node, f'this text grew past {MAX_TEXT} letters')
            return s
        if node.type == 'Concept':
            return self.mix_concepts(node, a, b)
        if node.type == 'Signal':
            return self.move_signal(node, a, b)
        return self.refuse_too_big(node, self.calculate(op, a, b, node.type))

    def mix_concepts(self, node, a, b):
        if node.op in ('+', '-'):
            made = add_concepts(a, b, 1.0 if node.op == '+' else -1.0)
        elif node.op == '/':
            made = add_concepts({}, {region: weight / b for region, weight in a.items()})
        else:
            made = add_concepts({}, a, b) if isinstance(a, dict) else add_concepts({}, b, a)
        for weight in made.values():
            self.refuse_too_big(node, weight)
        return made

    def move_signal(self, node, a, b):
        """a Signal and a number"""
        if node.op == '/':
            made = Line(a.base / b, a.gain / b, a.signal)
        elif node.op == '*':
            line, number = (a, b) if isinstance(a, Line) else (b, a)
            made = Line(line.base * number, line.gain * number, line.signal)
        elif isinstance(a, Line):
            made = a._replace(base=a.base + b if node.op == '+' else a.base - b)
        else:
            made = b._replace(base=a + b.base) if node.op == '+' else Line(a - b.base, -b.gain, b.signal)
        self.refuse_too_big(node, float(made.base)), self.refuse_too_big(node, float(made.gain))
        return made

    def make_limit(self, node, a, b):
        """a comparison, turned into the signal alone against one number"""
        line, number, above = (a, b, node.op == '>') if isinstance(a, Line) else (b, a, node.op == '<')
        if line.gain == 0:
            self.fail(node, 'nothing is left of the signal here')
        return Limit(line.signal, above == (line.gain > 0), self.keep_single(node, (number - line.base) / line.gain)),

    def keep_single(self, node, value, what='number'):
        """as the engine keeps it, in 32 bits"""
        try:
            return struct.unpack('f', struct.pack('f', value))[0]
        except OverflowError:
            self.fail(node, f'this {what} is too big')

    @staticmethod
    def calculate(op, a, b, t):
        if op == '+':
            return a + b
        if op == '-':
            return a - b
        if op == '*':
            return a * b
        if op == '/' and t == 'float':
            return a / b
        q = abs(a) // abs(b) * (1 if (a < 0) == (b < 0) else -1)        # as in C: cuts towards zero
        return q if op == '/' else a - q * b

    def refuse_too_big(self, node, v):
        if abs(v) >= 2 ** 63 if isinstance(v, int) else not math.isfinite(v):
            self.fail(node, 'this number got too big')
        return v

    def get_call(self, node):
        if not self.circuit and node.name in CIRCUIT_WORDS:
            self.fail(node, f"'{node.name}' only works inside a Circuit", 'write Circuit Name { ... }')
        if self.rule and node.name in STEADY_WORDS:
            self.fail(node, f"{node.name} goes outside {self.rule['word']}")
        if self.moment == 'WakeUp' and node.name in WORDS and WORDS[node.name][0] == 'void' and node.name not in (*WAKE_WORDS, 'Print'):
            self.fail(node, f'{node.name} cannot be inside At(WakeUp)', 'only Fire or Write: the circuit goes out before the first answer')
        if not self.rule and node.name in RULE_WORDS:
            self.fail(node, f'{node.name} only works inside When or At(FirstWord)', f'write At(FirstWord) {{ {node.name}(...); }}')
        values = [self.get(a) for a in node.args]
        if node.name in WORDS:
            return getattr(self, 'do_' + node.name)(node, *values)
        return self.call(self.functions[node.name], values, node)

    # ---- words of the language
    def do_Print(self, node, *values):
        self.plan['prints'].append((node.line, ' '.join(write_value(v, a.type) for v, a in zip(values, node.args))))

    def make_piece(self, node, layer, index=0):
        piece = Piece(node.name.lower(), layer, index)
        if layer < 0 or index < 0:
            self.fail(node, f'{write_piece(piece)} does not exist', 'layers and pieces start at 0')
        return piece

    do_Head = do_Expert = do_Shared = make_piece

    def do_Random(self, node, draws, attempts=None):
        if not MIN_DRAWS <= draws <= MAX_DRAWS:
            self.fail(node, f'Random takes from {MIN_DRAWS} to {MAX_DRAWS} draws, not {draws}', 'more draws, less room for luck: 1 in draws + 1')
        if attempts is None:
            return draws  # preserve old circuit files, including Random(5)
        if not 1 <= attempts <= (MAX_DRAWS + 1) // 20:
            self.fail(node.args[1], f'Random takes from 1 to {(MAX_DRAWS + 1) // 20} attempts, not {attempts}')
        return max(draws, 20 * attempts - 1)

    def do_Scale(self, node, pieces, strength):
        if not self.moment and not self.rule:
            self.fail(node, 'Scale needs a moment', 'write At(LastWord) { Scale(...); }')
        if not pieces:
            self.fail(node.args[0], 'this Group is empty')
        if isinstance(strength, Line) and not self.rule:
            self.fail(node.args[1], 'a strength that follows a Signal needs When or At(FirstWord)', 'write At(FirstWord) { Scale(...); }')
        line = self.read_strength(node.args[1], strength)
        if line.base == 1 and not line.gain:
            self.fail(node.args[1], 'strength 1 leaves the pieces as they are', '0 turns them off, 2 doubles them')
        places = (self.rule['scales'],) if self.rule else (self.circuit['changes'], self.circuit['always'])
        for p in pieces:
            for place in places:
                if p in place:
                    self.fail(node, f'{write_piece(p)} was already changed on line {place[p][1].line}')
            places[self.moment == 'Always'][p] = line if self.rule else line.base, node

    def read_strength(self, node, strength):
        line = strength if isinstance(strength, Line) else Line(strength, 0.0, None)
        gain = self.keep_single(node, line.gain, 'strength')
        return Line(self.keep_single(node, line.base, 'strength'), gain, line.signal if gain else None)

    # ---- directions
    def do_Region(self, node, name):
        name = name.strip()
        if not name:
            self.fail(node.args[0], 'the name of a Region cannot be empty')
        if self.regions is not None and name not in self.regions:
            near = find_similar(name, self.regions)
            self.fail(node.args[0], f'there is no region "{name}"', f'did you mean "{near}"?' if near else 'measured: ' + ', '.join(self.regions[:12]) if self.regions else 'the folder has no .npy or .npz')
        return {name: 1.0}

    def read_direction(self, node, layer, concept):
        if layer < 0:
            self.fail(node.args[0], f'layer {layer} does not exist', 'layers start at 0')
        if not concept:
            self.fail(node.args[1], 'this concept is empty: everything in it cancelled out')
        return tuple(concept.items())

    def distort(self, node, layer, concept, strength, side):
        if self.moment:
            self.fail(node, f'{node.name} goes outside At', 'it changes the weights, in every word while the circuit is in')
        direction = self.read_direction(node, layer, concept)
        strength = self.keep_single(node, strength, 'strength')
        if not 0 < strength <= MAX_DISTORTION:
            self.fail(node.args[2], f'strength {strength:g} is out of range', f'it goes from above 0 to {MAX_DISTORTION}; {node.name} already sets the side')
        if node.name != 'Route':
            for other in self.circuit['distortions']:
                if other['layer'] == layer and 'to' not in other and same_line(dict(other['concept']), concept):
                    self.fail(node, f"layer {layer} already changes this concept on line {other['line']}")
        self.circuit['distortions'].append({'layer': layer, 'concept': direction, 'strength': side * strength, 'line': node.line})

    def do_Remove(self, node, layer, concept, strength=1.0):
        self.distort(node, layer, concept, strength, 1)

    def do_Reinforce(self, node, layer, concept, strength=1.0):
        self.distort(node, layer, concept, strength, -1)

    def do_Route(self, node, layer, start, to, strength=1.0):
        """what the layer writes along `start` also goes out along `to`"""
        if not to:
            self.fail(node.args[2], 'this concept is empty: everything in it cancelled out')
        if start == to:
            self.fail(node.args[2], 'a route needs two different concepts', 'to make one stronger, write Reinforce')
        if not 0 < strength <= MAX_DISTORTION:
            self.fail(node.args[3], f'strength {strength:g} is out of range', f'it goes from above 0 to {MAX_DISTORTION}; for the opposite side, route to -1.0f * the concept')
        for other in reversed(self.circuit['distortions']):
            if other['layer'] != layer:
                continue
            if 'to' in other:
                if dict(other['to']).keys() & start.keys():  # this Route may have put something there again
                    break
                continue
            if other['strength'] == 1 and same_line(dict(other['concept']), start):
                self.fail(node, f"line {other['line']} already took this concept out of layer {layer}: nothing is left to carry")
        self.distort(node, layer, start, strength, 1)
        self.circuit['distortions'][-1]['to'] = tuple(to.items())

    def do_Remember(self, node, places=32):
        if not MIN_PLACES <= places <= MAX_PLACES:
            self.fail(node, f'Remember takes from {MIN_PLACES} to {MAX_PLACES} places, not {places}', 'they are what is left in the context after it fires')
        memory = Memory(places)
        self.memories.append((memory, node))
        return memory

    def do_Fire(self, node, memory):
        if self.moment != 'WakeUp':
            self.fail(node, 'Fire only works inside At(WakeUp)', 'write At(WakeUp) { Fire(...); }')
        if self.circuit['memory']:
            self.fail(node, f"this circuit already fires a memory on line {self.circuit['memory'][1].line}")
        self.circuit['memory'] = memory, node, None

    def do_Write(self, node, memory, bits=16, linear=32):
        if self.moment != 'WakeUp':
            self.fail(node, 'Write only works inside At(WakeUp)', 'write At(WakeUp) { Write(...); }')
        if self.circuit['memory']:
            self.fail(node, f"this circuit already wakes a memory on line {self.circuit['memory'][1].line}")
        for name, value in (('the attention', bits), ('the linear memories', linear)):
            if value not in MEMORY_BITS:
                self.fail(node, f'Write keeps {name} in 16 or 32 bits, not {value}', 'Write(memory, 16, 32): the attention, then the linear memories')
        self.circuit['memory'] = memory, node, (bits, linear)

    def do_Along(self, node, layer, concept):
        return Line(0.0, 1.0, (layer, self.read_direction(node, layer, concept)))

    # ---- only in rules
    def do_Push(self, node, layer, concept, strength):
        direction = self.read_direction(node, layer, concept)
        line = self.read_strength(node.args[2], strength)
        if not line.base and not line.gain:
            self.fail(node.args[2], 'strength 0 pushes nothing')
        if abs(line.base) + abs(line.gain) > MAX_DISTORTION:
            self.fail(node.args[2], f'this push reaches strength {abs(line.base) + abs(line.gain):g}, out of range', f'it goes up to {MAX_DISTORTION}')
        self.rule['pushes'].append((layer, direction, line))

    def do_Skip(self, node, layer):
        if layer < 0:
            self.fail(node.args[0], f'layer {layer} does not exist', 'layers start at 0')
        if layer in self.rule['skips']:
            self.fail(node, f'layer {layer} is already skipped here')
        self.rule['skips'].append(layer)

    def stop_writing(self, node, what):
        if self.rule['stop']:
            self.fail(node, f"this {self.rule['word']} already has a stop")
        self.rule['stop'] = what

    def do_EndThinking(self, node):
        self.stop_writing(node, 'thinking')

    def do_EndAnswer(self, node):
        self.stop_writing(node, 'answer')

    # ---- proofs
    def do_Prove(self, node, pieces, draws, questions=(), target=None):
        if self.moment:
            self.fail(node, 'Prove goes outside At')
        if not pieces:
            self.fail(node.args[0], 'this Group is empty')
        if isinstance(questions, str):
            if target is not None:
                self.fail(node.args[2], 'give the questions as Samples before the target')
            target, questions = questions, ()
        elif len(node.args) > 2:
            self.refuse_same(node.args[2], questions)
            if len(questions) < MIN_QUESTIONS:
                self.fail(node.args[2], f'a proof over questions needs at least {MIN_QUESTIONS}, not {len(questions)}', 'with one text only, leave them out')
        name = node.args[0].name if node.args[0].kind == 'name' else 'group'
        self.circuit['proofs'].append({'name': name, 'draws': draws, 'pieces': pieces, 'questions': questions, 'target': target, 'node': node})

    def do_Between(self, node, word, other):
        if self.moment:
            self.fail(node, 'Between goes outside At')
        if self.circuit['between']:
            self.fail(node, f"this circuit already has a Between on line {self.circuit['between'][2]}")
        if not word or not other or word == other:
            self.fail(node, 'Between takes two different words')
        self.circuit['between'] = word, other, node.line

    def do_Keep(self, node, questions, words=24):
        if self.moment:
            self.fail(node, 'Keep goes outside At')
        if not 1 <= words <= MAX_KEPT_WORDS:
            self.fail(node.args[1], f'Keep compares from 1 to {MAX_KEPT_WORDS} words, not {words}')
        self.refuse_same(node.args[0], questions + tuple(k[0] for k in self.circuit['keep']))
        self.circuit['keep'] += [(q, words, node) for q in questions]

    def refuse_same(self, node, questions):
        for i, q in enumerate(questions):
            if q in questions[:i]:
                self.fail(node, f"'{q}' is twice in these questions")


# ---------------------------------------------------------------- entry

def read_and_check(source):
    """(tree or None, errors in the order of the lines), without running anything"""
    source = source.lstrip('\ufeff').replace('\r\n', '\n').replace('\r', '\n')
    tokens, errors = split_source(source)
    program = None
    if not errors:
        reader = Reader(tokens)
        program, errors = reader.read_program(), reader.errors
        if not reader.broken:
            checker = Checker(program)
            checker.check_all()
            errors = errors + checker.errors
    return program, sorted(errors, key=lambda e: (e.line, e.column))


def check_program(source, regions=None):
    """(plan or None, [SourceError]), for a screen that shows all the errors. regions: the names that Region may take, or None"""
    if sys.getrecursionlimit() < 20_000:                                # 200 calls of the language take thousands of Python
        sys.setrecursionlimit(20_000)
    try:
        program, errors = read_and_check(source)
        return (None, errors[:MAX_ERRORS]) if errors else (Runner(program, regions).run(), [])
    except SourceError as e:
        return None, [e]
    except RecursionError:
        return None, [SourceError(1, 1, 'the program is nested too deep', 'split it into smaller parts')]


def compile_program(source, regions=None):
    """program -> plan. Raises SourceError, the first error.
    {'circuits': [{'name', 'line', 'between': (word, other, line) or None, 'keep': [(question, words)],
                   'always': [(Piece, strength)],
                   'distortions': [{'layer', 'concept': ((region, weight), ...), 'strength', 'line', and 'to' in a Route}],
                   'memory': places or None, 'write': (bits of the attention, bits of the linear memories) or None,
                   'proofs': [{'name', 'draws', 'questions', optional 'target' and 'line', 'actions': [(Piece, strength)]}],
                   'rules': [{'word', 'line', 'when': (Limit, ...), 'wait', 'last', 'fade', 'once',
                              'scales': {Piece: (Line, node)}, 'pushes': [(layer, concept, Line)], 'skips': [layer], 'stop'}]}],
     'prints': [(line, text)], optional 'warnings': [(line, text)]}"""
    plan, errors = check_program(source, regions)
    if errors:
        raise errors[0]
    return plan


def list_strengths(rule):
    return [x for x, _ in rule['scales'].values()] + [x for *_, x in rule['pushes']]


def needs_words(plan):
    """does the compiled file depend on the vocabulary of a model?"""
    return any(c['between'] or c['keep'] or any(p['questions'] or 'target' in p for p in c['proofs']) or any(r['stop'] for r in c['rules']) for c in plan['circuits'])


def needs_directions(plan):
    """does the program use directions measured in a model?"""
    return any(c['distortions'] or any(r['when'] or r['pushes'] or any(x.signal for x in list_strengths(r)) for r in c['rules']) for c in plan['circuits'])


def write_target(p):
    return f"{p.kind} {p.layer}{'' if p.kind == 'shared' else f' {p.index}'}"


def write_direction(directions, layer, concept, line):
    try:
        return write_bits(directions.mix(dict(concept), layer))
    except ValueError as e:
        raise SourceError(line, 1, str(e))


def same_line(a, b):
    """do two concepts, {name: weight}, always give the same direction, or one and its opposite?"""
    if a.keys() != b.keys() or not a:
        return False
    name = max(a, key=lambda n: abs(a[n]))
    return all(math.isclose(a[n] * b[name], b[n] * a[name], rel_tol=1e-9, abs_tol=1e-12) for n in a)


def _dot(a, b):
    return math.fsum(x * y for x, y in zip(a, b))


def _find_duals(sides):
    """for unit directions, the vectors that give 1 along their own and 0 along each of the others; None if they are almost made of each other"""
    n = len(sides)
    rows = [[_dot(a, b) for b in sides] + [float(i == j) for j in range(n)] for i, a in enumerate(sides)]
    for i in range(n):
        best = max(range(i, n), key=lambda r: abs(rows[r][i]))
        rows[i], rows[best] = rows[best], rows[i]
        if abs(rows[i][i]) < 1e-9:
            return None
        rows[i] = [v / rows[i][i] for v in rows[i]]
        rows = [r if k == i else [v - r[i] * p for v, p in zip(r, rows[i])] for k, r in enumerate(rows)]
    duals = [[_dot(r[n:], column) for column in zip(*sides)] for r in rows]
    return duals if all(math.hypot(*d) <= MAX_DUAL for d in duals) else None


def _write_layers(layers, directions):
    """the lines of Remove, Reinforce and Route. One after the other, two removals of a layer would spoil each other: the second gives back part
    of what the first took. So, when there are several, each one reads its direction and writes along its dual, which the others do not see:
    W = W - strength * dual (direction^T W). It is a `route` of the file, and any order gives the same."""
    made = []
    for o in layers:
        try:
            made.append([directions.mix(dict(x), o['layer']) for x in (o.get('to'), o['concept']) if x])
        except ValueError as e:
            raise SourceError(o['line'], 1, str(e))
    strengths = [o['strength'] for o in layers]
    for layer in dict.fromkeys(o['layer'] for o in layers):
        at = [i for i, o in enumerate(layers) if o['layer'] == layer and not o.get('to')]
        if len(at) < 2:
            continue
        duals = _find_duals([made[i][0] for i in at])
        if not duals:
            raise SourceError(layers[at[-1]]['line'], 1, f'the directions that change in layer {layer} are almost the same one', f"leave out one of the lines {', '.join(str(layers[i]['line']) for i in at)}")
        for i, dual in zip(at, duals):
            size = math.hypot(*dual)
            made[i] = [[-math.copysign(1, strengths[i]) * v / size for v in dual], made[i][0]]
            strengths[i] = abs(strengths[i]) * size
    return [f"{'route' if len(sides) > 1 else 'remove'} {o['layer']} all {struct.unpack('<f', struct.pack('<f', strength))[0]:.9g} 1 {' '.join(map(write_bits, sides))}"
            for o, sides, strength in zip(layers, made, strengths)]


def write_between(between, words):
    *two, line = between
    cut = [words.cut(w) for w in two]
    for w, numbers in zip(two, cut):
        if len(numbers) != 1:
            raise SourceError(line, 1, f"this model writes '{w}' in {len(numbers)} parts and Between compares one", f"the first part is '{words.read(numbers[:1])}'")
    return f'between {cut[0][0]} {cut[1][0]}'


def write_rules(rules, words, directions):
    def write_strength(x):
        return f'{x.base:.9g}' + (f' {x.gain:.9g} {signals[x.signal]}' if x.signal else '')

    signals, lines = {}, []
    for rule in rules:
        for s in [x.signal for x in rule['when']] + [x.signal for x in list_strengths(rule) if x.signal]:
            if s not in signals:
                signals[s] = len(signals)
                lines.append(f"signal {s[0]} {write_direction(directions, *s, rule['line'])}")
    for rule in rules:
        lines.append(f"rule {rule['wait']} {rule['last']} {rule['fade']} {'once' if rule['once'] else 'again'}")
        lines += [f"when {signals[x.signal]} {'above' if x.above else 'below'} {x.value:.9g}" for x in rule['when']]
        lines += [f'scale {write_target(p)} {write_strength(x)}' for p, (x, _) in rule['scales'].items()]
        lines += [f"push {layer} {write_direction(directions, layer, concept, rule['line'])} {write_strength(x)}" for layer, concept, x in rule['pushes']]
        lines += [f'skip {layer}' for layer in rule['skips']]
        if rule['stop'] == 'thinking':
            lines.append(' '.join(map(str, ['end_of thinking', *words.thinking, *words.cut('\n\n')])))
        elif rule['stop']:
            lines.append(f'end_of answer {words.stop}')
    return lines


def write_circuits(plan, words=None, directions=None):
    """the compiled file that Pulse.h and Signals.h read.
    directions: a directions.Directions, needed only if needs_directions(plan).
    words: needed only if needs_words(plan). words.Words of a model, or any object with
        cut(text) -> list of token numbers
        read(tokens) -> text
        ask(question) -> token numbers of the whole prompt, up to the last one before the answer
        stop -> the token that ends an answer
        thinking -> the two tokens that open and close the thinking, only for EndThinking"""
    if words is None and needs_words(plan):
        raise ValueError('this program has questions, Between, Keep or a stop: write_circuits needs the words of the model')
    if directions is None and needs_directions(plan):
        raise ValueError('this program has a Region: write_circuits needs the directions')
    lines = ['pulse 1']
    for c in plan['circuits']:
        lines.append(f"circuit {c['name']}")
        if c['memory']:
            lines.append(f"remember {c['memory']}")
            if c['write']:
                lines.append('write {} {}'.format(*c['write']))
        if c['between']:
            lines.append(write_between(c['between'], words))
        if c['keep'] or words and (c['always'] or c['distortions'] or c['rules']):
            lines.append(f'stop {words.stop}')
        lines += [f'always {write_target(p)} {strength:.9g}' for p, strength in c['always']]
        lines += _write_layers(c['distortions'], directions)
        for proof in c['proofs']:
            lines.append(f"prove {proof['name']} {proof['draws']}")
            if 'target' in proof:
                cut = words.cut(proof['target'])
                if len(cut) != 1:
                    raise SourceError(proof['line'], 1, f'Prove needs one target token, got {len(cut)}')
                lines.append(f'target {cut[0]}')
            lines += [f'last_word {write_target(p)} {strength:.9g}' for p, strength in proof['actions']]
            lines += [' '.join(map(str, ['question', *words.ask(q)])) for q in proof['questions']]
        lines += [' '.join(map(str, ['keep', count, *words.ask(q)])) for q, count in c['keep']]
        lines += write_rules(c['rules'], words, directions)
        lines.append('end')
    return '\n'.join(lines) + '\n'
