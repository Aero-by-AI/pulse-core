# The recurrent memory

[Back to the README](../README.md) · [The language](language.md) · [The proof](proof.md) · [The compiled file](circuit-file.md) · [Pulse Core in C++](cpp.md) · **The recurrent memory**

The [memory circuit](../README.md#the-memory-circuit) fires once, as the model wakes, and goes out. The recurrent memory is the other kind: it is made to **stay on and act in each word**.

It is also written in another way. A `.meaning` file has only text, with examples of what the meaning is and of what it is not. Each model turns the same file into its own circuit.

> [!IMPORTANT]
> What is here reads the file, makes the circuit of a model, and does the sum of one word. **No engine uses it yet**, Demiurge included. The [results](#what-we-measured) come from a test program, with a fixed push.

| | Memory circuit | Recurrent memory |
| --- | --- | --- |
| When it acts | Once, as the model wakes | In each word, while its trigger is on |
| What it holds | A conversation | A meaning |
| Its file | Numbers of one model | Text, without layer, size or weight |

## The file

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
target   1.0
limit    2.0
fade     8
keep     "The bird sang in the morning"
```

| Line | Means |
| --- | --- |
| `meaning 1` | The version of the format. It has to be the first line |
| `name` | Letters, digits, `-` and `_` |
| `frame "...{}..."` | The text around each example. What comes before a word changes its state |
| `is "..." at "word"` | An example of the meaning. The state is taken at the last whole match inside the example, excluding the frame |
| `not "..." at "word"` | An example of what it is not. At least one of each is needed |
| `trigger` | `always`, or `word "..."`. It is never left out |
| `target` | Where to take the state, on a ruler where 0 is as in `not` and 1 is as in `is`. Without it, 1 |
| `limit` | The largest push in one word, on the same ruler. Without it, 2 |
| `fade` | How many words it takes to go out. Without it, 8 |
| `keep "..."` | A text that must not change |

Spaces and tabs separate fields. If a later substring would hide the selected occurrence, `states(text, at)` receives the prefix through the selected match. A `#` outside the quotes starts a comment. The reader keeps `trigger`, `fade` and `keep` in the circuit or in what it read, but **obeying them is the work of the engine**.

Check the files, with no model. This part of the repository needs [numpy](https://numpy.org):

```
python recurrent/meaning.py check examples/meanings/bank.meaning
```

## The circuit of one model

Who knows the model gives two things: where to act, and the state of the model in the examples.

```python
import sys
sys.path.insert(0, 'recurrent')
import meaning


def states(text, at):      # the state of the model at the end of the last `at` of the text, after the layer of the adapter
    ...


adapter = meaning.Adapter(model='the signature of the model', layer=10, streams=1, width=5120, act=(0,))
circuit = meaning.make_circuit(meaning.read_meaning('examples/meanings/bank.meaning'), adapter, states)
meaning.save_circuit(circuit, 'bank.npz')
```

- **The direction** is the mean state of the `is` examples minus the one of the `not` examples.
- **It reads in three values,** −1, 0 and +1, with one strength for each 128 numbers, and **writes in whole numbers**. If the three values keep less than 80% of the direction, it reads in whole numbers too.
- **The signature** is checked: new files (version 4) bind the model, layer, number of streams, width and active streams. Old versions 1 and 3 lack the stream layout and can only be checked against their stored fields. Use the same path to save and load, with or without `.npz`. Invalid shapes, non-finite values and invalid limits are refused. Make it again from the `.meaning`.
- **The layer** is yours to choose. Choose it by pushing, with words that you will not use to judge the result: reading well in a layer does not say that pushing there works.

## The sum of one word

`step(circuit, state)` gives the new state and the size of the push:

```
place = read · state - zero
push  = target - place, never below 0 and never above limit
state = state + push × write
```

It measures where the word is before it pushes, so each sentence gets the push that is missing in it. What is already past the target stays.

## What we measured

**Reading, on Qwen4-35B-A3B,** with saved states: 24 files, two for each of 12 English words with two meanings. In layer 14, 47 of 48 sentences that were not in the file fell on the right side of the ruler, in three values and in whole numbers.

**Pushing, on phi-4 (Q4_K_M), in llama.cpp:** the same words, translated into Portuguese. Without any push, 43 of 48 sentences came out right. The table counts how many of those 43 went to the other meaning, with the files that pointed to it:

| Push, fixed, in layer 10 | The file of the word | The file of another word, same size |
| --- | --- | --- |
| 1 | **28** | 1 |
| 2 | **31** | 2 |
| 1, written in three values | 19 | 1 |

- **By the criterion written before the test, the push of 2 did not pass:** the control could turn 1 sentence at most, and it turned 2.
- **The control of the push of 1** was run later, over the same sentences.
- **The push is large.** A push of 2 also gave 9 answers that were neither meaning, and 5 with a push of 1.
- **Why it writes in whole numbers:** in three values it turned 19 sentences, against 28.

## What is missing

- **An engine that uses it** in each word, including the words of the question.
- **The correction while the model answers:** to look further ahead, see whether the effect appeared, and change the strength. Here the push only corrects where the word starts from.
- **Other meanings.** Only the sense of a word was tested, with 12 English words and answers of one word. A way of being, a feeling or a fact were not.
- **Other models.** Two were used, and only phi-4 was pushed with these files.
- **A ceiling by the size of the state.** On phi-4, a push of 1 was already larger than the state itself.

Its tests: `python tests/test_meaning.py`.
