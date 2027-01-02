"""The words of a model, from the header of its GGUF file: the texts of a program -> the numbers that the engine reads.
It is the `words` of pulse_front.write_circuits. For a model that asks in another way, write an object with the same five names."""
from pathlib import Path

from tokenizer import Tokenizer, read_keys

MARKS = ('<|im_start|>', '<|im_end|>', '<think>', '</think>')


class Words:
    def __init__(self, path):
        """path: the first file of the model is enough. No weight is read."""
        keys = read_keys(path)
        self.tokenizer = t = Tokenizer(path)
        kind = keys['general.architecture']
        self.layers, self.hidden = keys[f'{kind}.block_count'], keys[f'{kind}.embedding_length']
        missing = [mark for mark in MARKS if mark not in t.ids]
        if missing:
            raise ValueError(f'{Path(path).name} has no word {missing[0]}: this way of asking a question is not of this model')
        start, self.stop, opens, closes = (t.ids[mark] for mark in MARKS)
        self.thinking = opens, closes
        self.before = [start, *t.encode('user\n')]
        self.after = [self.stop, *t.encode('\n'), start, *t.encode('assistant\n'), opens, *t.encode('\n\n'), closes, *t.encode('\n\n')]

    def ask(self, question):
        """one turn of the user and the start of the answer, with the thinking off; the last number is the word that decides"""
        return self.before + self.tokenizer.encode(question) + self.after

    def cut(self, text):
        return self.tokenizer.encode(text)

    def read(self, tokens):
        return b''.join(map(self.tokenizer.get_bytes, tokens)).decode('utf-8', 'replace')
