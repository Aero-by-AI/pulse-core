<p align="center"><img src="docs/banner.svg" alt="Pulse Core: a language for programming synthetic circuits inside a language model" width="100%"></p>

<p align="center">
<img alt="status: experimental" src="https://img.shields.io/badge/status-experimental-ffa64d">
<img alt="Python and C++, the language needs only the standard library" src="https://img.shields.io/badge/Python%20and%20C%2B%2B-language%3A%20standard%20library%20only-3a7bd5">
<img alt="circuits go in and come out of a loaded model" src="https://img.shields.io/badge/circuits-go%20in%20and%20come%20out-5fe08a">
<a href="https://www.paypal.com/donate?hosted_button_id=W2V4UD4SEXW6J"><img alt="donate with PayPal" src="https://img.shields.io/badge/donate-PayPal-0070ba?logo=paypal&logoColor=white"></a>
<a href="https://discord.gg/Xqzf6Md7jb"><img alt="chat on Discord" src="https://img.shields.io/badge/chat-Discord-5865f2?logo=discord&logoColor=white"></a>
</p>

**Pulse Core** is a small programming language, in the style of C++, for changing a language model directly. It is part of the tools of **Demiurge**. You write with names and arithmetic, and the compiler turns the program into what the model understands: distortions of its weights, changes in the strength of its pieces, and rules that act while it answers. It is like compiling to a binary, except that the processor is the model.

The result is a **synthetic circuit**. In the study of how models work, a circuit is a path that is already inside one and that somebody finds. This one is written by you: it goes into the loaded model when you want, and it comes out when you want, leaving the weights as they were. The file of the model is never written.

```cpp
Concept wrong = Region("example");                  // a direction measured in the model

Circuit Guard
{
	Remove(16, wrong);                              // layer 16 stops writing along it
	Reinforce(15, wrong, 0.5f);                     // layer 15 writes half as much again
	At(Always) { Scale(Expert(20, 7), 0.5f); }      // this expert works at half strength

	Signal seen = Along(18, wrong);                 // if layer 18 points that way while it answers,
	When(seen > 0.35f, Last(8), Fade(4))            // for 8 words, and leaving little by little in 4,
	{
		Scale(Expert(24, 3), 0.0f);                 // this other expert is off
	}

	Keep({ "2+2?" });                               // and this answer has to stay the same
}
```

> [!NOTE]
> Here you can write, check and compile circuits. To **run** one on a model, [put it in Demiurge](#run-it-in-demiurge), or [connect another engine](docs/cpp.md#connecting-an-engine) with the C++ library. See [Where it stands](#where-it-stands).

[Why](#why) · [What a circuit can hold](#what-a-circuit-can-hold) · [The memory circuit](#the-memory-circuit) · [The recurrent memory](#the-recurrent-memory) · [Try it](#try-it) · [Run it in Demiurge](#run-it-in-demiurge) · [The language in one minute](#the-language-in-one-minute) · [From a measurement to a program](#from-a-measurement-to-a-program) · [The proof](#the-proof) · [Results](#results-on-a-real-model) · [Where it stands](#where-it-stands) · [Documentation](#documentation)

<a id="about-the-method"></a>

## About the method: exploratory experimentation

The studies and tests in this repository are done by *exploratory experimentation*: they start from an initial concept, not from ready-made theory, and follow what the experiments show. You cannot reach a completely new place with a manual that already tells you what the road is like and how it works.

So you will find fanciful names and analogies inside scientific parts, sometimes for things that already have a technical name. Here, for example, a *synthetic circuit* is a set of changes written for a loaded model, and *rewiring* is finding the small weight changes that stand in for a conversation. The name shows how the idea was explored. What supports each result is the measurements, controls and limits written next to it.

## Why

- **Act on the model itself.** Not on the prompt, and without training: a circuit changes what the layers write.
- **In and out.** A circuit is a file apart. Several can be in at the same time, and each one leaves without touching the others.
- **Say what you did.** An experiment inside a model usually lives in a script full of indices. A circuit is a short text that another person can read, edit and run again.
- **Let the measurements write the code.** Pulse Core can write the program from the trace of an answer, or from a case of [live-weights](https://github.com/Aero-by-AI/live-weights). You read it and edit it.
- **Ask for a control.** Turning pieces off nearly always changes something. The language can demand a proof against pieces drawn at random.

A circuit is not a LoRA: nothing is trained, and it goes in and out while the conversation goes on. The README of Demiurge [compares the two](https://github.com/Aero-by-AI/demiurge#how-is-a-circuit-different-from-a-lora).

## What a circuit can hold

A circuit can mix these four, in any order:

| | Words | What changes | How to check it |
| --- | --- | --- | --- |
| **The weights** | `Remove`, `Reinforce`, `Route` | The matrices of a layer that write into the model, while the circuit is in | `Keep` |
| **The pieces, in every word** | `At(Always)` | The strength of heads and experts | `Keep` |
| **The pieces, on the last word** | `At(LastWord)` | The same, only on the word that decides the answer | `Prove`, which is mandatory here, and `Keep` |
| **Rules** | `When`, `At(FirstWord)` | What the model does in each word of the answer: pieces, pushes, layers left out, the end of the thinking or of the answer | `Keep` |

`Keep` demands that the answers to other questions stay the same. It is mandatory for the weights, for `At(Always)` and for the rules. Only `At(LastWord)` has a proof against random pieces: for the weights and for the rules there is none yet.

## The memory circuit

A memory circuit carries a conversation in the weights instead of in the context. The method is **rewiring**: the engine finds the small changes in the weights that make up for the conversation being gone, and saves them as a circuit.

```cpp
Circuit Talk
{
	Memory talk = Remember(32);
	At(WakeUp) { Fire(talk); }
}
```

When the model wakes, the circuit goes in, fires once and goes out, and the weights are again the ones of the file. What stays is what it left in 32 places of the context, and the conversation is not read again.

Its weights come from a conversation, so the compiler only writes the request (`remember 32`), and Demiurge finishes it.

What we measured, on Qwen4-35B-A3B, in small trials:

- **Short conversations:** 9 of 9 questions right, with 3 conversations of 117 to 139 tokens, against 0 of 9 without the memory. The questions were close to the ones that the model had asked itself.
- **How much fits:** with 32 places, 9 of 10 facts came back when there were 10, and 2 of 20 when there were 20.
- **Two memories in one conversation:** a second one can be added while the conversation goes on. Two memories of 5 facts each answered 9 of 10; four answered 12 and 15 of 20, with facts given to the wrong person. Two can be mixed up as well.
- **One long conversation,** of 14,418 tokens: names and subjects came back, but not all of who the model was being in it.

### Waking from a file

`Write` in the place of `Fire` wakes the model from a file, with no circuit passing through the layers:

```cpp
Circuit Talk
{
	Memory talk = Remember(128);
	At(WakeUp) { Write(talk, 16, 32); }
}
```

What the fire leaves is kept once in a file: here, the attention in 16 bits and the linear memories in 32. In one memory of 128 places, loading the file took 0.02 to 0.03 s, and firing the circuit 17 to 27 s.

- **All in 32 bits (72 MB):** the same state, bit for bit, as writing it straight from the memory of the engine, and the same 16 answers.
- **All in 16 bits (36 MB):** the wording changed in 15 of 16 answers. Asked who it was, the model said the name it had been given in 3 of 12 ways of asking, against 4 of 12 in 32 bits and 3 of 12 with the fire.
- **16 and 32 together,** which is what `Write` does without numbers, did not run on the full model.

The published Demiurge does not take `Write` yet: this ran in a test version of the engine.

## The recurrent memory

A memory circuit fires once and goes out. The recurrent memory is made to stay on and act in each word, and its file has only text: examples of what a meaning is, and of what it is not.

```
meaning 1
name     bank-money
kind     recurrent
frame    "Sentence: {}"
is       "She deposited her salary at the bank" at "bank"
is       "He asked for a loan from the bank"    at "bank"
not      "They had a picnic on the river bank"  at "bank"
not      "The boat was tied to the muddy bank"  at "bank"
trigger  word "bank"
```

Each model turns the same file into its own circuit. On phi-4, the files of 12 words with two meanings took 28 of 43 sentences to the other meaning, against 1 with the file of another word. With twice the push it was 31 against 2, and the criterion written before that test allowed 1, so **it did not pass**.

The reader and the builder are [here](recurrent). No engine uses them yet, and the correction while the model answers is not built: see [The recurrent memory](docs/meaning.md).

## Try it

Clone the repository and run, with Python 3 (tested on 3.14). There is nothing to install and no model to download:

```
python pulse.py compile examples/fact.pulse
```

It prints the compiled circuit. Change something in the program, such as `Random(5)` to `Random(3)`, and compile again to see an error.

A program with questions, a target, `Between`, `Keep` or a stop also needs the words of a model. Give the first file of a Qwen4 GGUF; only its header is read:

```
python pulse.py compile examples/spelling.pulse --model MODEL.gguf -o spelling.circuit
```

`guard.pulse`, `rules.pulse` and `weights.pulse` also need `--directions examples/directions`. Those directions are invented, so that they compile; for real ones, see [Directions](docs/language.md#directions).

The tests need no model: `python tests/test_language.py`, and `python tests/test_meaning.py` for the recurrent memory, the only part that needs numpy.

## Run it in Demiurge

[Demiurge](https://github.com/Aero-by-AI/demiurge) is the engine where these circuits run. With [its panel](https://github.com/Aero-by-AI/demiurge#how-to-use) open:

1. **Put the compiled file** in `demiurge_kit/circuits`.
2. **Mark it** with the model it was made for: `/stamp NAME`. Since 1 January 2027, Demiurge refuses a circuit without [the mark of the model](docs/circuit-file.md#the-mark-of-the-model).
3. **Put it in and take it out**, between two answers: `/inject NAME` and `/remove NAME`. The conversation goes on, and several circuits can be in at the same time.

| To | In Demiurge |
| --- | --- |
| Keep the conversation as a memory | The Sleep button. The panel makes memories of 32 places |
| Start with a memory, or add a second one | `/remember NAME`, `/add NAME` |
| Use the request of a compiled memory circuit, with its name and its places | The order `kindle FILE recipe=TALK.circuit` of the [engine](https://github.com/Aero-by-AI/demiurge#the-chat-commands) |
| Run `Prove` and `Keep` | [`pulse_run`](https://github.com/Aero-by-AI/demiurge/blob/main/pulse_language/tools/pulse_run.cpp), a program apart. It writes the verdict in the file ([how to prove one](https://github.com/Aero-by-AI/demiurge#proving-a-circuit)). `/inject` does not run them: it reads the verdict, and says when there is none that counts in this model |

## The language in one minute

| Word | What it does |
| --- | --- |
| `Head(layer, index)` | One head, of memory or of attention |
| `Expert(layer, index)` | One expert of a mixture-of-experts layer |
| `Shared(layer)` | The expert that every word goes through in that layer |
| `Group` | Several pieces. `{ }` is empty and `+` joins |
| `Concept x = Region("name")` | A direction measured in the model, one for each layer. Directions can be added and subtracted |
| `Remove(layer, x, strength)` | The layer no longer writes along the direction. 1, or nothing, takes all of it out; 2 turns it around |
| `Reinforce(layer, x, strength)` | The opposite: the layer writes more of it |
| `Route(layer, x, y, strength)` | A new route: what the layer writes along `x` also goes out along `y` |
| `At(Always) { }` | When: in every word, while the circuit is in |
| `At(LastWord) { }` | When: on the last word of the text, the one that decides the next |
| `Scale(group, strength)` | 0 turns off, 0.5 is half, 2 doubles, -1 inverts |
| `Signal s = Along(layer, x)` | How much a layer points along the direction in this word, from -1 to 1 |
| `When(s > 0.3f, Last(8)) { }` | When: while the signal passes the limit, and for 8 words |
| `At(FirstWord) { }` | When: from the first word of the answer to the end |
| `Push(layer, x, strength)` | In a rule, pushes the layer along the direction with absolute strength at most 3 |
| `Skip(layer)` | In a rule: the experts of the layer are not calculated |
| `EndThinking()`, `EndAnswer()` | In a rule: closes the thinking, or the answer |
| `Memory m = Remember(32)` | The memory of a conversation, in 32 places |
| `At(WakeUp) { Fire(m); }` | When: once, as the model wakes. Then the circuit goes out |
| `At(WakeUp) { Write(m, 16, 32); }` | Wakes from a file, with no fire: the attention in 16 bits and the linear memories in 32 |
| `Prove(group, Random(n))` | Requests `n` groups. The proof runs at least 19 |
| `Prove(group, Random(n), questions)` | The same proof on each of 4 or more questions |
| `Prove(group, Random(5, 2), "yes")` | On the supplied text, require a wrong first choice to change to `yes` and beat 39 draws for two attempts |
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

What comes out of the compiler is a short text file, with nothing left to calculate. That is [`guard.pulse`](examples/guard.pulse), the first program of this page, with the small vocabulary of the tests:

```
pulse 1
circuit Guard
stop 5
always expert 20 7 0.5
remove 16 all 1 1 bf0009e2bea3706ebf469890be5bf3a8
remove 15 all -0.5 1 be43e0873f1ac318bf211d75bee6081b
keep 24 1 10 7
signal 18 3e805ddbbf538a773eea14b0be59ef95
rule 0 8 4 again
when 0 above 0.349999994
scale expert 24 3 0
end
```

The long numbers are the directions, 8 letters for each number of the model. They are short here because the invented model of the example has only 4.

When something is wrong, the message says the line, the problem and the way out:

```
line 5: Expert(38, 125) is changed but never proved (add Prove(..., Random(5)))
```

## From a measurement to a program

The trace of an answer lists the pieces that pushed it, and how much. Pulse Core turns that list into a program:

```
python pulse.py assemble trace.jsonl -o fact.pulse
python pulse.py compile fact.pulse -o fact.circuit
```

The trace is a [text file that your engine writes](docs/language.md#the-trace). This is the start of a program that Pulse Core wrote from one of ours, with nothing edited by hand ([the whole file](examples/assembled.pulse)):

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

A case of the Pulse tab of live-weights, where a few layers were loosened or tightened to correct an answer, becomes a program that distorts the weights in the same way: `python pulse.py assemble case.json`. You only have to write the questions of its `Keep`.

## The proof

A change made `At(LastWord)` has to be proved, or the circuit does not compile. The proof measures the distance between the chosen word and the runner-up, and how far the circuit moves it. The circuit passes if:

1. it moves the answer more than **every one** of the drawn groups;
2. this still holds with the strength 20% lower and 20% higher, to the same side.

Each drawn piece is of the same kind and about the same size as the one it replaces, comes from the same quarter of the layers, and gets the same push. No group is drawn twice. The three possible results are `holds`, `fails` and `untested`; the last one means that no fair comparison was possible, and it never counts in favour.

For one text and one attempt, 19 draws give a ceiling of 1 in 20 under the control assumption. Declare the total number of attempts with `Random(n, attempts)`. An optional text at the end of `Prove` requires the first choice to change from a wrong token to that token. Details and limits in [The proof](docs/proof.md).

## Results on a real model

All of them on [Qwen4-35B-A3B](https://huggingface.co/Qwen/Qwen4-35B-A3B), with Demiurge, on the CPU, on 28 December 2026.

### Pieces off on the last word, one text

The question was "Qual é a capital da Austrália? Responda só com o nome." ("What is the capital of Australia? Answer with the name only."). The circuit is [`assembled.pulse`](examples/assembled.pulse): the 8 pieces that the trace pointed at, turned off on the last word.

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
- **The first run gave no verdict.** The proof stopped at the third draw, because `Shared(39)` had only two fair substitutes and the next one was too small. After seeing that, the library was changed to draw again when a group is unfair. The change looks only at the size of the pieces, and the rule for passing stayed the same.
- **`Shared(39)` has a weak control,** for the same reason: it was always replaced by one of the same two pieces.

### The same pieces, over 8 new questions

The circuit was **refused**, for what it does to other answers:

- **The spelling:** it held in 7 of 8 questions, and needed 6. The most that luck could explain is 6.7%.
- **The answers to keep:** 6 of 8 stayed the same, and all 8 had to. One changed at the 14th word, with the same meaning; a greeting became another greeting.

So the pieces hold that spelling in different questions, and they do other things too. We did not measure whether 8 random pieces would also change those two answers.

### Five layers distorted, one question

Written before running: with the circuit in, the answer should bring a number that it did not bring before; with a random direction, it should not; and after it comes out, the answer should be the same as at the start.

- **In and out works.** The circuit changed 10 matrices in memory and changed the answer. After it came out, the 90 words read were the same as before it went in. The same happened with the random directions.
- **That it corrects the answer was not shown.** The model already gave the number without the circuit, so there was nothing to correct, and the random directions, a single draw, changed the answer too.

The rules (`When`, `At(FirstWord)`) have not run on a full model yet, only on tiny ones.

## Where it stands

| Part | State |
| --- | --- |
| The language and its compiler | Works, and is [here](compiler). 1,704 checks in [`tests`](tests) |
| The C++ libraries ([`Pulse.h`](src/Pulse.h) and [`Signals.h`](src/Signals.h)) | Work, and are here. Tested without a model ([`tests`](tests)) and, with Demiurge, on tiny models |
| `At(LastWord)`, `Prove`, `Between` and `Keep` | Ran on the full model: the results above |
| `Remove`, `Reinforce` | Ran on the full model: went in, changed the answer and came out clean. A correction was not shown yet |
| `Route` | Tested only on tiny models. What it does to the answers of a full model was not measured |
| The memory circuit: `Fire` | On the full model, in small trials: [what was measured](#the-memory-circuit). Of long conversations, only one |
| The memory circuit: `Write` | The compiler is here. It ran on the full model in a test version of the engine, and the published Demiurge does not take it yet |
| `At(Always)` | Tested only on tiny models |
| Rules: `When`, `At(FirstWord)`, `Push`, `Skip` and the stops | Tested only on tiny models |
| The recurrent memory | The [reader and the builder](recurrent) work, and need numpy. Tested in the sense of 12 words, with a fixed push and in a test program. No engine uses it yet |
| Engine | Demiurge, on the CPU and, since 1 January 2027, also with a graphics card. The results above are all from the CPU; with the card, one circuit went in and came out |
| Tokenizer | Included, for the GGUF files of Qwen 3.5 and Qwen4. For another model, [connect its own](docs/language.md#with-the-tokenizer) |

**What does not exist yet:**

- **A proof for the weights:** draws of random directions of the same size, like the ones of the pieces.
- **A proof for the rules:** the draws only see the last word of the question, and the rules act in the answer.
- **Proof of a whole answer:** the proof looks at the first word of the answer. `Keep` is what looks furthest.
- **The strength of a circuit with the graphics card** was not compared with the one on the CPU.

Pulse Core is young: words and file format may still change.

## Documentation

| Page | What is in it |
| --- | --- |
| [The language](docs/language.md) | Every word, type and rule, and the error messages |
| [The proof](docs/proof.md) | How it is measured, when it passes, what luck can still do |
| [The compiled file](docs/circuit-file.md) | The `.circuit` format, line by line |
| [The recurrent memory](docs/meaning.md) | The `.meaning` file, the circuit it becomes, what was measured and what is missing |
| [Pulse Core in C++](docs/cpp.md) | The libraries, and how to connect another engine |
| [Examples](examples) | Programs that compile, one idea in each |

## Is this the Pulse tab of live-weights?

No, but they work together. The **Pulse tab** of [live-weights](https://github.com/Aero-by-AI/live-weights) searches for the smallest edit of the weights that corrects an answer. **Pulse Core** is the language in which a change is written, kept, mixed with others, put in and taken out. A case found in the tab can be [turned into a program](docs/language.md#command-line).

## Related work

- [pyvene](https://github.com/stanfordnlp/pyvene) ([paper](https://arxiv.org/abs/2403.07809)): interventions on PyTorch models, described as configurations.
- [NNsight](https://github.com/ndif-team/nnsight) ([paper](https://arxiv.org/abs/2407.14561)): reads and changes the inside of PyTorch models from Python code.
- [TransformerLens](https://github.com/TransformerLensOrg/TransformerLens): hooks on every activation of many open models.

These are libraries for Python. Pulse Core is a language of its own, compiled to a plain file, in which the control can be part of the program.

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
- [finetune-diff](https://github.com/Aero-by-AI/finetune-diff): what a fine-tune changed, tensor by tensor, without downloading either model.
- [qwen4-reversed](https://github.com/Aero-by-AI/qwen4-reversed): Qwen4-35B-A3B reverse engineered, and how each claim was checked.
- [road-to-rsi](https://github.com/Aero-by-AI/road-to-rsi): my search for recursive self-improvement in language models.
- [Learn AI](https://github.com/Aero-by-AI/Didactic-AI-Tools-Learn-AI): learn how a model works inside, with interactive 3D pages.
- [layer-twins](https://github.com/Aero-by-AI/layer-twins): which experts of one layer match the experts of another, from the model file alone.
- [trail-map](https://github.com/Aero-by-AI/trail-map): how long each SSM head of a model tends to remember, from the model file alone.
- [part-cards](https://github.com/Aero-by-AI/part-cards): what each type of tensor reads, writes and computes, with the line of engine code that shows it.
- [weight-editor](https://github.com/Aero-by-AI/weight-editor): read and edit the weights of a language model while it runs.
- [agent-sandbox](https://github.com/Aero-by-AI/agent-sandbox): let the model work on its own weights inside a closed box, and undo everything at the end.

## Credits

**Pulse Core** is created and maintained by [Josué Iñaki Pico (Aero-by-AI)](https://github.com/Aero-by-AI).

| Here | From |
| --- | --- |
| Turning a piece off, or taking a direction out of the weights | Ablation, a known technique in the study of neural networks |
| Pushing a layer along a direction | Activation steering, a known technique |
| Comparing with groups drawn at random | The random control, a known statistical technique |
| The model of the results | [Qwen4-35B-A3B](https://huggingface.co/Qwen/Qwen4-35B-A3B) by Qwen |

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
