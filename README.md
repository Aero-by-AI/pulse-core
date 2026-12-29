<p align="center"><img src="docs/banner.svg" alt="Pulse: a language for programming circuits inside a language model" width="100%"></p>

<p align="center">
<img alt="status: experimental" src="https://img.shields.io/badge/status-experimental-ffa64d">
<img alt="Python and C++, standard library only" src="https://img.shields.io/badge/Python%20and%20C%2B%2B-standard%20library%20only-3a7bd5">
<img alt="weights: never changed by a circuit" src="https://img.shields.io/badge/weights-never%20changed%20by%20a%20circuit-5fe08a">
<img alt="every circuit needs a proof" src="https://img.shields.io/badge/every%20circuit-needs%20a%20proof-5fd0ff">
<a href="https://www.paypal.com/donate?hosted_button_id=W2V4UD4SEXW6J"><img alt="donate with PayPal" src="https://img.shields.io/badge/donate-PayPal-0070ba?logo=paypal&logoColor=white"></a>
<a href="https://discord.gg/Xqzf6Md7jb"><img alt="chat on Discord" src="https://img.shields.io/badge/chat-Discord-5865f2?logo=discord&logoColor=white"></a>
</p>

**Pulse** is a small programming language, in the style of C++, for changing how a language model works while it runs. You name pieces of the model (attention heads, memory heads, experts), say when they act and with what strength, and write how the effect must be proved. The result is a **circuit**. The weights stay as they are.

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

It reads: on the last word of the text, turn these three pieces off, and prove that they are the ones that matter, against 5 groups of other pieces drawn at random.

> [!NOTE]
> Here you can write, check and compile circuits. To **run** one on a model you need an engine, and there is no public one yet: ours is not in this repository. You can connect your own with the [six functions](docs/cpp.md#connecting-an-engine) of the C++ library. See [Where it stands](#where-it-stands).

[Why](#why) · [Try it](#try-it) · [The language in one minute](#the-language-in-one-minute) · [From a measurement to a program](#from-a-measurement-to-a-program) · [The proof](#the-proof) · [First result](#first-result-on-a-real-model) · [Where it stands](#where-it-stands) · [Documentation](#documentation)

## Why

- **Say what you did.** An experiment inside a model usually lives in a script full of indices. A circuit is a short text that another person can read, edit and run again.
- **No claim without a control.** Turning pieces off nearly always changes something. A circuit that changes a piece without a proof does not compile.
- **Let the measurements write the code.** Pulse can write the program from the trace of an answer. You read it and edit it.
- **Leave the model alone.** A circuit acts while the model runs. Nothing is written to the file or to the loaded weights.

## Try it

Clone the repository and run, with Python 3 (tested on 3.14). There is nothing to install and no model to download:

```
python pulse.py compile examples/fact.pulse
```

It prints the compiled circuit. Change something in the program, such as removing the `Prove` line, and compile again to see an error.

The tests also need no model: `python tests/test_language.py`.

## The language in one minute

| Word | What it does |
| --- | --- |
| `Head(layer, index)` | One head, of memory or of attention |
| `Expert(layer, index)` | One expert of a mixture-of-experts layer |
| `Shared(layer)` | The expert that every word goes through in that layer |
| `Group` | Several pieces. `{ }` is empty and `+` joins |
| `At(LastWord) { }` | When: on the last word of the text, the one that decides the next |
| `Scale(group, strength)` | 0 turns off, 0.5 is half, 2 doubles, -1 inverts |
| `Prove(group, Random(n))` | Demands the proof, against `n` drawn groups |
| `Prove(group, Random(n), questions)` | The same proof on each of 4 or more questions |
| `Between("Camb", "Can")` | Measures the distance between these two words |
| `Keep(questions, 24)` | The answers to these questions must not change in their first 24 words |

In this table and in the rest of the documentation, a "word" is a token: the piece of text that the model reads and writes at each step.

Variables, arithmetic, `for`, `while`, `if` and functions work as in C++, and run during compilation:

```cpp
Circuit Layer3
{
	Group heads = {};
	for (int i = 0; i < 16; i++)
	{
		heads += Head(3, i);
	}

	At(LastWord) { Scale(heads, 0.5f); }
	Prove(heads, Random(19));
}
```

What comes out of the compiler is a short text file, with nothing left to calculate. The first example becomes:

```
pulse 1
circuit Fact1
prove key 5
last_word expert 38 125 0
last_word expert 37 188 0
last_word shared 36 0
end
```

When something is wrong, the message says the line, the problem and the way out:

```
line 5: Expert(38, 125) is changed but never proved (add Prove(..., Random(5)))
```

## From a measurement to a program

The trace of an answer lists the pieces that pushed it, and how much. Pulse turns that list into a program:

```
python pulse.py assemble trace.jsonl -o fact.pulse
python pulse.py compile fact.pulse -o fact.circuit
```

The trace is a [text file that your engine writes](docs/language.md#the-trace). This is the start of a program that Pulse wrote from one of ours, with nothing edited by hand ([the whole file](examples/assembled.pulse)):

```cpp
// Assembled from the trace d-fact1: 28 words read, seed 1000.
// Word 88343 won over word 6503 by 3.42.
// Measured: with these pieces off the distance goes to -5.73.
Circuit DFact1
{
	Group key =
	{
		Expert(38, 125), // pushes +3.15, size 1.51
		Shared(36),      // pushes +1.03, size 0.19
		Expert(37, 188), // pushes +0.98, size 0.30
```

## The proof

The proof measures the distance between the chosen word and the runner-up, and how far the circuit moves it. The circuit passes if:

1. it moves the answer more than **every one** of the drawn groups;
2. this still holds with the strength 20% lower and 20% higher, to the same side.

Each drawn piece is of the same kind and about the same size as the one it replaces, comes from the same quarter of the layers, and gets the same push. No group is drawn twice. The three possible results are `holds`, `fails` and `untested`; the last one means that no fair comparison was possible, and it never counts in favour.

With `n` draws, a group that has nothing special passes by luck at most 1 time in `n + 1`: 1 in 6 with 5 draws, 1 in 20 with 19. Details and limits in [The proof](docs/proof.md).

## First result on a real model

Measured on 28 December 2026 on [Qwen4-35B-A3B](https://huggingface.co/Qwen/Qwen4-35B-A3B), on the CPU. The question was "Qual é a capital da Austrália? Responda só com o nome." ("What is the capital of Australia? Answer with the name only."). The circuit is [`assembled.pulse`](examples/assembled.pulse): the 8 pieces that the trace pointed at, turned off on the last word.

| How far it moved the answer | |
| --- | --- |
| The circuit, full strength | **-9.15** |
| Strength 20% lower / higher | -7.15 / -10.88 |
| Largest of the 19 drawn groups | -5.10 |
| Middle one of the 19, ignoring the sign | 1.45 |
| Each piece alone | from -0.15 to -2.94 |
| Each piece alone, with the push of all 8 | from -1.38 to -8.98 |

The verdict was `holds`: without the circuit the first word won by 3.42, and with it the other word wins by 5.73.

- **What the circuit holds is a spelling, not a fact.** The two words in dispute are "Camb" and "Can", the starts of *Camberra* and *Canberra*, two ways of writing the same city in Portuguese.
- **It is one text,** the same one the pieces came from, and only the first word of the answer was measured. It does not say that the circuit works in other sentences.
- **The first run gave no verdict.** The proof stopped at the third draw, because `Shared(39)` had only two fair substitutes and the next one was too small. After seeing that, the library was changed to draw again when a group is unfair. The change looks only at the size of the pieces, and the rule for passing stayed the same.
- **`Shared(39)` has a weak control,** for the same reason: it was always replaced by one of the same two pieces.

## Where it stands

| Part | State |
| --- | --- |
| The language and its compiler | Works, and is [here](compiler). 702 checks in [`tests`](tests) |
| The C++ library ([`Pulse.h`](src/Pulse.h)) | Works, and is here. Tested on an invented engine with known answers ([`tests`](tests)) and, with our engine, on tiny models |
| Proof on one text | Ran on the full model: the result above |
| Proof over several questions, `Between` and `Keep` | Tested only on tiny models |
| Engine | One, of our own, which is not public. It runs on the CPU |
| Tokenizer | Not included. Programs with questions, `Between` or `Keep` are checked, but to compile them you [connect the tokenizer of the model](docs/language.md#with-questions) |

**What does not exist yet:**

- **Routes:** reading a signal in one layer and acting in another.
- **Conditions:** acting only when the state of the model asks for it.
- **Other moments:** there is only `LastWord`.
- **Proof of a whole answer:** the proof looks at the first word of the answer. `Keep` is what looks furthest.
- **GPU.**

Pulse is young: words and file format may still change.

## Documentation

| Page | What is in it |
| --- | --- |
| [The language](docs/language.md) | Every word, type and rule, and the error messages |
| [The proof](docs/proof.md) | How it is measured, when it passes, what luck can still do |
| [The compiled file](docs/circuit-file.md) | The `.circuit` format, line by line |
| [Pulse in C++](docs/cpp.md) | The library, and how to connect another engine |
| [Examples](examples) | Programs that compile, one idea in each |

## Is this the Pulse tab of live-weights?

No. The **Pulse tab** of [live-weights](https://github.com/Aero-by-AI/live-weights) searches for the smallest edit of the weights that corrects an answer. **Pulse, the language,** describes circuits and does not touch the weights. They share the name and the author.

## Related work

- [pyvene](https://github.com/stanfordnlp/pyvene) ([paper](https://arxiv.org/abs/2403.07809)): interventions on PyTorch models, described as configurations.
- [NNsight](https://github.com/ndif-team/nnsight) ([paper](https://arxiv.org/abs/2407.14561)): reads and changes the inside of PyTorch models from Python code.
- [TransformerLens](https://github.com/TransformerLensOrg/TransformerLens): hooks on every activation of many open models.

These are libraries for Python. Pulse is a language of its own, compiled to a plain file, in which the control is part of the program.

## Other tools by Josué Iñaki Pico (Aero-by-AI)

- [live-weights](https://github.com/Aero-by-AI/live-weights): edit the weights of a model while it is running.
- [weights-mcp](https://github.com/Aero-by-AI/weights-mcp): lets an AI read the weights of GGUF models.
- [weight-edits](https://github.com/Aero-by-AI/weight-edits): the editing methods as a small numpy library.
- [moe-scanner](https://github.com/Aero-by-AI/moe-scanner): look inside every expert of a GGUF model without loading it.
- [weight-shapes](https://github.com/Aero-by-AI/weight-shapes): see the weights of a model as shapes.
- [model-inspection](https://github.com/Aero-by-AI/model-inspection): read everything a GGUF file says about a model, and compare two files.
- [model-debugger](https://github.com/Aero-by-AI/model-debugger): breakpoints for a language model that is already running.
- [partial-load](https://github.com/Aero-by-AI/partial-load): decide how much of a model is really loaded, while it runs.
- [eval-mutation](https://github.com/Aero-by-AI/eval-mutation): test your tests by damaging the model on purpose.
- [gguf-diff](https://github.com/Aero-by-AI/gguf-diff): what changed between two GGUF files, tensor by tensor.
- [Learn AI](https://github.com/Aero-by-AI/Didactic-AI-Tools-Learn-AI): learn how a model works inside, with interactive 3D pages.

## Credits

**Pulse** is created and maintained by [Josué Iñaki Pico (Aero-by-AI)](https://github.com/Aero-by-AI).

| Here | From |
| --- | --- |
| Turning a piece off to see what it does | Ablation, a known technique in the study of neural networks |
| Comparing with groups drawn at random | The random control, a known statistical technique |
| The model of the first result | [Qwen4-35B-A3B](https://huggingface.co/Qwen/Qwen4-35B-A3B) by Qwen |

## Support this project

Help me improve my lab, my experiments and these tools. Every donation goes to equipment, RAM and the electricity bill.

[![Donate with PayPal](https://img.shields.io/badge/Donate-PayPal-0070ba?style=for-the-badge&logo=paypal&logoColor=white)](https://www.paypal.com/donate?hosted_button_id=W2V4UD4SEXW6J)

**Bitcoin (BTC), Bitcoin network only:**

```
16RsnRRLSuAVhqcXRdu5DExvowZJoKYmBg
```

Send more than 0.000005 BTC: smaller amounts may not be credited.

**USDT, BNB Smart Chain (BEP20) only:**

```
0x4b8c1866b75fa5ce2c740e8a3137169c208a47a1
```

Send more than 0.01 USDT: smaller amounts may not be credited.

**USDT, Tron (TRC20) only:**

```
TPh1GhLk9bC9vWNHUDiBszjtZwGUcE8ZvG
```

Send more than 0.01 USDT: smaller amounts may not be credited.

## License

[MIT](LICENSE). Copyright (C) 2026 Josué Iñaki Pico (Aero-by-AI).
