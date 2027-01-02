"""Tests of meaning.py, with a made-up model. Needs numpy.
  test_meaning.py            the tests
  test_meaning.py mutants    the tests again with planted defects: each one has to be seen"""
import json, sys, tempfile, types
from pathlib import Path
import numpy as np
HERE = Path(__file__).resolve().parent
GOOD = '''meaning 1
# a comment
name     a-b
kind     recurrent
frame    "Say: {}"
is       "one x"  at "x"   # another "comment"
is       "two # x" at "x"
not      "three x" at "x"
not      "four \\"x\\"" at "x"
trigger  word "x"
target   1.5
limit    0.5
fade     3
keep     "leave me"
'''
WRONG = [   # what changes in the good file, and what the message has to say
    ("meaning 1", "meaning 2", "version 2"), ("meaning 1\n", "", "first line"), ("name     a-b", "", "a name is missing"), ("name     a-b", "name a b", ":3: a name"),
    ("kind     recurrent", "kind waking", ":4: "), ('"Say: {}"', '"Say:"', ":5: the frame"), ('"one x"  at "x"', '"one x"', ':6: after the example'), ('"one x"  at "x"', '"one x" at "y"', ':6: "y" is not'),
    ('"one x"', 'one x', ":6: expected a text"), ('"three x"', '"one x"', "already in line 6"), ('trigger  word "x"', "", "a trigger is missing"), ('word "x"', "sometimes", ":10: the trigger"),
    ("target   1.5", "target much", ":11: expected a number"), ("target   1.5", "target nan", ":11: expected a number"), ("limit    0.5", "limit 0", ":12: the limit"), ("fade     3", "fade 2.5", ":13: expected a whole"),
    ("fade     3", "fade -1", ":13: the fade"), ("fade     3", "fade 3\nfade 4", "already given in line 13"), ('"leave me"', '"leave me" now', ":14: did not expect"),
    ('is       "one x"  at "x"   # another "comment"\nis       "two # x" at "x"\n', "", "at least one"),
]

def run(mg):
    seen = 0
    def ok(good, what):
        nonlocal seen; seen += 1
        assert good, what
    def refuses(call, part, what):
        try: call()
        except mg.MeaningError as e: ok(part in str(e), f"{what}: said {e}"); return
        ok(False, f"{what}: was accepted")
    m = mg.parse_meaning(GOOD)
    tabs = GOOD.replace("name     ", "name\t").replace(' at "', ' at\t"').replace('word "', 'word\t"')
    ok(mg.parse_meaning(tabs) == m, "tabs between fields")
    bank = GOOD.replace('"one x"  at "x"', '"the bankers pay" at "bank"')
    refuses(lambda: mg.parse_meaning(bank), "is not", "bankers")
    last = mg.parse_meaning(bank.replace("the bankers pay", "bank and bank, bankers"))
    ok(last.yes[0].end == len("Say: bank and bank"), "last complete occurrence")
    refuses(lambda: mg.parse_meaning(GOOD.replace('"one x"', '"one xy"')), "is not", "inside another word")
    ok([e.text for e in m.yes] == ["Say: one x", "Say: two # x"] and [e.text for e in m.no] == ["Say: three x", 'Say: four "x"'], "the examples")
    ok((m.trigger, m.target, m.limit, m.fade, m.keep, m.warnings) == ("x", 1.5, .5, 3, ["leave me"], []), "the fields")
    ok(mg.parse_meaning("\ufeff" + GOOD.replace("\n", "\r\n")).yes == m.yes, "a file saved by Windows")
    later = mg.parse_meaning(GOOD + "colour blue\n"); ok(len(later.warnings) == 1 and "colour" in later.warnings[0], "an unknown field is a warning")
    ok(mg.parse_meaning(GOOD.replace('word "x"', "always")).trigger is None, "always")
    for old, new, part in WRONG:
        assert old in GOOD, old
        refuses(lambda: mg.parse_meaning(GOOD.replace(old, new, 1)), part, repr(new or "without " + old))
    # a made-up model: 3 streams of 5; the meaning is one direction in stream 1, and stream 2 has another difference that the adapter does not touch
    A = mg.Adapter("toy", 4, 3, 5, (1,)); way = np.zeros(15); way[5:10] = [0, 3, 0, 4, 0]; noise = np.random.default_rng(3).normal(size=15); beside = np.zeros(15); beside[12] = 7
    table = {"Say: one x": noise + way, "Say: two # x": noise + way + beside, "Say: three x": noise, 'Say: four "x"': noise}
    framed = mg.parse_meaning(GOOD.replace("Say: {}", "Say: {} (x)"))
    calls = []
    def states(text, at):
        calls.append(text)
        return noise + way if "one" in text or "two" in text else noise
    mg.make_circuit(framed, A, states)
    ok(calls == ["Say: one x", "Say: two # x", "Say: three x", 'Say: four "x'], "frame cannot supply the last match")
    c = mg.make_circuit(m, A, lambda text, at: table[text], ternary=False)
    ok(np.allclose(c.write, way, atol=1e-6), "the direction, only in the stream of the adapter"); ok(abs(c.read @ c.write - 1) < 1e-6, "one push is one step of the ruler")
    ok(abs(mg.get_place(c, noise)) < 1e-6 and abs(mg.get_place(c, noise + way) - 1) < 1e-6, "0 and 1 of the ruler"); ok(abs(c.agree - 1) < 1e-6, "the two halves agree")
    after, push = mg.step(c, noise + .7 * way); ok(abs(push - .5) < 1e-6 and abs(mg.get_place(c, after) - 1.2) < 1e-6, "the push stops at the limit")
    after, push = mg.step(c, noise + 1.2 * way); ok(abs(push - .3) < 1e-6 and abs(mg.get_place(c, after) - 1.5) < 1e-6, "it lands on the target")
    after, push = mg.step(c, noise + 2 * way); ok(push == 0 and np.array_equal(after, noise + 2 * way), "past the target nothing changes")
    ok(abs(mg.step(c, noise + 1.2 * way, .5)[1] - .15) < 1e-6, "the gain")
    refuses(lambda: mg.make_circuit(m, A, lambda text, at: noise), "does not tell", "states all equal")
    refuses(lambda: mg.make_circuit(m, A, lambda text, at: noise[:9]), "shape", "a state of another size")
    refuses(lambda: mg.make_circuit(m, A, lambda text, at: noise * np.nan), "not a number", "a broken state")
    refuses(lambda: mg.make_circuit(m, mg.Adapter("toy", 4, 3, 5, (3,)), lambda text, at: table[text]), "streams", "a stream that does not exist")
    with tempfile.TemporaryDirectory() as d:
        for bad in (np.nan, np.inf, -np.inf):
            refuses(lambda: mg.step(c, np.full(A.size, bad)), "state", "non-finite state")
        refuses(lambda: mg.step(c, noise[:, None]), "shape", "wrong rank")
        refuses(lambda: mg.step(c, noise, -1), "gain", "push past target")
        bank = Path(d) / "bank"
        mg.save_circuit(c, bank)
        ok(np.array_equal(mg.load_circuit(bank, A).write, c.write), "same path without suffix")
        wide = mg.Adapter("toy", 4, 1, 256, (0,))
        wide_path = Path(d) / "wide.npz"
        mg.save_circuit(mg.make_circuit(m, wide, lambda text, at: np.full(256, int("one" in text or "two" in text))), wide_path)
        refuses(lambda: mg.load_circuit(wide_path, mg.Adapter("toy", 4, 2, 128, (0, 1))), "made for", "same size with two streams")
        for other in (mg.Adapter("toy", 4, 1, 15, (0,)), mg.Adapter("toy", 4, 3, 5, (0,))):
            refuses(lambda: mg.load_circuit(bank, other), "made for", "wrong stream layout")
        old = Path(d) / "legacy.npz"
        fields = {k: getattr(c, k) for k in mg.PLAIN}
        legacy = dict(version=1, read=c.read, write=c.write, plain=json.dumps(fields))
        np.savez(old, **legacy)
        ok(np.array_equal(mg.load_circuit(old, A).read, c.read), "valid version 1")
        for change in (dict(read=c.read * np.nan), dict(write=c.write[:10]), dict(write=np.full(A.size, np.inf)),
                       *(dict(plain=json.dumps({**fields, key: value})) for key, value in
                         (("limit", np.nan), ("limit", 0), ("target", np.inf), ("zero", np.nan), ("fade", -1)))):
            np.savez(old, **{**legacy, **change})
            refuses(lambda: mg.load_circuit(old, A), "damaged", str(change.keys()))
        p = Path(d) / "c.npz"; mg.save_circuit(c, p); back = mg.load_circuit(p, A)
        ok(all(np.array_equal(getattr(back, k), getattr(c, k)) for k in ("read", "write")) and all(getattr(back, k) == getattr(c, k) for k in mg.PLAIN), "saved and read again")
        for other in (mg.Adapter("other", 4, 3, 5, (1,)), mg.Adapter("toy", 5, 3, 5, (1,)), mg.Adapter("toy", 4, 1, 5, (0,))): refuses(lambda: mg.load_circuit(p, other), "made for", "the circuit of another model")
    # three values
    v = np.random.default_rng(5).normal(size=512); v[7] = 40; v[256:384] = 0; t, f = mg.make_trits(v, 128); few = mg.join_trits(t, f); ok(set(np.unique(t)) == {-1, 0, 1} and len(f) == 4, "only -1 0 +1"); ok(not t[256:384].any() and f[2] == 0, "an empty block stays silent")
    ok(np.flatnonzero(t[:128]).tolist() == [7] and abs(f[0] - 40) < 1e-5, "one number that carries almost all: the zero silences the others")
    lost = lambda k: ((v[128:256] - np.where(np.abs(v[128:256]) >= k, np.sign(v[128:256]) * np.abs(v[128:256])[np.abs(v[128:256]) >= k].mean(), 0)) ** 2).sum()
    ok(((v - few)[128:256] ** 2).sum() <= min(lost(k) for k in np.abs(v[128:256])) + 1e-6, "the threshold of least error")
    for n in (1, 5, 128, 2048): t2 = np.random.default_rng(n).integers(-1, 2, n).astype(np.int8); ok(np.array_equal(mg.open_trits(mg.pack_trits(t2), n), t2) and len(mg.pack_trits(t2)) == (n + 4) // 5, "five in a byte and back")
    refuses(lambda: mg.open_trits(np.array([250], np.uint8), 5), "damaged", "a byte that is not five values"); refuses(lambda: mg.open_trits(np.array([1], np.uint8), 9), "damaged", "values missing")
    e = mg.make_circuit(m, A, lambda text, at: table[text]); ok(e.trits is not None and np.allclose(e.read[5:10], np.array([0, 1, 0, 1, 0]) / 7, atol=1e-6) and not e.read[:5].any() and not e.read[10:].any(), "it reads in three values by default, only in the stream of the adapter"); ok(np.array_equal(e.write, c.write), "and writes in whole numbers")
    ok(abs(e.read @ e.write - 1) < 1e-6 and abs(mg.get_place(e, noise)) < 1e-6 and abs(mg.get_place(e, noise + way) - 1) < 1e-6, "0 and 1 of the ruler in three values"); ok(abs(e.kept - 7 / 5 / np.sqrt(2)) < 1e-6, "how much of the direction was kept")
    after, push = mg.step(e, noise + 1.2 * way); ok(abs(push - .3) < 1e-6 and abs(mg.get_place(e, after) - 1.5) < 1e-6, "it lands on the target in three values")
    steep = np.zeros(15); steep[5:10] = [1, .45, .3, .2, .1]; keeps, mg.KEEPS = mg.KEEPS, .999; w = mg.make_circuit(m, A, lambda text, at: noise + steep * (at == "x" and text in ("Say: one x", "Say: two # x"))); mg.KEEPS = keeps
    ok(w.trits is None and w.kept is None and np.allclose(w.write, steep, atol=1e-6), "too much lost: the circuit stays whole")
    with tempfile.TemporaryDirectory() as d:
        p = Path(d) / "t.npz"; mg.save_circuit(e, p); back = mg.load_circuit(p, A)
        ok(all(np.array_equal(getattr(back, k), getattr(e, k)) for k in ("read", "write", "trits", "force")) and all(getattr(back, k) == getattr(e, k) for k in mg.PLAIN), "three values saved and read again")
        with np.load(p) as saved:
            z = dict(saved)
        legacy = {k: v for k, v in z.items() if k != 'layout'}
        np.savez(p, **{**legacy, 'version': 3})
        ok(np.array_equal(mg.load_circuit(p, A).read, e.read), "valid version 3")
        for change in (dict(used=np.array([-1])), dict(used=np.array([1.5])), dict(force=-z["force"]),
                       dict(used=np.array([1, 1]), write=np.repeat(z["write"], 2, 0), force=np.repeat(z["force"], 2),
                            trits=np.repeat(z["trits"], 2))):
            np.savez(p, **{**z, **change})
            refuses(lambda: mg.load_circuit(p, A), "damaged", str(change.keys()))
        np.savez(p, **{**z, "version": 5}); refuses(lambda: mg.load_circuit(p, A), "version 5", "a circuit of the future"); np.savez(p, **{**z, "version": 2}); refuses(lambda: mg.load_circuit(p, A), "version 2", "a circuit that wrote in three values"); np.savez(p, **{**z, "write": z["write"] * np.nan}); refuses(lambda: mg.load_circuit(p, A), "damaged", "a broken push"); np.savez(p, **{**z, "write": -z["write"]}); refuses(lambda: mg.load_circuit(p, A), "damaged", "a push against the reading"); np.savez(p, **{**z, "write": 0 * z["write"]}); refuses(lambda: mg.load_circuit(p, A), "damaged", "a push of zero"); np.savez(p, **{**z, "force": z["force"] * np.nan}); refuses(lambda: mg.load_circuit(p, A), "damaged", "a broken force"); np.savez(p, **{**z, "used": z["used"] + 9}); refuses(lambda: mg.load_circuit(p, A), "damaged", "a block that does not exist")
    return seen

MUTANTS = [("gain.argmax(1)", "gain.argmin(1)"), ("np.arange(1, block + 1)", "1"), ("np.sign(a), 0)", "1, 0)"), ("if kept >= KEEPS:", "if True:"), ("c.read = get_read(few, c.write); ", ""), ("(f / step)", "(f / np.sqrt(step))"), ("if not step > 0:", "if step == 0:"), ("write[used] = z", "write[used] = 0 * z"), ("c.zero = float(c.read.astype(np.float64) @ no.mean(0))", "pass"), ("version not in CIRCUITS", "False"), ("used.max() >= size // block or not np.isfinite", "not np.isfinite"),
           ("yes.mean(0) - no.mean(0)", "no.mean(0) - yes.mean(0)"), ("write / size, None", "write / np.sqrt(size), None"), ("np.where(mask, state, 0.0)", "state"), ("float(read @ no.mean(0))", "0.0"), ("float(read @ no.mean(0))", "float(read @ yes.mean(0))"),
           (", 0.0), c.limit)", ", 0.0), 9e9)"), ("max(gain * (c.target - get_place(c, state)), 0.0)", "gain * (c.target - get_place(c, state))"), ("gain * (c.target", "(c.target"), ("c.model != adapter.model or ", ""), ("c.layer != adapter.layer or ", ""),
           ("head + example + tail", "example"), ("if other != (word, n):", "if False:"), ('if "trigger" not in seen:', "if False:"), ("if version != VERSION:", "if False:"), ("if not np.isfinite(state).all():", "if False:"), ("if not end:", "if False:"),
           ("if word in seen:", "if False:"), ('text.lstrip("\\ufeff")', "text"), ("if not math.isfinite(value):", "if False:"), ("        if left:\n", "        if False:\n")]

def load(source):
    mg = types.ModuleType("mutant"); sys.modules["mutant"] = mg; exec(compile(source, "meaning.py", "exec"), mg.__dict__); return mg

if __name__ == "__main__":
    source = (HERE.parent / "recurrent" / "meaning.py").read_text(encoding="utf-8"); mg = load(source); seen = run(mg)
    page = (HERE.parent / "docs" / "meaning.md").read_text(encoding="utf-8"); shown = mg.parse_meaning(page[page.index("```\nmeaning 1") + 4:].split("```")[0])
    for path in (HERE.parent / "examples" / "meanings").glob("*.meaning"): m = mg.read_meaning(path); seen += 1; assert not m.warnings and m == shown, "the example and the page"
    print("good:", seen, "checks")
    if sys.argv[1:] == ["mutants"]:
        missed = []
        for old, new in MUTANTS:
            assert source.count(old) == 1, (source.count(old), old)
            try: run(load(source.replace(old, new))); missed.append(old + " -> " + new)
            except Exception: pass
        print("planted defects seen: %d of %d" % (len(MUTANTS) - len(missed), len(MUTANTS)), *missed, sep="\n  "); raise SystemExit(bool(missed))
