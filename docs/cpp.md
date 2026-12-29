# Pulse in C++

[Back to the README](../README.md) · [The language](language.md) · [The proof](proof.md) · [The compiled file](circuit-file.md) · **Pulse in C++**

[`Pulse.h`](../src/Pulse.h) is one header with the same words as the language. It uses only the standard library and knows no engine: whoever runs the model gives it [six functions](#connecting-an-engine). It needs C++17 or later.

Its test runs on an invented engine, with no model: `g++ -std=c++17 tests/test_proof.cpp -o test_proof && ./test_proof`.

## Writing a circuit

This program writes the same `.circuit` file as the [first example](circuit-file.md):

```cpp
#include "Pulse.h"

int main()
{
	Pulse::Group key = { Pulse::Expert(38, 125), Pulse::Expert(37, 188), Pulse::Shared(36) };

	Pulse::Circuit circuit = Pulse::MakeCircuit("Fact1");
	Pulse::Scale(circuit, key, 0.0f);
	Pulse::Prove(circuit, key, Pulse::Random(5));

	std::string error;
	if (!Pulse::CheckCircuit(circuit, error))
		return 1;
	printf("pulse 1\n%s", Pulse::WriteCircuit(circuit).c_str());
	return 0;
}
```

Three differences from the language:

- **`Scale` comes before `Prove`.** `Prove` takes the pieces that were already changed. A piece of the group that was not changed is left out, with no warning.
- **Texts are already numbers.** Questions and the words of `Between` are given as tokens of the model.
- **The rules are checked when you ask,** with `CheckCircuit`. `ReadCircuits` and `ProveCircuit` also do it.

## Functions

| Function | What it does |
| --- | --- |
| `Head`, `Expert`, `Shared` | A piece |
| `MakeCircuit(name)` | An empty circuit |
| `Scale(circuit, group, strength)` | Changes the pieces on the last word |
| `Prove(circuit, group, Random(n), name, questions)` | Asks for the proof. The name (`"key"`) and the questions are optional |
| `Between(circuit, a, b)` | The two words whose distance is measured |
| `Keep(circuit, question, words)` | An answer that must not change. Without `words`, 24. Set `circuit.stop` to the token that ends an answer |
| `CheckCircuit(circuit, error)` | The rules of the compiler |
| `WriteCircuit(circuit)` | The text of the circuit, without the `pulse 1` line |
| `ReadCircuits(stream, circuits, error)` | Reads a `.circuit` file. With an error, `circuits` stays as it was |
| `ProveCircuit(engine, circuit, text, seed, report, error)` | Runs all the proofs. `text` is used only by circuits without questions |

`ProveCircuit` gives back `false` only when something went wrong, such as a circuit that breaks a rule or an engine that failed. Whether the circuit passed is in `circuit.proven`.

## Reading the report

| Field | What it holds |
| --- | --- |
| `report.proofs[i].outcome` | `OUTCOME_HOLDS`, `OUTCOME_FAILS` or `OUTCOME_UNTESTED` |
| `report.proofs[i].held`, `.needed` | Questions where it held, all to the same side, and how many it needed |
| `report.proofs[i].chance` | The most that luck could explain |
| `report.proofs[i].verdicts` | One for each question, or a single one for the text |
| `report.kept[i].changedAt` | The first word of the answer that changed, or -1 |

In each verdict:

| Field | What it holds |
| --- | --- |
| `why` | The reason, when it did not hold |
| `base` | The margin with nothing changed |
| `together` | How far the circuit moved it |
| `doses` | The same with the strength 20% lower and 20% higher |
| `draws` | The same for each drawn group |
| `alone`, `equalPush` | Each piece alone, and alone with the push of all of them. Not a number (`NAN`) if it did not act |
| `acting` | How many of the pieces acted on this word |

## Connecting an engine

The engine is a type with another one inside, `Text`: one text, already read and stopped before its last word. Then come six functions, in the same namespace as those types:

```cpp
#include "Pulse.h"

namespace MyEngine
{
	struct OpenedText
	{
		// The state of the model before the last word.
	};

	struct Engine
	{
		using Text = OpenedText;
	};

	// Reads the text. The margin is between the two words of `between`, or between the first two choices if it is empty.
	bool OpenText(Engine& engine, const Pulse::Tokens& tokens, const std::vector<int32_t>& between, OpenedText& text, std::string& error);

	// The margin with these pieces changed. No action: the model as it is.
	bool ReadMargin(OpenedText& text, const std::vector<Pulse::Action>& actions, double& margin, std::string& error);

	// The word that the model chooses with nothing changed.
	int32_t GetFirstWord(const OpenedText& text);

	// How much the piece wrote on this word. 0: it did not act.
	double GetPieceSize(OpenedText& text, const Pulse::Piece& piece);

	// One substitute for each piece of the group, like it and not in `rest`. False: there are not enough.
	bool DrawPieces(OpenedText& text, const Pulse::Group& group, const std::vector<Pulse::Action>& rest, std::mt19937& random, Pulse::Group& drawn);

	// The answer, always with the first choice, up to `words` words or to the `stop` token.
	bool ReadAnswer(OpenedText& text, const std::vector<Pulse::Action>& actions, uint32_t words, int32_t stop, Pulse::Tokens& answer, std::string& error);
}

bool ProveOne(MyEngine::Engine& engine, Pulse::Circuit& circuit, const Pulse::Tokens& text)
{
	Pulse::Report report;
	std::string error;
	return Pulse::ProveCircuit(engine, circuit, text, 1000, report, error) && circuit.proven;
}
```

What the library expects from them:

- **`ReadMargin` starts from the same state every time.** One call must leave no mark on the next.
- **`DrawPieces` does not look at the effect.** Choose by kind, layer and size. The library itself refuses repeated groups and unfair sizes, and asks again.
- **Everything random comes from `random`.** With the same seed, the proof has to give the same result.
- **Only connect what passed.** Check `circuit.proven` before leaving a circuit on. Any change made with the functions above sets it back to `false`.
