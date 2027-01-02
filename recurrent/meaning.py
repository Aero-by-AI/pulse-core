"""The file of a meaning (.meaning) and the circuit it becomes in one model. Knows no engine: who knows the model hands over the states.

  meaning.py check FILE ...     reads the files and says what is wrong, with the line

In code:
  m = read_meaning(path)                       only text: examples, trigger, target, limit, fade
  c = make_circuit(m, adapter, states)         states(text, at) = the state of the model at the end of `at`, after the layer of the adapter
                                               it reads in three values, -1 0 +1, when they keep the direction (KEEPS), and writes in whole numbers
                                               (on phi-4, written in three values it turned 19 of 43 answers, against 28); ternary=False: reads in whole numbers too
  save_circuit(c, path); load_circuit(path, adapter)      refuses a circuit made for another model
  get_place(c, state); step(c, state, gain)    the sum of one word, as an engine has to do it. Needs numpy. See docs/meaning.md"""
import json, math, re, sys
from dataclasses import dataclass, field
from pathlib import Path
import numpy as np

VERSION = 1
CIRCUITS = (1, 3)   # versions of the circuit that are read: 1 = whole numbers, 3 = reads in three values. The 2 wrote in three values and lost answers: make it again
BLOCK = 128         # numbers that share one force, in three values
KEEPS = 0.8         # below this cosine with the whole direction, three values are not worth it and the circuit stays whole
ONCE = ("name", "kind", "frame", "trigger", "target", "limit", "fade")   # the others may come again


class MeaningError(ValueError):
    pass


@dataclass
class Example:
    text: str   # what the model reads up to the end of the sentence, already inside the frame
    at: str     # the state is taken where the last `at` of the text ends


@dataclass
class Meaning:
    name: str
    kind: str = "recurrent"
    frame: str = "{}"           # the text around each example: the state of a word depends on what comes before it
    yes: list = field(default_factory=list)
    no: list = field(default_factory=list)
    trigger: str | None = None  # None: always
    target: float = 1.0         # 0 = as in `not`, 1 = as in `is`
    limit: float = 2.0          # the largest push in one word, on the same ruler
    fade: int = 8               # words of the way out
    keep: list = field(default_factory=list)
    warnings: list = field(default_factory=list)


@dataclass
class Adapter:
    model: str       # the signature: a circuit made for another one is refused
    layer: int       # read and push after this layer
    streams: int     # of the state
    width: int       # numbers of each stream
    act: tuple       # the streams that are read and pushed

    @property
    def size(self): return self.streams * self.width


@dataclass
class Circuit:
    meaning: str
    model: str
    layer: int
    read: np.ndarray
    write: np.ndarray
    zero: float
    trigger: str | None
    target: float
    limit: float
    fade: int
    agree: float | None   # cosine between the directions of two halves of the examples; None with fewer than two of each side
    kept: float | None = None          # cosine between the three values and the whole direction; None: whole numbers
    trits: np.ndarray | None = None    # [size] -1 0 +1; `read` is trits * force on the ruler; `write` stays whole
    force: np.ndarray | None = None    # [size / block]


# ---- the file

def take_text(rest, where):
    """The quoted text at the start of `rest`, and what is left after it."""
    try:
        text, end = json.JSONDecoder().raw_decode(rest)
    except ValueError:
        text = None
    if not isinstance(text, str) or not text.strip():
        raise MeaningError(f'{where}: expected a text between quotes, found: {rest[:40] or "nothing"}')
    return text, rest[end:].strip()


def take_number(rest, where, whole=False):
    try:
        value = int(rest) if whole else float(rest)
    except ValueError:
        value = math.nan
    if not math.isfinite(value):
        raise MeaningError(f"{where}: expected a {'whole ' if whole else ''}number, found: {rest or 'nothing'}")
    return value


def cut_comment(line):
    """Drops what comes after a # that is not inside quotes."""
    return re.match(r'(?:[^"#]|"(?:\\.|[^"\\])*"|"(?!.*"))*', line).group().strip()


def parse_meaning(text, source="meaning"):
    lines = [(n, cut_comment(line)) for n, line in enumerate(text.lstrip("\ufeff").splitlines(), 1)]
    lines = [(n, line) for n, line in lines if line]
    if not lines or lines[0][1].split()[0] != "meaning":
        raise MeaningError(f"{source}: the first line has to be `meaning {VERSION}`")
    n, first = lines[0]
    version = take_number(first[len("meaning"):].strip(), f"{source}:{n}", whole=True)
    if version != VERSION:
        raise MeaningError(f"{source}:{n}: version {version} of the format; this reader knows {VERSION}")
    m, seen, raw = Meaning(name=""), {}, []
    for n, line in lines[1:]:
        where, (word, _, rest) = f"{source}:{n}", line.partition(" ")
        rest = rest.strip()
        if word in ONCE:
            if word in seen:
                raise MeaningError(f"{where}: `{word}` was already given in line {seen[word]}")
            seen[word] = n
        left = ""
        if word == "name":
            if not re.fullmatch(r"[\w-]+", rest):
                raise MeaningError(f"{where}: a name has only letters, digits, - and _, found: {rest or 'nothing'}")
            m.name = rest
        elif word == "kind":
            if rest != "recurrent":
                raise MeaningError(f"{where}: this reader only knows the kind `recurrent`, found: {rest or 'nothing'}")
        elif word == "frame":
            m.frame, left = take_text(rest, where)
            if m.frame.count("{}") != 1:
                raise MeaningError(f"{where}: the frame needs one {{}}, where the example goes")
        elif word in ("is", "not"):
            example, rest = take_text(rest, where)
            if not rest.startswith("at "):
                raise MeaningError(f'{where}: after the example comes: at "the word"')
            at, left = take_text(rest[3:].strip(), where)
            if at not in example:
                raise MeaningError(f'{where}: "{at}" is not in the example')
            raw.append((n, word, example, at))
        elif word == "trigger":
            if rest != "always":
                if not rest.startswith("word "):
                    raise MeaningError(f'{where}: the trigger is `always` or `word "..."`, found: {rest or "nothing"}')
                m.trigger, left = take_text(rest[5:].strip(), where)
        elif word == "target":
            m.target = take_number(rest, where)
        elif word == "limit":
            m.limit = take_number(rest, where)
            if m.limit <= 0:
                raise MeaningError(f"{where}: the limit has to be above 0")
        elif word == "fade":
            m.fade = take_number(rest, where, whole=True)
            if m.fade < 0:
                raise MeaningError(f"{where}: the fade cannot be negative")
        elif word == "keep":
            kept, left = take_text(rest, where)
            m.keep.append(kept)
        else:
            m.warnings.append(f"{where}: `{word}` is not known here and was left out")
        if left:
            raise MeaningError(f"{where}: did not expect: {left[:40]}")
    if not m.name:
        raise MeaningError(f"{source}: a name is missing")
    if "trigger" not in seen:
        raise MeaningError(f'{source}: a trigger is missing: `always` or `word "..."`')   # never silently in every word
    sides = {}
    for n, word, example, at in raw:
        other = sides.setdefault((example, at), (word, n))
        if other != (word, n):
            raise MeaningError(f"{source}:{n}: the same example is already in line {other[1]}")
        head, tail = m.frame.split("{}")
        (m.yes if word == "is" else m.no).append(Example(head + example + tail, at))
    if not m.yes or not m.no:
        raise MeaningError(f"{source}: it needs at least one `is` and one `not`")
    return m


def read_meaning(path):
    path = Path(path)
    return parse_meaning(path.read_text(encoding="utf-8"), path.name)


# ---- three values

def get_block(width): return BLOCK if width % BLOCK == 0 else width


def make_trits(v, block):
    """-1 0 +1 for each number and one force for each block, the ones of least error. The zero silences what is small."""
    a = v.reshape(-1, block); order = -np.sort(-np.abs(a), axis=1)
    gain = np.cumsum(order, 1) ** 2 / np.arange(1, block + 1)      # keeping the k biggest of a block, the force is their mean and this is the energy kept
    k = gain.argmax(1); least = np.take_along_axis(order, k[:, None], 1); force = np.cumsum(order, 1)[np.arange(len(a)), k] / (k + 1)
    return np.where((np.abs(a) >= least) & (force[:, None] > 0), np.sign(a), 0).astype(np.int8).reshape(-1), force.astype(np.float32)


def join_trits(trits, force): return (trits.reshape(len(force), -1) * force[:, None]).astype(np.float32).reshape(-1)


def pack_trits(trits):
    """Five in each byte."""
    t = np.concatenate([trits + 1, np.zeros(-len(trits) % 5, np.int8)]).astype(np.uint8).reshape(-1, 5); return (t * np.array([1, 3, 9, 27, 81], np.uint8)).sum(1).astype(np.uint8)


def open_trits(data, count):
    if len(data) != (count + 4) // 5 or (len(data) and data.max() > 242): raise MeaningError("the three values are damaged")
    return ((data[:, None] // np.array([1, 3, 9, 27, 81], np.uint8)) % 3).astype(np.int8).reshape(-1)[:count] - 1


def get_read(few, write):
    """The three values on the ruler: one push of `write` is one step."""
    f = few.astype(np.float64); step = f @ write.astype(np.float64)
    if not step > 0: raise MeaningError("the three values are damaged: what is read is not what is written")
    return (f / step).astype(np.float32)


# ---- the circuit of one model

def make_circuit(m, adapter, states, ternary=True):
    act = tuple(adapter.act)
    if not act or len(set(act)) != len(act) or not all(0 <= s < adapter.streams for s in act):
        raise MeaningError(f"the adapter acts in streams {list(act)}, and the model has {adapter.streams}")
    mask = np.zeros(adapter.size, bool)
    for s in act:
        mask[s * adapter.width:(s + 1) * adapter.width] = True

    def gather(examples):
        rows = []
        for e in examples:
            state = np.asarray(states(e.text, e.at), np.float64)
            if state.shape != (adapter.size,):
                raise MeaningError(f"{m.name}: the state has the shape {state.shape}, and the adapter says {adapter.size} numbers")
            if not np.isfinite(state).all():
                raise MeaningError(f'{m.name}: the state of "{e.text[-60:]}" has something that is not a number')
            rows.append(np.where(mask, state, 0.0))
        return np.stack(rows)

    yes, no = gather(m.yes), gather(m.no)
    write = yes.mean(0) - no.mean(0)
    size = write @ write
    if not size > 1e-12 * max((yes ** 2).sum(1).max(), (no ** 2).sum(1).max()):
        raise MeaningError(f"{m.name}: this model does not tell the examples apart in layer {adapter.layer}")
    read, agree = write / size, None
    if min(len(yes), len(no)) >= 2:
        a, b = (yes[k::2].mean(0) - no[k::2].mean(0) for k in (0, 1))
        agree = float(a @ b / max(np.linalg.norm(a) * np.linalg.norm(b), 1e-30))
    c = Circuit(m.name, adapter.model, adapter.layer, read.astype(np.float32), write.astype(np.float32), float(read @ no.mean(0)),
                m.trigger, m.target, m.limit, m.fade, agree)
    if ternary:
        trits, force = make_trits(write, get_block(adapter.width)); few = join_trits(trits, force).astype(np.float64); kept = float(few @ write / np.linalg.norm(few) / np.linalg.norm(write))
        if kept >= KEEPS:
            c.trits, c.force, c.kept = trits, force, kept; c.read = get_read(few, c.write); c.zero = float(c.read.astype(np.float64) @ no.mean(0))
    return c


PLAIN = ("meaning", "model", "layer", "zero", "trigger", "target", "limit", "fade", "agree", "kept")


def save_circuit(c, path):
    plain = json.dumps({k: getattr(c, k) for k in PLAIN}, ensure_ascii=False)
    if c.trits is None:
        np.savez(path, version=1, read=c.read, write=c.write, plain=plain)
        return
    used = np.flatnonzero(c.force).astype(np.uint16); block = len(c.trits) // len(c.force)      # only the blocks that say something
    np.savez(path, version=3, size=len(c.trits), block=block, used=used, write=c.write.reshape(-1, block)[used], force=c.force[used], trits=pack_trits(c.trits.reshape(-1, block)[used].reshape(-1)), plain=plain)


def load_circuit(path, adapter):
    with np.load(path, allow_pickle=False) as z:
        version = int(z["version"])
        if version not in CIRCUITS:
            raise MeaningError(f"{path}: version {version} of the circuit; this reader knows {CIRCUITS}")
        if version == 1:
            c = Circuit(read=z["read"], write=z["write"], **json.loads(str(z["plain"])))
        else:
            size, block, used = int(z["size"]), int(z["block"]), z["used"]
            if block < 1 or size < 1 or size % block or len(used) != len(z["force"]) or len(used) == 0 or used.max() >= size // block or not np.isfinite(z["force"]).all() or z["write"].shape != (len(used), block) or not np.isfinite(z["write"]).all():
                raise MeaningError(f"{path}: the three values are damaged")
            trits, force, write = np.zeros((size // block, block), np.int8), np.zeros(size // block, np.float32), np.zeros((size // block, block), np.float32)
            trits[used], force[used] = open_trits(z["trits"], len(used) * block).reshape(-1, block), z["force"]; write[used] = z["write"]; write = write.reshape(-1)
            c = Circuit(read=get_read(join_trits(trits.reshape(-1), force), write), write=write, trits=trits.reshape(-1), force=force, **json.loads(str(z["plain"])))
    if c.model != adapter.model or c.layer != adapter.layer or c.read.shape != (adapter.size,):
        raise MeaningError(f"{path}: made for {c.model}, layer {c.layer}; this is {adapter.model}, layer {adapter.layer}. Make it again from the .meaning")
    return c


# ---- one word

def get_place(c, state):
    """Where the state is on the ruler: 0 = as in `not`, 1 = as in `is`."""
    return float(c.read.astype(np.float64) @ state) - c.zero


def step(c, state, gain=1.0):
    """The state after the push, and the size of the push on the ruler. It never pulls back: what is already past the target stays."""
    push = min(max(gain * (c.target - get_place(c, state)), 0.0), c.limit)
    return state + push * c.write.astype(np.float64), push


if __name__ == "__main__":
    if len(sys.argv) < 3 or sys.argv[1] != "check":
        raise SystemExit(__doc__)
    wrong = 0
    for name in sys.argv[2:]:
        try:
            m = read_meaning(name)
            print(f"{name}: good, {len(m.yes)} is, {len(m.no)} not, trigger {m.trigger or 'always'}")
            for w in m.warnings:
                print("  warning:", w)
        except (MeaningError, OSError, UnicodeDecodeError) as e:
            wrong += 1
            print("WRONG", e)
    raise SystemExit(1 if wrong else 0)
