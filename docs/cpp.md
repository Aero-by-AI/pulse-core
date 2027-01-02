# Pulse Core in C++

[Back to the README](../README.md) · [The language](language.md) · [The proof](proof.md) · [The compiled file](circuit-file.md) · **Pulse Core in C++** · [The recurrent memory](meaning.md)

Three headers, with the same words as the language:

- [`Pulse.h`](../src/Pulse.h): circuits, their file and the proof.
- [`Signals.h`](../src/Signals.h): the rules, decided in each word. It includes the first one.
- [`Judged.h`](../src/Judged.h): [what the proof said](circuit-file.md#what-the-proof-said), kept in the file of the circuit.

They use only the standard library and know no engine: whoever runs the model gives them [nine functions](#connecting-an-engine). They need C++17 or later.

Their tests run without a model:

```
g++ -std=c++17 tests/test_proof.cpp -o test_proof && ./test_proof
g++ -std=c++17 tests/test_rules.cpp -o test_rules && ./test_rules
g++ -std=c++17 tests/test_judged.cpp -o test_judged && ./test_judged
```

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
- **Texts and directions are already numbers.** Questions and the words of `Between` are given as tokens of the model, and a direction as its list of numbers.
- **The rules are checked when you ask,** with `CheckCircuit`. `ReadCircuits` and `ProveCircuit` also do it.

## Functions

| Function | What it does |
| --- | --- |
| `Head`, `Expert`, `Shared` | A piece |
| `MakeCircuit(name)` | An empty circuit |
| `Scale(circuit, group, strength)` | Changes the pieces on the last word |
| `ScaleAlways(circuit, group, strength)` | Changes the pieces in every word: `At(Always)` |
| `Remove(circuit, layer, direction, strength)`, `Reinforce` | Distort the weights of a layer. The direction may have any size |
| `Route(circuit, layer, from, to, strength)` | What the layer writes along `from` also goes out along `to` |
| `Add(circuit, layer, matrix, rank, up, read, strength)` | Adds something new to one matrix, for changes calculated somewhere else: `W = W + strength × upᵀ read`. `up` is `[rank][hidden]` and `read` is `[rank][columns of the matrix]` |
| `Prove(circuit, group, Random(n), name, questions, target)` | Asks for the proof. The optional target is one token ID (default −1). Request at least `20 × attempts − 1` draws. The runner enforces a minimum of 19. The name (`"key"`) and the questions are optional |
| `Between(circuit, a, b)` | The two words whose distance is measured |
| `Keep(circuit, question, words)` | An answer that must not change. Without `words`, 24. Set `circuit.stop` to the token that ends an answer |
| `CheckCircuit(circuit, error)` | The rules of the compiler, except the mandatory `Keep` and the conflicts between lines, so that a file made before them still goes in |
| `WriteCircuit(circuit)` | The text of the circuit, without the `pulse 1` line |
| `ReadCircuits(stream, circuits, error)` | Reads a `.circuit` file without rules. With an error, `circuits` stays as it was |
| `ReadRuledCircuits(stream, circuits, error)` | In `Signals.h`. The same for any file: each one has a `circuit` and its `rules` |
| `SaveJudged(file, verdicts, error)` | In `Judged.h`. Writes what the proof said at the end of the `.circuit` file |
| `FindDoubt(ReadJudged(file), circuit, model)` | In `Judged.h`. Why this circuit does not count as proven in this model. Empty: it was proved there, just as it is |
| `ProveCircuit(engine, circuit, text, seed, report, error)` | Runs all the proofs and the questions to keep, with the distortions in. `text` is used only by circuits without questions. The rules do not enter here |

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

[Demiurge](https://github.com/Aero-by-AI/demiurge) already has these functions, for the circuits ([`PulseDemiurge.h`](https://github.com/Aero-by-AI/demiurge/blob/main/pulse_language/src/PulseDemiurge.h)) and for the rules ([`SignalsDemiurge.h`](https://github.com/Aero-by-AI/demiurge/blob/main/pulse_language/src/SignalsDemiurge.h)). This section is for connecting another one, and those two files are a whole example.

The engine is a type with another one inside, `Text`: one text, already read and stopped before its last word. Then come nine functions, in the same namespace as those types:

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

	// Puts in what the circuit has for every word: `circuit.distortions`, in their order, and `circuit.always`. It is for the texts opened after it.
	bool TurnOn(Engine& engine, const Pulse::Circuit& circuit, std::string& error);

	// The same matrices that `TurnOn` would change, kept in the same way, but with nothing changed in them.
	bool TurnOnStill(Engine& engine, const Pulse::Circuit& circuit, std::string& error);

	// Takes it out, after any of the two: the model as it was.
	void TurnOff(Engine& engine);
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
- **`TurnOnStill` is for `Keep`.** A matrix in 8 bits that a circuit changes may be kept in 32, and that alone can change a word of the answer. So the answers without the circuit are read with the same matrices in 32 bits. If your engine changes the matrix without changing how it is kept, it only has to return `true`; `TurnOff` comes after it. It entered on 2 January 2027: an engine connected before that needs it to compile with this `Pulse.h`.
- **`TurnOn` never writes the file.** Change a copy of the matrix in memory, and give the original back in `TurnOff`. To undo with the opposite arithmetic leaves rounding behind.
- **Only connect what passed.** If the circuit has a proof or a `Keep`, check `circuit.proven` before leaving it on. Any change made with the functions above sets it back to `false`.

### The distortions

`circuit.distortions` has one item for each `Remove`, `Reinforce`, `Route` or `Add`:

| Field | What it holds |
| --- | --- |
| `layer`, `strength` | Below 0, the strength reinforces |
| `matrix` | `MATRIX_ALL` in `Remove` and `Route`: apply it to each one of the matrices of the layer that write into the stream, `MATRIX_ATTENTION`, `MATRIX_MEMORY` and `MATRIX_SHARED`, that the layer has |
| `up`, `rank` | The direction, with size 1 and rank 1 in `Remove` |
| `from` | Only in a `Route`: `W = W + strength × up (fromᵀ W)` |
| `read` | Empty, and `from` too: `W = W - strength × up (upᵀ W)`. With numbers: `W = W + strength × upᵀ read` |

## Running the rules

`Signals.h` keeps the time of the rules and gives, for each word, the numbers to apply. The engine keeps a `SignalRun` for each conversation and calls it from its own loop:

```cpp
#include "Signals.h"

struct Model; // Yours, with these functions.
std::vector<float> ReadExperts(Model& model, uint32_t layer, const Pulse::SignalRun& run, std::vector<float>& entering);
std::vector<float> CloseLayer(Model& model, uint32_t layer, const std::vector<float>& block);
int32_t ChooseWord(Model& model);

int32_t ReadWord(Model& model, Pulse::SignalRun& run, uint32_t layers)
{
	Pulse::BeginWord(run);
	for (uint32_t layer = 0; layer < layers; layer++)
	{
		std::vector<float> entering, block;
		if (!Pulse::SkipsLayer(run, layer))
			block = ReadExperts(model, layer, run, entering); // Here run.scales[r][i] is the strength of run.rules->list[r].scales[i].first.
		Pulse::AddPushes(run, layer, entering, block);
		Pulse::ReadLayer(run, layer, CloseLayer(model, layer, block)); // What leaves the layer.
	}
	return Pulse::TakeWord(run, ChooseWord(model)); // The word to write: the chosen one, or that of a stop.
}
```

- **`StartSignals(run, rules)`** goes before each answer. The rules are counted from zero again.
- **`HearWord(run, word)`** goes for each word of the question, so that `EndThinking` knows whether the thinking is open.
- **The first word** is the last one of the question: it is the one that decides the first word of the answer.
- **In a skipped layer,** `entering` still has to be filled if a rule also pushes there, and `block` starts as zeros.
- **A model with several streams** gives their sum or their mean to `ReadLayer`: only the direction counts.
