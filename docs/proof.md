# The proof

*Made by exploratory experimentation: expect analogies and invented names next to the technical terms. [About the method](../README.md#about-the-method)*

[Back to the README](../README.md) · [The language](language.md) · **The proof** · [The compiled file](circuit-file.md) · [Pulse Core in C++](cpp.md) · [The recurrent memory](meaning.md)

Turning a piece of a model off nearly always changes something, and that alone does not show that the piece matters. The proof asks a harder question: does this group move the answer more than other groups like it, pushed just as hard?

It is part of the language. A circuit that changes a piece `At(LastWord)` without a `Prove` does not compile.

> [!IMPORTANT]
> The proof is only for the pieces changed `At(LastWord)`. `Remove`, `Reinforce`, `At(Always)` and the rules have no proof against random draws yet: for them there is only [`Keep`](#over-several-questions), which looks for damage in other answers and does not show that the change does what you wanted. If the circuit also distorts the weights, the proof of the pieces runs with the distortion in. The rules stay out of it.

## What is measured

At the last word of the text, the model gives a score to every word it could write next. The **margin** is the score of the chosen word minus the score of the runner-up. With `Between("a", "b")`, it is the score of `a` minus the score of `b`.

The proof reads the margin with nothing changed, then with the circuit on. The difference is how far the circuit **moved** the answer. All the numbers of the proof are movements of this kind.

## The draws

`Random(n, attempts)` requests at least `max(n, 20 × attempts − 1)` different control groups. Count every candidate tried for the claim, even in earlier runs. Attempts are declared by the author, from 1 to 50. Old files keep their original count and run with a minimum of 19. The `pulse_run` published in Demiurge is from before this: it runs only the draws that the file asks for, and refuses a file with a target. In each one, every piece of the proved group is replaced by another:

- **alike:** of the same kind, from the same quarter of the layers and of about the same size, where size is how much the piece wrote on this word;
- **free:** in no use by the rest of the circuit;
- **pushed just as hard:** the push of a piece is `|strength - 1| × size`, and the substitute gets the strength that gives the same push, to the same side;
- **fair:** if a substitute would need more than 4 times its own size to give that push, the group is drawn again;
- **new:** no group is used twice. A repeated draw is no new test.

Only the sizes decide what is drawn, never the effect on the answer.

## When it passes

A circuit `holds` on a text if:

1. it moves the answer more than **every** drawn group, whatever the side;
2. with its strength 20% lower and 20% higher, it still beats every draw;
3. and both of those move the answer to the same side as the full circuit.

"20%" is taken from the change, not from the number: a strength `s` becomes `1 + 0.8 × (s - 1)` and `1 + 1.2 × (s - 1)`. For a piece that is off (0), that is 0.2 and -0.2.

| Result | Means |
| --- | --- |
| `holds` | It passed, and the circuit can be connected |
| `fails` | A draw matched the movement, the strength was fragile, no piece acted over questions, or the first token failed the declared correction |
| `untested` | No fair comparison was possible: too few pieces alike, a piece that did not act on this word, or a first choice that is neither word of `Between` |

With more than one `Prove`, each group is proved with the rest of the circuit on, in the circuit and in the draws alike. All of them have to pass.

## Over several questions

With `Prove(group, Random(5, 2), questions, "yes")`, each question must start with a different first choice and switch to the single token `yes`. All must pass against 39 draws with the same direction of movement. The comparison uses the existing proof context, including any steady changes. Without the target, the test still measures movement.

With `Prove(group, Random(n), questions)`, the proof is made on each question and then judged as a whole:

- it has to hold in at least 3 of every 4 questions, rounded up, and **all of them moved to the same side**;
- a question that is `untested` does not count in favour. If those questions are what is missing to pass, the whole proof is `untested`;
- an expert may simply not act on a question. There the proof uses the pieces that acted, and if none did, that question fails.

`Keep(questions, words)` is the other half, and works for any circuit: with the circuit on, the answers to these questions have to come out the same, word by word. One different word is enough to refuse the circuit.

It is mandatory when the circuit changes weights, uses `At(Always)` or has rules, because no draw checks those. The answers without the circuit are read with the same matrices in the same precision, so that the rounding of going from 8 to 32 bits does not count against the circuit.

## How much luck is left

Take a group with nothing special, no different from the ones drawn. The chance that it moves the answer more than all `n` of them is at most 1 in `n + 1`.

| Draws | One text | 4 or 8 questions |
| --- | --- | --- |
| 19 | 5% | 6.7% |
| 99 | 1% | 1.3% |

The last column is `(questions / needed) / (n + 1)`, a ceiling that holds even if the questions are nearly the same. It comes from Markov's inequality, and the real chance may be much lower.

- **The ceiling is for one proof.** Try 20 circuits and keep the one that passed, and luck has had 20 chances.
- **It assumes that the group is no different from the ones drawn.** Where a piece has few substitutes, the control is weaker than the number suggests.

## What else the report brings

Two measurements are there to be read and do not enter the decision:

- **Each piece alone:** what it moves by itself. If the sum is far from the whole, the pieces depend on each other.
- **Each piece alone with the push of all of them:** separates "this piece matters" from "a big push moves anything".

## What the proof does not say

- **What the circuit means.** In the [first result](../README.md#results-on-a-real-model), the pieces looked like they held a fact and held a spelling.
- **That it works in other texts.** With one text, the proof is about that text. Use questions that did not help to choose the pieces.
- **What happens after the first word.** Only `Keep` looks further, and only at the questions you give it.
- **Which part of the effect belongs to the rest of the model.** Once a piece is off, the later layers react: other experts are chosen, and normalisations change. The proof measures the effect with all of that included.
