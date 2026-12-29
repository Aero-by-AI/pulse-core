# The compiled file

[Back to the README](../README.md) · [The language](language.md) · [The proof](proof.md) · **The compiled file** · [Pulse in C++](cpp.md)

`pulse.py compile` writes a `.circuit` file: plain text, one instruction per line, nothing left to calculate. An engine needs only this file. This program:

```cpp
Circuit Fact1
{
	Group key = { Expert(38, 125), Expert(37, 188), Shared(36) };

	At(LastWord)
	{
		Scale(key, 0.0f);
	}
	Prove(key, Random(5));
}
```

becomes:

```
pulse 1
circuit Fact1
prove key 5
last_word expert 38 125 0
last_word expert 37 188 0
last_word shared 36 0
end
```

## Line by line

| Line | Means |
| --- | --- |
| `pulse 1` | The version of the format. Always the first line |
| `circuit NAME` | Opens a circuit |
| `between A B` | The two words of `Between`, as token numbers |
| `stop N` | The token that ends an answer. Written when there is a `Keep` |
| `prove NAME DRAWS` | Opens a proof. The next `last_word` and `question` lines belong to it |
| `last_word KIND LAYER INDEX STRENGTH` | One piece, changed on the last word. `KIND` is `head`, `expert` or `shared`; `shared` has no `INDEX` |
| `question N N N ...` | One question of the proof, as token numbers |
| `keep WORDS N N N ...` | One question whose answer must not change in the first `WORDS` words |
| `end` | Closes the circuit |

- A file has one or more circuits, one after the other.
- `between`, `stop`, `question` and `keep` appear only in programs that use questions, `Between` or `Keep`.
- The strength has up to 9 significant digits, enough to give back the same 32-bit number.
- `#` starts a comment, and empty lines are skipped.

## With questions

The start of a circuit with `Between`, a proof over questions and `Keep`. The numbers are tokens of Qwen4-35B-A3B, and the long lines were cut here:

```
pulse 1
circuit Spelling
between 88343 6503
stop 248046
prove key 19
last_word expert 38 125 0
last_word shared 36 0
question 248045 846 198 ...
keep 24 248045 846 198 ...
end
```

Token numbers belong to one vocabulary. A file with any of these lines serves only models with the same one. A file without them serves any model that has those pieces, though the same numbers mean other pieces there.

## Reading it

The reader accepts the whole file or nothing. It refuses, with the number of the line, whatever it does not know, and it checks each circuit with the same rules as the compiler: no piece without a proof, no piece changed twice, no strength of 1, at least 5 draws.

So a file written by hand, or by another program, has to follow the rules too.
