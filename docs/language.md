# The language

[Back to the README](../README.md) · **The language** · [The proof](proof.md) · [The compiled file](circuit-file.md) · [Pulse in C++](cpp.md)

A Pulse program is a text file ending in `.pulse`. The compiler runs the whole program and writes down what is left: a list of pieces of the model, each with its strength and its proof. Loops, functions and arithmetic are finished by then; the engine that runs the model only sees the list.

[A program](#a-program) · [Pieces and groups](#pieces-and-groups) · [Circuits](#circuits) · [Questions](#questions) · [Types](#types) · [Statements](#statements) · [Functions](#functions) · [Errors](#errors) · [Command line](#command-line) · [Limits](#limits)

## A program

At the top level there are only variables, functions and circuits:

```cpp
const float OFF = 0.0f;                      // a variable that every circuit sees

void TurnOff(Group pieces)                   // a function
{
	Scale(pieces, OFF);
}

Circuit Fact1                                // a circuit
{
	Group key = { Expert(38, 125), Shared(36) };

	At(LastWord) { TurnOff(key); }
	Prove(key, Random(5));
}
```

- **Comments** are `// to the end of the line` or `/* between marks */`.
- **Statements** end in `;`. Line breaks and spaces mean nothing.
- **Names** use letters, digits and `_`, and do not start with a digit. Upper and lower case are different.
- **Several circuits** can live in one file, each with its own name. Each one is proved on its own.

## Pieces and groups

| Word | Piece |
| --- | --- |
| `Head(layer, index)` | One head. In a layer with memory (SSM) it is a memory head; in an attention layer, an attention head |
| `Expert(layer, index)` | One expert of a mixture-of-experts layer |
| `Shared(layer)` | The expert that every word goes through in that layer |

Layers and pieces are counted from 0.

A `Group` is a list of pieces, in order and with no repeats:

```cpp
Circuit Groups
{
	Group a = { Head(1, 0), Head(1, 1) };    // written out
	Group b = {};                            // empty, to be filled
	for (int i = 0; i < 4; i++)
	{
		b += Expert(30, i);              // one piece at a time
	}
	Group all = a + b + Shared(30);          // + joins groups and pieces

	At(LastWord) { Scale(all, 0.0f); }
	Prove(all, Random(19));
}
```

- Where a `Group` is expected, a single piece also works: `Scale(Expert(38, 125), 0.0f)`.
- Inside `{ }` go pieces, not groups. To join groups, use `+`.
- The same piece twice in a group is an error.

## Circuits

A circuit has a name and a body. The body is executed from top to bottom, during compilation.

### `At(LastWord) { ... }`

Says when. `LastWord` is the last word of the text, the one that decides the next. It is the only moment that exists for now, and one `At` cannot go inside another.

### `Scale(group, strength)`

Changes what each piece of the group writes. It only works inside `At`.

| Strength | The piece |
| --- | --- |
| `0` | is off |
| `0.5f` | writes half |
| `2` | writes double |
| `-1` | writes the opposite |

Strength 1 is an error, because it changes nothing. So is changing the same piece twice in one circuit.

### `Prove(group, Random(n))`

Demands a proof of these pieces against `n` drawn groups, from 5 to 1000. It goes outside `At`, before or after it. [The proof](proof.md) explains what is measured.

- Every piece that the circuit changes needs a proof, and only one.
- With more than one `Prove`, each group is proved with the rest of the circuit on, and all of them have to pass.
- The proof takes the name of the variable (`key`). A group written in place is called `group`.

## Questions

A proof on one text says nothing about the others. With questions, the circuit has to hold in at least 3 of every 4, all moved to the same side:

```cpp
Samples spelling =
{
	"Qual cidade é a capital da Austrália?",
	"Diga só o nome da capital da Austrália.",
	"A capital da Austrália é qual cidade?",
	"Em que cidade fica o parlamento da Austrália?"
};
Samples others = { "Quanto é 9 vezes 7?", "Qual é a capital da França?" };

Circuit Spelling
{
	Group key = { Expert(38, 125), Shared(36) };

	Between("Camb", "Can");
	At(LastWord) { Scale(key, 0.0f); }
	Prove(key, Random(19), spelling);
	Keep(others);
}
```

| Word | Rules |
| --- | --- |
| `Prove(group, Random(n), questions)` | At least 4 different questions. Either all the proofs of a circuit have questions or none has |
| `Between("a", "b")` | The two words whose distance is measured, instead of the first two choices of each text. One per circuit. Each has to be a single token of the model |
| `Keep(questions, words)` | The answers have to come out the same in the first `words` words, from 1 to 200. Without the number, 24. A question cannot be both proved and kept |

These three depend on the vocabulary of a model, so compiling them takes its tokenizer: see [With questions](#with-questions).

If a word of `Between` is more than one token, the error shows the first part:

```
line 14: this model writes 'Camberra' in 2 parts and Between compares one (the first part is 'Camb')
```

> [!TIP]
> Do not put in the proof the question that the pieces came from. It already helped to choose them.

## Types

| Type | Holds | Example |
| --- | --- | --- |
| `int` | A whole number | `int n = 16;` |
| `float` | A decimal number | `float half = 0.5f;` |
| `bool` | True or false | `bool last = n > 8;` |
| `Text` | Text between double quotes | `Text name = "key";` |
| `Layer` | The number of a layer. Mixes freely with `int` | `Layer l = 38;` |
| `Piece` | One piece of the model | `Piece p = Expert(38, 125);` |
| `Group` | Several pieces | `Group g = { Head(3, 0) };` |
| `Samples` | A list of texts | `Samples s = { "a", "b" };` |
| `Table`, `Row` | A list of rows of texts, all of the same size | `Table t = { { "a", "b" }, { "c", "d" } };` |

- **Every variable is born with a value.** `int n;` alone is an error.
- **`const`** before the type forbids changing it.
- **`int` turns into `float`** where a decimal is expected. The other way round does not happen on its own.
- **`[ ]`** reads one item, from 0: `s[0]`, `t[1][0]`. It works on `Samples`, `Table` and `Row`, not on `Group`.
- **`+` joins texts**, and also a text with a number: `"layer " + 3`.
- **Inside a text**, `\"`, `\\`, `\n` and `\t` are the only escapes.

## Statements

| Statement | Form |
| --- | --- |
| Arithmetic | `+ - * / %`. Between whole numbers, `/` cuts towards zero, as in C |
| Comparison and logic | `== != < <= > >=` and `&& \|\| !` |
| Change a variable | `= += -= *= /=`, and `i++` or `i--` after the name |
| Choose | `if (condition) { } else { }` |
| Repeat | `while (condition) { }` and `for (int i = 0; i < 16; i++) { }` |
| Walk through a list | `for (Text t : samples) { }` and `for (Row r : table) { }` |
| Show a value while compiling | `Print("layer", 3, key);`. The command line does not show it yet |

There is no `break` or `continue`: use the condition of the loop, or `return`.

`if` in a circuit is decided during compilation, with values that the program already knows. It cannot depend on what the model is doing:

```cpp
Circuit EvenHeads
{
	Group heads = {};
	for (int i = 0; i < 16; i++)
	{
		if (i % 2 == 0)
		{
			heads += Head(3, i);
		}
	}

	At(LastWord) { Scale(heads, 0.0f); }
	Prove(heads, Random(19));
}
```

## Functions

The form is that of C++. A function can be called before it is written, and can give back any type:

```cpp
Group TakeHeads(Layer layer, int count)
{
	Group heads = {};
	for (int i = 0; i < count; i++)
	{
		heads += Head(layer, i);
	}
	return heads;
}

Circuit TwoParts
{
	Group early = TakeHeads(3, 4);
	Group late = TakeHeads(20, 4) + Shared(20);

	At(LastWord)
	{
		Scale(early, 0.5f);
		Scale(late, 0.0f);
	}
	Prove(early, Random(19));
	Prove(late, Random(19));
}
```

Values are copied when a function is called: changing a parameter does not change the variable of whoever called.

## Errors

The compiler checks the whole program before running it. Each error has the line, the problem and, when there is one, the way out in parentheses. The command line shows the first.

A piece changed without a proof:

```cpp
// line 5: Expert(38, 125) is changed but never proved (add Prove(..., Random(5)))
Circuit NoProof
{
	Group key = { Expert(38, 125) };
	At(LastWord) { Scale(key, 0.0f); }
}
```

A change without a moment:

```cpp
// line 5: Scale needs a moment (write At(LastWord) { Scale(...); })
Circuit NoMoment
{
	Group key = { Expert(38, 125) };
	Scale(key, 0.0f);
	Prove(key, Random(5));
}
```

A strength that does nothing:

```cpp
// line 5: strength 1 leaves the pieces as they are (0 turns them off, 2 doubles them)
Circuit Nothing
{
	Group key = { Expert(38, 125) };
	At(LastWord) { Scale(key, 1.0f); }
	Prove(key, Random(5));
}
```

Too few draws:

```cpp
// line 6: Random takes from 5 to 1000 draws, not 3 (more draws, less room for luck: 1 in draws + 1)
Circuit FewDraws
{
	Group key = { Expert(38, 125) };
	At(LastWord) { Scale(key, 0.0f); }
	Prove(key, Random(3));
}
```

A word that does not exist:

```cpp
// line 4: there is no function called 'Expertt' (did you mean 'Expert'?)
Circuit Typo
{
	Group key = { Expertt(38, 125) };
	At(LastWord) { Scale(key, 0.0f); }
	Prove(key, Random(5));
}
```

## Command line

```
python pulse.py compile PROGRAM.pulse [-o OUT.circuit]
python pulse.py assemble TRACE.jsonl [options] [-o OUT.pulse]
```

Without `-o`, the result goes to the screen.

**`compile`** turns a program into a [`.circuit` file](circuit-file.md). A program with questions, `Between` or `Keep` is checked, but the file is not written: see [With questions](#with-questions).

**`assemble`** writes a program from the [trace](#the-trace) of an answer:

| Option | Means | Without it |
| --- | --- | --- |
| `--take 3` | How many pieces to take, starting with the ones that push most | 8 |
| `--strength 0.5` | The strength they get | 0 |
| `--draws 19` | Draws of the proof | 5 |
| `--rank path` | Also counts the effect through the next layers | `direct` |

The program comes with the push and the size of each piece in comments, ready to edit.

### With questions

Questions, `Between` and `Keep` become token numbers, and those belong to one model. Pulse has no tokenizer, so you give it the one of your model, from Python. Run this in the folder of the repository:

```python
import sys
sys.path.insert(0, 'compiler')
import pulse_front

class Words:
    stop = 0                      # the token that ends an answer

    def cut(self, text):          # text -> list of token numbers
        ...

    def read(self, tokens):       # list of token numbers -> text
        ...

    def ask(self, question):      # the whole prompt with this question, as token numbers
        ...

source = open('examples/spelling.pulse', encoding='utf-8').read()
plan = pulse_front.compile_program(source)
print(pulse_front.write_circuits(plan, Words()))
```

`ask` decides how the question is asked. In our runs it is one turn of a chat, with the thinking off, ending right where the answer starts.

### The trace

A trace is a text file with one JSON object per line. `assemble` needs a `start` line and one line for each piece that acted on the last word:

```
{"event": "start", "words": 28, "seed": 1000, "a": 88343, "b": 6503, "margin": 3.42}
{"event": "piece", "kind": "expert", "layer": 38, "index": 125, "size": 1.51, "direct": 3.15, "path": 3.2}
{"event": "piece", "kind": "shared", "layer": 36, "index": 0, "size": 0.19, "direct": 1.03, "path": 1.1}
```

| Field | Holds |
| --- | --- |
| `words`, `seed` | Words read and the seed used. They only go to the comments |
| `a`, `b`, `margin` | The chosen word, the runner-up, as token numbers, and the distance between them |
| `kind` | `linear_head` (memory), `attention_head`, `expert` or `shared` |
| `size` | How much the piece wrote |
| `direct`, `path` | How much it pushed `a` against `b`: by itself, and also through the next layers. Only the one used by `--rank` is needed |

## Limits

- **The compiler does not know the model's pieces.** `Expert(38, 9999)` compiles; it is refused when the circuit is loaded into the engine.
- **Size of a program:** up to 200,000 loop turns and calls, and 200 calls one inside another. Past that, the compiler says that something never ends.
