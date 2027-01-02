# The compiled file

[Back to the README](../README.md) · [The language](language.md) · [The proof](proof.md) · **The compiled file** · [Pulse Core in C++](cpp.md) · [The recurrent memory](meaning.md)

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
| `always KIND LAYER INDEX STRENGTH` | One piece, changed in every word |
| `remove LAYER all STRENGTH 1 DIRECTION` | `Remove`, or `Reinforce` with the strength below 0. The direction has size 1 |
| `route LAYER all STRENGTH 1 TO FROM` | `Route`: the direction it writes, then the one it reads. Both have size 1 |
| `remember PLACES` | A memory circuit, alone in its file. It is a request to the engine: `ReadCircuits` does not take it |
| `write ATTENTION LINEAR` | After `remember`: wake by a file, with this many bits, 16 or 32, for the attention and for the linear memories |
| `between A B` | The two words of `Between`, as token numbers |
| `stop N` | The token that ends an answer. Written when the program was compiled with `--model` and something may change an answer |
| `prove NAME DRAWS` | Opens a proof. The next `last_word` and `question` lines belong to it |
| `target N` | Optional correct first token for the current proof. Older readers reject this line, and so does the published Demiurge |
| `last_word KIND LAYER INDEX STRENGTH` | One piece, changed on the last word. `KIND` is `head`, `expert` or `shared`; `shared` has no `INDEX` |
| `question N N N ...` | One question of the proof, as token numbers |
| `keep WORDS N N N ...` | One question whose answer must not change in the first `WORDS` words |
| `signal LAYER DIRECTION` | One signal. They are counted from 0 and come before the rules |
| `rule WAIT LAST FADE once` or `again` | Opens a rule, with its times. `LAST` 0 is to the end. The next lines belong to it |
| `when SIGNAL above LIMIT`, or `below` | A condition. All of them have to hold. None: from the first word of the answer |
| `scale KIND LAYER INDEX BASE` | One piece, with this strength |
| `push LAYER DIRECTION BASE` | A push along the direction |
| `skip LAYER` | A layer without its experts |
| `end_of thinking OPEN N N ...` | Closes the thinking: the token that opens it, and the ones to write |
| `end_of answer N` | Ends the answer: the token to write |
| `end` | Closes the circuit |

- A file has one or more circuits, one after the other.
- A direction is written with 8 letters for each number: the bits of the 32-bit number, in hexadecimal, so nothing is lost. For a model with 2048 numbers between layers, it is a line of 16,384 letters.
- A strength that follows a signal has two more numbers after `BASE`: `GAIN SIGNAL`. The strength in each word is `BASE + GAIN × signal`.
- There is also `add LAYER MATRIX STRENGTH RANK UP READ`, which adds something new to one matrix (`attn`, `ssm` or `shared`): `W = W + STRENGTH × UPᵀ READ`. It has no word in the language and is written [from C++](cpp.md#functions).
- The strength has up to 9 significant digits, enough to give back the same 32-bit number.
- `#` starts a comment, and empty lines are skipped.
- `# model ...` is a comment that [Demiurge](https://github.com/Aero-by-AI/demiurge) writes and reads: [the mark of the model](#the-mark-of-the-model).
- `# judged ...` is a comment too: [what the proof said](#what-the-proof-said).

## With rules

[`rules.pulse`](../examples/rules.pulse), compiled with the invented direction of the examples, which has only 4 numbers for each layer:

```
pulse 1
circuit WhileItAnswers
stop 5
keep 24 1 10 7
signal 16 bf0009e2bea3706ebf469890be5bf3a8
rule 0 8 4 again
when 0 above 0.349999994
scale expert 20 7 0
push 18 3e805ddbbf538a773eea14b0be59ef95 -0.300000012
rule 0 0 0 again
scale head 24 2 1 -2 0
rule 0 20 0 again
skip 31
end
```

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

Token numbers belong to one vocabulary. A file with any of these lines serves only models with the same one. A file without them serves any model that has those pieces, though the same numbers mean other pieces there. That is why Demiurge asks for the mark below.

## The mark of the model

A circuit made for one model fits another of the same size with no error, and does something else there. So, since 1 January 2027, [Demiurge](https://github.com/Aero-by-AI/demiurge) only takes a circuit that says which model it is for. The mark is a line before the first `circuit`:

```
# model MODEL FILE name of the model
```

`MODEL` and `FILE` are two numbers of 16 hexadecimal digits that Demiurge calculates from the file of the model. The compiler does not open the model, so **a circuit that was just compiled has no mark, and Demiurge refuses it until you say that it is of the open model**:

| Where | Mark the file | Use it once, without the mark |
| --- | --- | --- |
| Panel | `/stamp NAME`, then `/inject NAME`. The file goes in `demiurge_kit/circuits` | |
| Engine | `stamp FILE`, then `pulse FILE` | `pulse FILE model=any` |

- Mark it only if its pieces, directions and words came from that model. The mark says where the circuit belongs. It does not prove that it works.
- A file may have several marks, one for each model where it was tried.
- In another file of the same model (another compression, or a fine-tune with the same name) the circuit goes in, and Demiurge warns you.
- The request of a memory circuit (`remember`) has no weights and needs no mark. The memory made from it already comes out marked.
- `Pulse.h` and `Signals.h` skip the line, as any comment. Another engine does not need it.

## What the proof said

Whoever runs the proof can write its result at the end of the file, one line for each circuit and model:

```
# judged NAME SUM proven MODEL.gguf
```

The verdict is `proven` or `refused`. `SUM` is calculated from the lines of the circuit when it was proved, and from the draws that the proof runs when they are more than the circuit asks, so a line changed after the proof makes the verdict worth nothing. With [`Judged.h`](../src/Judged.h), an engine can tell, when a circuit goes in, that it was never proved, was refused, was changed after its proof, was proved with fewer draws than now needed or was proved only in another model.

It is a note and not a lock: whoever edits the file can write it by hand. The published Demiurge does not write or read it yet.

## Reading it

The reader accepts the whole file or nothing. It refuses, with the number of the line, whatever it does not know, and it checks each circuit: no piece on the last word without a proof, no piece changed twice, no strength of 1, at least 5 draws, every direction with size 1. The mandatory `Keep` and the conflicts between lines are only seen by the compiler, so files made before them still go in.

[`Pulse.h`](../src/Pulse.h) reads files without rules, with `ReadCircuits`. [`Signals.h`](../src/Signals.h) reads all of them, with `ReadRuledCircuits`.

So a file written by hand, or by another program, has to follow the rules too.
