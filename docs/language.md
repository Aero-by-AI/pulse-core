# The language

[Back to the README](../README.md) · **The language** · [The proof](proof.md) · [The compiled file](circuit-file.md) · [Pulse Core in C++](cpp.md) · [The recurrent memory](meaning.md)

A program is a text file ending in `.pulse`. The compiler runs the whole program and writes down what is left: the directions to take out of the weights, the pieces with their strength and their proof, and the rules. Loops, functions and arithmetic are finished by then; the engine that runs the model only sees the list.

[A program](#a-program) · [Pieces and groups](#pieces-and-groups) · [Directions](#directions) · [Circuits](#circuits) · [Weights](#weights) · [Moments](#moments) · [Rules](#rules) · [Questions](#questions) · [Types](#types) · [Statements](#statements) · [Functions](#functions) · [Errors](#errors) · [Command line](#command-line) · [Limits](#limits)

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
- **Several circuits** can live in one file, each with its own name. Each one goes in, comes out and is proved on its own.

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

## Directions

A direction is a list of numbers, one for each number that travels between the layers of the model. It says where something points inside the model: a refusal, a language, a wrong answer. You measure it before, in the same model, one for each layer. Pulse Core does not measure: it uses.

```cpp
Concept wrong = Region("example");
Concept other = Region("another");
Concept clean = wrong - 0.5f * other;

Circuit TakeOut
{
	Remove(16, clean);
	Keep({ "2+2?" });
}
```

- **`Region("name")`** is the file `name.npy` or `name.npz` of the folder given with `--directions`.
- **`+` and `-`** join concepts, and `*` and `/` change their weight. Each direction gets size 1 before the sum, and the result too.

The file is a table of 32-bit numbers, `[layers][hidden]`, with the direction of each layer in its row. A `.npz` has the same table in the field `dir`: it is what [live-weights](https://github.com/Aero-by-AI/live-weights) saves when it traces a region. To write one with numpy, from the mean of what leaves each layer with and without the thing you look for:

```python
numpy.save('directions/example.npy', (mean_with - mean_without).astype('float32'))
```

All the files of a program have to be of the same model. The one in [`examples/directions`](../examples/directions) is invented, for a model that does not exist: 40 layers of 4 numbers.

## Circuits

What this language writes are synthetic circuits: made by you, not found inside the model. A circuit has a name and a body. The body is executed from top to bottom, during compilation. In it go, in any order, changes of the [weights](#weights), changes of pieces at a [moment](#moments), [rules](#rules), and what checks them: `Prove`, `Between` and `Keep`.

The circuit is a file apart. An engine puts it into the loaded model and takes it out, and the file of the model is never written.

## Weights

`Remove`, `Reinforce` and `Route` distort the weights of a layer while the circuit is in. They go outside `At`.

```cpp
Concept wrong = Region("example");

Circuit Bend
{
	Remove(16, wrong);
	Remove(17, wrong, 2.0f);
	Reinforce(15, wrong, 0.5f);
	Keep({ "2+2?" });
}
```

| Word | The layer |
| --- | --- |
| `Remove(layer, concept)` | no longer writes along the direction. This is ablation |
| `Remove(layer, concept, 0.5f)` | writes half of it |
| `Remove(layer, concept, 2.0f)` | writes the opposite |
| `Reinforce(layer, concept, 0.5f)` | writes half as much again |
| `Route(layer, a, b)` | writes along `b` too whatever it writes along `a` |

- **Strength** goes from above 0 to 3. Without it, 1.
- **Where it acts:** in the matrices of the layer that write into the stream of the model, which are the output of the attention, the output of the memory (SSM) and the output of the shared expert. The other experts are not touched.
- **The arithmetic:** `W = W - strength × d (dᵀ W)`, where `d` is the direction with size 1. `Reinforce` is the same with the sign changed.
- **More than one in the same layer:** each direction gets the strength you asked, in any order, even if they are alike. The same concept goes only once in each layer, and two directions that are almost the same are an error.
- **The proof:** there is no `Prove` for the weights yet. So `Keep` is mandatory: it shows whether other answers changed. The same goes for `At(Always)` and for the rules.

### A route in the weights

```cpp
Concept from = Region("example");
Concept to = Region("other");

Circuit Divert
{
	Route(21, from, to, 1.0f);
	Remove(21, from);
	Keep({ "2+2?" });
}
```

The old way stays open after a `Route`. With the `Remove` after it, it closes, and all of it changes sides. The order matters: with the `Remove` first, there is nothing left to carry, and the program does not compile.

- **The arithmetic:** `W = W + strength × b (aᵀ W)`, with both directions of size 1.
- **The same layer:** it reads and writes in the same matrices as `Remove`. To read one layer and act on another, use a [rule](#rules).
- **The opposite side:** `Route(21, from, -1.0f * to)`.

## Moments

### `At(Always) { ... }`

Changes the pieces in every word, while the circuit is in. Like the weights, it has no `Prove`, and needs `Keep`.

```cpp
Circuit Quiet
{
	At(Always) { Scale(Expert(20, 7), 0.5f); }
	Keep({ "2+2?" });
}
```

### `At(LastWord) { ... }`

Changes the pieces only on the last word of the text, the one that decides the next. Every piece changed here needs a `Prove`.

### `At(WakeUp) { ... }`

Only for a memory circuit, which carries a conversation in the weights by rewiring. It fires once, as the model wakes, and goes out before the first answer.

```cpp
Circuit Talk
{
	Memory talk = Remember(32);
	At(WakeUp) { Fire(talk); }
}
```

- **`Remember(places)`:** how many places of the context the memory takes after it fires, from 4 to 256. Without the number, 32. An unused `Remember` produces a warning, even if a different memory with the same size fires.
- **Alone:** the circuit has nothing else, and it is the only one of its program.
- **Two steps:** the compiler writes the request, and the engine makes the weights from the conversation.

#### `Write(memory, bits, linear)`

In the place of `Fire`, it wakes the model from a file:

```cpp
Circuit Talk
{
	Memory talk = Remember(128);
	At(WakeUp) { Write(talk, 16, 32); }
}
```

What the fire leaves in the model is kept once in a file. On waking it is written back as it is, and no circuit passes through the layers. The first number is the bits of the attention, and the second the bits of the linear memories (SSM and convolution), each one 16 or 32. Without them, 16 and 32.

> [!IMPORTANT]
> The published Demiurge does not take `Write` yet: it refuses the compiled file. It ran only in a test version of the engine ([what was measured](../README.md#the-memory-circuit)).

### `Scale(group, strength)`

Changes what each piece of the group writes. It only works inside `At` or `When`.

| Strength | The piece |
| --- | --- |
| `0` | is off |
| `0.5f` | writes half |
| `2` | writes double |
| `-1` | writes the opposite |

Strength 1 is an error, because it changes nothing. So is changing the same piece in two moments, or twice in the same one. One moment cannot go inside another.

### `Prove(group, Random(n))`

Requests 5 to 1000 draws. The proof runs at least 19. Use `Random(n, attempts)` for 1 to 50 trials of the same idea, including discarded circuits. The compiler requests at least `20 × attempts − 1` draws. It goes outside `At`, before or after it. [The proof](proof.md) explains what is measured.

- Every piece changed `At(LastWord)` needs a proof, and only one.
- With more than one `Prove`, each group is proved with the rest of the circuit on, and all of them have to pass.
- The proof takes the name of the variable (`key`). A group written in place is called `group`.

For the text supplied at run time, `Prove(key, Random(19), "yes")` requires a wrong first choice before the action and the single token `yes` afterwards. The target needs a vocabulary at compile time.

## Rules

A rule is decided in each word, while the model answers. The weights do not change here. A circuit with rules needs `Keep`.

```cpp
Concept wrong = Region("example");

Circuit Example
{
	Signal seen = Along(16, wrong);

	When(seen > 0.35f, Last(8), Fade(4))
	{
		Scale(Expert(20, 7), 0.0f);
		Push(18, wrong, -0.3f);
	}
	At(FirstWord) { Scale(Head(24, 2), 1.0f - 2.0f * seen); }
	At(FirstWord, Last(20)) { Skip(31); }
	When(seen > 0.6f, Once) { EndThinking(); }
	Keep({ "2+2?" });
}
```

It reads:

- **Condition:** `seen` is how much what leaves layer 16 points along the direction. Past 0.35, the rule acts.
- **Time:** it acts for 8 words, counted again while the condition holds, and leaves little by little in 4.
- **Route:** layer 16 is read and head 2 of layer 24 obeys, in every word.
- **Stop:** for the first 20 words the experts of layer 31 are not even calculated; and past 0.6 the thinking is closed, only once.

Three things to watch:

- **`Push` goes up to 3,** counting the signal.
- **A piece changed in `At(Always)` cannot be in a rule too:** the two strengths would multiply.
- **A rule is decided after the last layer it reads.** That layer and the ones before it only change in the next word. With `Once` this is usually a mistake, and the compiler warns.

### When it acts

| Word | What it does |
| --- | --- |
| `Signal s = Along(layer, concept)` | The signal: the cosine between what leaves the layer and the direction, from -1 to 1 |
| `When(s > 0.3f && r < 0.1f) { }` | The rule. It compares with `<` or `>` and joins with `&&`. For "or", write two `When` |
| `At(FirstWord) { }` | A rule without a condition, from the first word of the answer to the end |

After the condition, or after `FirstWord`, go the times, in any order:

| Time | Without it |
| --- | --- |
| `Wait(n)`: words before it starts | 0 |
| `Last(n)`: words with the whole strength, counted again while the condition holds | 1 in `When`; to the end in `At(FirstWord)`, or 1 if it has a `Fade` |
| `Fade(n)`: words of the way out, weaker and weaker | 0 |
| `Once`: only the first time that the condition holds | Every time |
| `ToTheEnd`: once it starts, it does not leave | |

A limit that a signal never passes, or always passes, is an error: a signal goes from -1 to 1.

### What it does

| Word | What it does |
| --- | --- |
| `Scale(group, strength)` | Changes the strength of the pieces. The strength may follow a signal, as in `1.0f - 2.0f * seen` |
| `Push(layer, concept, strength)` | Adds the direction to the layer. 1 is as large as what enters its experts |
| `Skip(layer)` | Does not calculate the experts of the layer. Its memory and its attention go on |
| `EndThinking()` | Closes the thinking, if it is open |
| `EndAnswer()` | Ends the answer |

- **In the same word, a rule changes the layers after the one it read.** That layer and the ones before it were already calculated, and change in the next word.
- **A rule has no `Prove`:** the draws only see the last word of the question. Use `Keep` to see what else it changes. With thinking off in the questions of `Keep`, `EndThinking` has nothing to close there.
- **A piece under a proof cannot be in a rule too,** because the proof would not count it.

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
| `Prove(group, Random(n), questions, "yes")` | The target must be one token. Every question must change from a wrong first choice to that token and pass the proof. |
| `Prove(group, Random(n), questions)` | At least 4 different questions. Either all the proofs of a circuit have questions or none has |
| `Between("a", "b")` | The two words whose distance is measured, instead of the first two choices of each text. One per circuit. Each has to be a single token of the model |
| `Keep(questions, words)` | The answers have to come out the same in the first `words` words, from 1 to 200. Without the number, 24. A question cannot be both proved and kept |

These three depend on the vocabulary of a model, so compiling them takes `--model`: see [With the tokenizer](#with-the-tokenizer).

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
| `Concept` | A direction, or a sum of them | `Concept c = Region("example");` |
| `Signal` | A signal, or arithmetic with one signal and numbers | `Signal s = Along(16, c);` |
| `Limit` | A comparison with a signal, or several joined with `&&` | `Limit high = s > 0.3f;` |
| `Memory` | The memory of a conversation | `Memory m = Remember(32);` |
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

`if` in a circuit is decided during compilation, with values that the program already knows. What depends on the model while it answers is written with [`When`](#rules):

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

A signal in an `if`, which is decided before the model runs:

```cpp
// line 6: 'if' expected a bool but found Limit (it is decided in each word of the answer: write When(...) { ... })
Concept wrong = Region("example");
Circuit TooEarly
{
	Signal seen = Along(16, wrong);
	if (seen > 0.3f) { At(Always) { Scale(Expert(20, 7), 0.0f); } }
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
python pulse.py compile PROGRAM.pulse [--model MODEL.gguf] [--directions FOLDER] [-o OUT.circuit]
python pulse.py assemble TRACE.jsonl [options] [-o OUT.pulse]
python pulse.py assemble CASE.json [-o OUT.pulse]
```

Without `-o`, the result goes to the screen.

**`compile`** turns a program into a [`.circuit` file](circuit-file.md). A program with a `Region` needs `--directions`, the folder with the [measured directions](#directions). A program with questions, a target, `Between`, `Keep`, `EndThinking` or `EndAnswer` needs `--model`, the file of the model whose words they are: see [With the tokenizer](#with-the-tokenizer).

**`assemble CASE.json`** writes a program from a case of the Pulse tab of [live-weights](https://github.com/Aero-by-AI/live-weights): the layers that it loosened become `Remove`, and the ones that it tightened, `Reinforce`. The directions of the case are the `.npy` beside it, so the program compiles with `--directions` and the folder of the case, and with `--model`. It comes with a line asking for the questions of `Keep`, which you have to write.

**`assemble TRACE.jsonl`** writes a program from the [trace](#the-trace) of an answer:

| Option | Means | Without it |
| --- | --- | --- |
| `--take 3` | How many pieces to take, starting with the ones that push most | 8 |
| `--strength 0.5` | The strength they get | 0 |
| `--draws 19` | Draws of the proof | 5 |
| `--rank path` | Also counts the effect through the next layers | `direct` |

The program comes with the push and the size of each piece in comments, ready to edit.

### With the tokenizer

Questions, `Between`, `Keep` and the two stops become token numbers, and those belong to one model. Say which one with `--model`:

```
python pulse.py compile examples/spelling.pulse --model MODEL.gguf -o spelling.circuit
```

- **Only the header is read.** No weight is read, and when a model comes in several files, the first one is enough.
- **Which models:** the GGUF files whose text is cut as in Qwen 3.5 or Qwen4, with the chat marks `<|im_start|>`, `<|im_end|>`, `<think>` and `</think>`. Another file is refused with the reason, because the model would read other words.
- **How a question is asked:** one turn of a chat, with the thinking off, ending right where the answer starts.
- **With a `Region`,** the directions also have to have the layers and the size of that model.

For a model that is cut or asked in another way, give the compiler your own object, from Python. Run this in the folder of the repository:

```python
import sys
sys.path.insert(0, 'compiler')
import pulse_front


class MyWords:
    stop = 0                      # the token that ends an answer
    thinking = (0, 0)             # the tokens that open and close the thinking, only for EndThinking

    def cut(self, text):          # text -> list of token numbers
        ...

    def read(self, tokens):       # list of token numbers -> text
        ...

    def ask(self, question):      # the whole prompt with this question, as token numbers
        ...


source = open('examples/spelling.pulse', encoding='utf-8').read()
plan = pulse_front.compile_program(source)
print(pulse_front.write_circuits(plan, MyWords()))
```

If the program also has a `Region`, add `from directions import Directions` and pass `Directions('FOLDER')` as the third value.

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

- **The compiler does not know the model.** `Expert(38, 9999)` compiles; the engine has to refuse it when the circuit is loaded. The layers of `Remove`, `Along` and `Push` are checked against the file of the direction.
- **A direction of another model** with the same layers and the same size cannot be told apart.
- **Size of a program:** up to 200,000 loop turns and calls, and 200 calls one inside another. Past that, the compiler says that something never ends.
