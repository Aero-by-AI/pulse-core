#pragma once
// Pulse for C++: circuits over the pieces of a language model, with the same words as the language.
// This file knows no engine. The one that runs the model gives a few functions (see RunProof).
//
//	Pulse::Group key = { Pulse::Expert(38, 125), Pulse::Shared(36) };
//	Pulse::Circuit circuit = Pulse::MakeCircuit("Fact1");
//	Pulse::Scale(circuit, key, 0.0f);
//	Pulse::Prove(circuit, key, Pulse::Random(5));
//
// or, from a file written by the compiler: Pulse::ReadCircuits(file, circuits, error).

#include <algorithm>
#include <cmath>
#include <cstdint>
#include <cstdio>
#include <cstring>
#include <istream>
#include <random>
#include <sstream>
#include <string>
#include <vector>

namespace Pulse
{
	enum PieceKind
	{
		PIECE_HEAD,
		PIECE_EXPERT,
		PIECE_SHARED, // The expert every word takes.
	};

	inline constexpr const char* KIND_NAMES[] = { "head", "expert", "shared" };
	inline constexpr uint32_t MIN_DRAWS = 5;
	inline constexpr double DOSES[] = { 0.8, 1.2 }; // The circuit has to hold with a little less and a little more.
	inline constexpr double MAX_STRETCH = 4;        // A drawn piece pushed over this many times its size is no fair control.
	inline constexpr size_t MIN_QUESTIONS = 4;
	inline constexpr double MIN_SHARE = 0.75;       // Of the questions, for the proof to hold.

	struct Piece
	{
		PieceKind kind = PIECE_HEAD;
		uint32_t layer = 0;
		uint32_t index = 0; // 0 for the shared one.
	};

	using Group = std::vector<Piece>;
	using Tokens = std::vector<int32_t>; // A text, already in the numbers of the model.

	struct Action
	{
		Piece piece;
		float strength = 1; // 1: as it is. 0: off. -1: turned against itself.
	};

	// The actions tested together, against `draws` groups of other pieces.
	struct Proof
	{
		std::string name;
		uint32_t draws = 0;
		std::vector<Action> actions;
		std::vector<Tokens> questions; // None: the proof is of the one text given when it runs.
		int32_t target = -1; // Optional first token the change must produce.
	};

	// A question whose answer has to stay the same.
	struct Kept
	{
		uint32_t words = 0; // How much of the answer is compared.
		Tokens question;
	};

	// The matrices of a layer that write in the stream of the model.
	enum Matrix
	{
		MATRIX_ATTENTION, // attn_output
		MATRIX_MEMORY,    // ssm_out
		MATRIX_SHARED,    // ffn_down of the shared expert
		MATRIX_ALL,       // Those of the layer.
	};

	inline constexpr const char* MATRIX_NAMES[] = { "attn", "ssm", "shared", "all" };

	// A change of the weights themselves, in the memory: the file of the model is never written.
	//	no `read`:  W = W - strength * up (up^T W)     takes a direction out of what the layer writes; below 0, reinforces it
	//	with it:    W = W + strength * up^T read       adds something new
	//	with `from`: W = W + strength * up (from^T W)   a route: what the layer writes along `from` also goes out along `up`
	struct Distortion
	{
		uint32_t layer = 0;
		Matrix matrix = MATRIX_ALL;
		float strength = 1;
		uint32_t rank = 1;
		std::vector<float> up;   // [rank][hidden]
		std::vector<float> read; // [rank][columns of the matrix]
		std::vector<float> from; // [rank][hidden], never with `read`.
	};

	struct Circuit
	{
		std::string name;
		std::vector<Action> loose; // Changed and not under a proof yet. A finished circuit has none.
		std::vector<Proof> proofs;
		std::vector<int32_t> between;     // The two words whose distance is read. None: the first two of each text.
		std::vector<Action> always;          // Pieces changed in every word while the circuit is in.
		std::vector<Distortion> distortions; // In the order they are made.
		std::vector<Kept> kept;
		int32_t stop = -1;                // The word that ends an answer.
		bool proven = false;
	};

	struct Control
	{
		uint32_t draws = 0;
	};

	inline Piece Head(uint32_t layer, uint32_t index) { return { PIECE_HEAD, layer, index }; }
	inline Piece Expert(uint32_t layer, uint32_t index) { return { PIECE_EXPERT, layer, index }; }
	inline Piece Shared(uint32_t layer) { return { PIECE_SHARED, layer, 0 }; }
	inline Control Random(uint32_t draws) { return { draws }; }

	inline bool operator==(const Piece& a, const Piece& b)
	{
		return a.kind == b.kind && a.layer == b.layer && a.index == b.index;
	}

	inline Circuit MakeCircuit(const std::string& name)
	{
		Circuit circuit;
		circuit.name = name;
		return circuit;
	}

	// On the last word of the text, the one that decides the next.
	inline void Scale(Circuit& circuit, const Group& group, float strength)
	{
		for (const Piece& piece : group)
			circuit.loose.push_back({ piece, strength });
		circuit.proven = false;
	}

	inline void ScaleAlways(Circuit& circuit, const Group& group, float strength)
	{
		for (const Piece& piece : group)
			circuit.always.push_back({ piece, strength });
		circuit.proven = false;
	}

	inline void Distort(Circuit& circuit, const Distortion& distortion)
	{
		circuit.distortions.push_back(distortion);
		circuit.proven = false;
	}

	// Ablation: the layer no longer writes along `direction`. Strength 1: all of it; 2: turned around.
	inline void Remove(Circuit& circuit, uint32_t layer, const std::vector<float>& direction, float strength = 1)
	{
		double size = 0;
		for (float value : direction)
			size += (double)value * value;
		Distortion d = { layer, MATRIX_ALL, strength, 1, direction, {} };
		for (float& value : d.up)
			value = (float)(value / std::sqrt(size));
		Distort(circuit, d);
	}

	inline void Reinforce(Circuit& circuit, uint32_t layer, const std::vector<float>& direction, float strength = 1) { Remove(circuit, layer, direction, -strength); }

	// Both directions are made of size 1. What was written along `from` stays: with Remove after it, all of it changes sides.
	inline void Route(Circuit& circuit, uint32_t layer, const std::vector<float>& from, const std::vector<float>& to, float strength = 1)
	{
		Distortion d = { layer, MATRIX_ALL, strength, 1, to, {}, from };
		for (std::vector<float>* side : { &d.up, &d.from })
		{
			double size = 0;
			for (float value : *side)
				size += (double)value * value;
			for (float& value : *side)
				value = (float)(value / std::sqrt(size));
		}
		Distort(circuit, d);
	}

	// up: [rank][hidden], read: [rank][columns of the matrix].
	inline void Add(Circuit& circuit, uint32_t layer, Matrix matrix, uint32_t rank, const std::vector<float>& up, const std::vector<float>& read, float strength = 1)
	{
		Distort(circuit, { layer, matrix, strength, rank, up, read });
	}

	inline void Prove(Circuit& circuit, const Group& group, Control control, const std::string& name = "key", const std::vector<Tokens>& questions = {}, int32_t target = -1)
	{
		Proof proof = { name, control.draws, {}, questions, target };
		for (const Piece& piece : group)
			for (size_t i = 0; i < circuit.loose.size(); i++)
				if (circuit.loose[i].piece == piece)
				{
					proof.actions.push_back(circuit.loose[i]);
					circuit.loose.erase(circuit.loose.begin() + (long)i);
					break;
				}
		circuit.proofs.push_back(proof);
		circuit.proven = false;
	}

	inline void Between(Circuit& circuit, int32_t a, int32_t b)
	{
		circuit.between = { a, b };
		circuit.proven = false;
	}

	inline void Keep(Circuit& circuit, const Tokens& question, uint32_t words = 24)
	{
		circuit.kept.push_back({ words, question });
		circuit.proven = false;
	}

	inline std::string WritePiece(const Piece& piece)
	{
		return std::string(KIND_NAMES[piece.kind]) + " " + std::to_string(piece.layer) + (piece.kind == PIECE_SHARED ? "" : " " + std::to_string(piece.index));
	}

	inline std::vector<Action> ListActions(const Circuit& circuit)
	{
		std::vector<Action> all;
		for (const Proof& proof : circuit.proofs)
			all.insert(all.end(), proof.actions.begin(), proof.actions.end());
		return all;
	}

	inline bool IsSteady(const Circuit& circuit) { return !circuit.always.empty() || !circuit.distortions.empty(); }

	inline const char* CheckDistortion(const Distortion& d)
	{
		auto isNumber = [](float value) { return std::isfinite(value); };
		if (!std::isfinite(d.strength) || d.strength == 0)
			return "a distortion without strength";
		if (d.rank == 0 || d.up.empty() || d.up.size() % d.rank || d.read.size() % d.rank || (!d.from.empty() && (!d.read.empty() || d.from.size() != d.up.size())))
			return "a distortion with the wrong size";
		if (!std::all_of(d.up.begin(), d.up.end(), isNumber) || !std::all_of(d.read.begin(), d.read.end(), isNumber) || !std::all_of(d.from.begin(), d.from.end(), isNumber))
			return "a distortion with something that is not a number";
		if (!d.read.empty())
			return d.matrix == MATRIX_ALL ? "a distortion that adds needs one matrix" : nullptr;
		auto isUnit = [](const std::vector<float>& direction)
		{
			double size = 0;
			for (float value : direction)
				size += (double)value * value;
			return std::fabs(size - 1) <= 1e-3;
		};
		if (!d.from.empty() && (d.rank != 1 || !isUnit(d.up) || !isUnit(d.from)))
			return "the two directions of a route have to have size 1";
		return d.rank != 1 || !isUnit(d.up) ? "a direction to remove has to have size 1" : nullptr;
	}

	// The rules of the compiler, for a circuit written in C++.
	inline bool CheckCircuit(const Circuit& circuit, std::string& error)
	{
		error.clear();
		std::vector<Action> all = ListActions(circuit);
		if (!circuit.loose.empty())
			error = WritePiece(circuit.loose[0].piece) + " is changed but never proved";
		else if (all.empty() && !IsSteady(circuit))
			error = "the circuit changes nothing";
		all.insert(all.end(), circuit.always.begin(), circuit.always.end());
		for (const Distortion& distortion : circuit.distortions)
			if (const char* wrong = CheckDistortion(distortion))
				error = "layer " + std::to_string(distortion.layer) + ": " + wrong;
		for (const Proof& proof : circuit.proofs)
		{
			if (proof.target < -1 || proof.draws > 1000)
				error = "invalid target or more than 1000 draws";
			if (proof.draws < MIN_DRAWS)
				error = "a proof needs at least " + std::to_string(MIN_DRAWS) + " draws";
			if (proof.actions.empty())
				error = "the proof of " + proof.name + " has no piece";
			if (!proof.questions.empty() && proof.questions.size() < MIN_QUESTIONS)
				error = "a proof over questions needs at least " + std::to_string(MIN_QUESTIONS);
			if (proof.questions.empty() != circuit.proofs[0].questions.empty())
				error = "either all the proofs have questions or none has";
			for (size_t i = 0; i < proof.questions.size(); i++)
			{
				if (std::count(proof.questions.begin(), proof.questions.end(), proof.questions[i]) > 1)
					error = "a question is twice in the proof of " + proof.name;
				for (const Kept& other : circuit.kept)
					if (other.question == proof.questions[i])
						error = "a question of the proof of " + proof.name + " is also one to keep";
			}
		}
		if (!circuit.between.empty() && (circuit.between.size() != 2 || circuit.between[0] == circuit.between[1]))
			error = "Between takes two different words";
		for (size_t i = 0; i < all.size(); i++)
		{
			if (!std::isfinite(all[i].strength))
				error = "the strength of " + WritePiece(all[i].piece) + " is not a number";
			else if (all[i].strength == 1)
				error = "strength 1 leaves " + WritePiece(all[i].piece) + " as it is";
			for (size_t j = 0; j < i; j++)
				if (all[i].piece == all[j].piece)
					error = WritePiece(all[i].piece) + " is changed twice";
		}
		if (!error.empty())
			error = circuit.name + ": " + error;
		return error.empty();
	}

	// ---- the compiled file

	inline std::string WriteTokens(const Tokens& tokens)
	{
		std::string out;
		for (int32_t token : tokens)
			out += " " + std::to_string(token);
		return out + "\n";
	}

	inline std::string WriteShort(float value)
	{
		char number[32];
		snprintf(number, sizeof(number), "%.9g", (double)value);
		return number;
	}

	// 8 letters for each number, its own bits: nothing is lost on the way.
	inline std::string WriteBits(const std::vector<float>& values)
	{
		const char* letters = "0123456789abcdef";
		std::string out;
		out.reserve(values.size() * 8);
		for (float value : values)
		{
			uint32_t bits;
			memcpy(&bits, &value, 4);
			for (int shift = 28; shift >= 0; shift -= 4)
				out += letters[bits >> shift & 15];
		}
		return out;
	}

	inline bool ReadBits(const std::string& text, std::vector<float>& values)
	{
		if (text.empty() || text.size() % 8)
			return false;
		values.resize(text.size() / 8);
		for (size_t i = 0; i < values.size(); i++)
		{
			uint32_t bits = 0;
			for (size_t k = i * 8; k < i * 8 + 8; k++)
			{
				int digit = text[k] >= '0' && text[k] <= '9' ? text[k] - '0' : text[k] >= 'a' && text[k] <= 'f' ? text[k] - 'a' + 10 : -1;
				if (digit < 0)
					return false;
				bits = bits << 4 | (uint32_t)digit;
			}
			memcpy(&values[i], &bits, 4);
		}
		return true;
	}

	inline std::string WriteCircuit(const Circuit& circuit)
	{
		std::string out = "circuit " + circuit.name + "\n";
		if (!circuit.between.empty())
			out += "between" + WriteTokens(circuit.between);
		if (circuit.stop >= 0)
			out += "stop " + std::to_string(circuit.stop) + "\n";
		for (const Action& action : circuit.always)
			out += "always " + WritePiece(action.piece) + " " + WriteShort(action.strength) + "\n";
		for (const Distortion& d : circuit.distortions)
			out += (!d.from.empty() ? "route " : d.read.empty() ? "remove " : "add ") + std::to_string(d.layer) + " " + MATRIX_NAMES[d.matrix] + " " + WriteShort(d.strength) + " " + std::to_string(d.rank) + " " + WriteBits(d.up) + (d.read.empty() ? "" : " " + WriteBits(d.read)) + (d.from.empty() ? "" : " " + WriteBits(d.from)) + "\n";
		for (const Proof& proof : circuit.proofs)
		{
			out += "prove " + proof.name + " " + std::to_string(proof.draws) + "\n";
			if (proof.target >= 0)
				out += "target " + std::to_string(proof.target) + "\n";
			for (const Action& action : proof.actions)
			{
				out += "last_word " + WritePiece(action.piece) + " " + WriteShort(action.strength) + "\n";
			}
			for (const Tokens& question : proof.questions)
				out += "question" + WriteTokens(question);
		}
		for (const Kept& other : circuit.kept)
			out += "keep " + std::to_string(other.words) + WriteTokens(other.question);
		return out + "end\n";
	}

	// The rest of the line. What is no number stays there, for the reader to refuse.
	inline bool ReadLineTokens(std::istringstream& words, Tokens& tokens)
	{
		for (int32_t token; words >> std::ws && words.peek() != EOF && words >> token;)
			if (token < 0)
				return false;
			else
				tokens.push_back(token);
		return !tokens.empty() && words.eof();
	}

	inline bool ReadAction(std::istringstream& words, Action& action)
	{
		std::string kind;
		words >> kind;
		int found = -1;
		for (int i = 0; i < 3; i++)
			if (kind == KIND_NAMES[i])
				found = i;
		if (found < 0)
			return false;
		action.piece.kind = (PieceKind)found;
		words >> action.piece.layer;
		if (action.piece.kind != PIECE_SHARED && words.peek() == ' ')
			words >> action.piece.index;
		if (words.peek() != ' ') // "0.5" is not the piece 0 with a strength of .5.
			return false;
		words >> action.strength;
		return (bool)words;
	}

	inline bool ReadDistortion(std::istringstream& words, const std::string& what, Distortion& d)
	{
		std::string matrix, up, other;
		if (!(words >> d.layer >> matrix >> d.strength >> d.rank >> up) || !ReadBits(up, d.up) || (what != "remove" && (!(words >> other) || !ReadBits(other, what == "add" ? d.read : d.from))))
			return false;
		for (int i = 0; i < 4; i++)
			if (matrix == MATRIX_NAMES[i])
			{
				d.matrix = (Matrix)i;
				return true;
			}
		return false;
	}

	// All or nothing: with an error `circuits` stays as it was.
	inline bool ReadCircuits(std::istream& in, std::vector<Circuit>& circuits, std::string& error)
	{
		std::vector<Circuit> read;
		bool open = false, first = true;
		int number = 0;
		for (std::string line; std::getline(in, line);)
		{
			number++;
			std::istringstream words(line.substr(0, line.find('#')));
			std::string what, rest;
			if (!(words >> what))
				continue;
			bool good = false;
			if (first)
			{
				int version = 0;
				good = what == "pulse" && words >> version && version == 1;
				first = false;
			}
			else if (what == "circuit" && !open)
			{
				read.emplace_back();
				good = open = (bool)(words >> read.back().name);
			}
			else if (what == "prove" && open)
			{
				Proof proof;
				good = (bool)(words >> proof.name >> proof.draws);
				read.back().proofs.push_back(proof);
			}
			else if (what == "target" && open && !read.back().proofs.empty())
			{
				int32_t& target = read.back().proofs.back().target;
				good = target < 0 && words >> target && target >= 0;
			}
			else if (what == "last_word" && open && !read.back().proofs.empty())
			{
				Action action;
				good = ReadAction(words, action);
				read.back().proofs.back().actions.push_back(action);
			}
			else if (what == "between" && open && read.back().between.empty())
				good = ReadLineTokens(words, read.back().between) && read.back().between.size() == 2;
			else if (what == "stop" && open)
				good = words >> read.back().stop && read.back().stop >= 0;
			else if (what == "always" && open)
			{
				Action action;
				good = ReadAction(words, action);
				read.back().always.push_back(action);
			}
			else if ((what == "remove" || what == "add" || what == "route") && open)
			{
				Distortion distortion;
				good = ReadDistortion(words, what, distortion);
				read.back().distortions.push_back(distortion);
			}
			else if (what == "question" && open && !read.back().proofs.empty())
			{
				read.back().proofs.back().questions.emplace_back();
				good = ReadLineTokens(words, read.back().proofs.back().questions.back());
			}
			else if (what == "keep" && open)
			{
				Kept other;
				good = words >> other.words && other.words > 0 && ReadLineTokens(words, other.question);
				read.back().kept.push_back(other);
			}
			else if (what == "end" && open)
			{
				if (!CheckCircuit(read.back(), error))
					return false;
				good = true;
				open = false;
			}
			words.clear();
			if (!good || words >> rest)
			{
				error = "line " + std::to_string(number) + " is not of a compiled Pulse file: " + line.substr(0, 80);
				return false;
			}
		}
		if (open || read.empty())
		{
			error = open ? "the file ends inside " + read.back().name : "the file has no circuit";
			return false;
		}
		circuits = std::move(read);
		return true;
	}

	// ---- the proof

	// Legacy files keep their requested count. Even one attempt needs 19 controls.
	// Only the tests on tiny models, which seldom have 19 different groups, build with less.
#ifndef PULSE_LEAST_DRAWS
#define PULSE_LEAST_DRAWS 19
#endif
	inline uint32_t DrawCount(const Proof& proof) { return std::max<uint32_t>(PULSE_LEAST_DRAWS, proof.draws); }

	enum Outcome
	{
		OUTCOME_HOLDS,
		OUTCOME_FAILS,
		OUTCOME_UNTESTED, // No fair control in this model, or the pieces did not act on this word.
	};

	// All the numbers are how much the distance between the answer and the runner-up moved.
	struct Verdict
	{
		std::string name, why;
		Outcome outcome = OUTCOME_UNTESTED;
		double together = 0;
		double doses[2] = {};
		std::vector<double> draws, alone, equalPush; // equalPush: each piece alone, with the push of all of them. NAN: it did not act.
		uint32_t acting = 0; // Pieces of the proof that acted on this word.
		int32_t first = -1;  // The word that the text chooses with nothing changed.
		double base = 0;     // The distance with nothing changed.
	};

	inline std::vector<Action> ChangeDose(std::vector<Action> actions, double dose)
	{
		for (Action& action : actions)
			action.strength = (float)(1 + dose * ((double)action.strength - 1));
		return actions;
	}

	inline double GetPush(const Action& action, double size) { return std::fabs((double)action.strength - 1) * size; }

	inline double GetLargest(const std::vector<double>& values)
	{
		double largest = 0;
		for (double value : values)
			largest = std::max(largest, std::fabs(value));
		return largest;
	}

	inline bool IsSameGroup(const Group& a, const Group& b) { return a.size() == b.size() && std::is_permutation(a.begin(), a.end(), b.begin()); }

	// How many times its own size a drawn piece is pushed, to carry the push of the one it replaces.
	template <class Text>
	std::vector<double> GetStretches(Text& text, const Proof& proof, const Group& drawn)
	{
		std::vector<double> stretches;
		for (size_t i = 0; i < drawn.size(); i++)
			stretches.push_back(GetPush(proof.actions[i], GetPieceSize(text, proof.actions[i].piece)) / GetPieceSize(text, drawn[i]));
		return stretches;
	}

	// A fair group not drawn before. A repeated one is no new test, and the proof would promise more than it did.
	// Only sizes decide here, never how much a group moved the answer.
	template <class Text>
	bool DrawNew(Text& text, const Proof& proof, const std::vector<Action>& rest, std::mt19937& random, std::vector<Group>& seen, std::vector<double>& stretches)
	{
		Group group;
		for (const Action& action : proof.actions)
			group.push_back(action.piece);
		for (int i = 0; i < 1000; i++)
		{
			Group drawn;
			if (!DrawPieces(text, group, rest, random, drawn))
				return false;
			if (std::any_of(seen.begin(), seen.end(), [&](const Group& other) { return IsSameGroup(drawn, other); }))
				continue;
			stretches = GetStretches(text, proof, drawn);
			if (std::any_of(stretches.begin(), stretches.end(), [](double stretch) { return !(stretch <= MAX_STRETCH); }))
				continue;
			seen.push_back(drawn);
			return true;
		}
		return false;
	}

	// The same circuit with other pieces in the place of the proved ones, each with the push of the one it replaces.
	template <class Text>
	bool RunDraw(Text& text, const Proof& proof, const std::vector<Action>& rest, std::mt19937& random, std::vector<Group>& seen, double base, double& moved, std::string& why, std::string& error)
	{
		std::vector<double> stretches;
		if (!DrawNew(text, proof, rest, random, seen, stretches))
		{
			why = "only " + std::to_string(seen.size()) + " fair and different groups like this one to draw";
			return true;
		}
		std::vector<Action> actions = rest;
		for (size_t i = 0; i < stretches.size(); i++)
			actions.push_back({ seen.back()[i], (float)(1 + (proof.actions[i].strength < 1 ? -stretches[i] : stretches[i])) });
		if (!ReadMargin(text, actions, moved, error))
			return false;
		moved -= base;
		return true;
	}

	// An engine has a type Text, one text read and stopped before its last word, and gives in its own namespace:
	//	bool OpenText(Engine&, const Tokens&, const std::vector<int32_t>& between, Text&, std::string& error)
	//	bool ReadMargin(Text&, const std::vector<Action>&, double& margin, std::string& error)  no action: untouched
	//	int32_t GetFirstWord(const Text&)                                                       what it chooses untouched
	//	double GetPieceSize(Text&, const Piece&)                                                0: did not act on this word
	//	bool DrawPieces(Text&, const Group&, const std::vector<Action>& rest, std::mt19937&, Group& drawn)
	//	     one for each, like it and in no use here
	//	bool ReadAnswer(Text&, const std::vector<Action>&, uint32_t words, int32_t stop, Tokens& answer, std::string& error)
	//	bool TurnOn(Engine&, const Circuit&, std::string& error)  the distortions and the `always` pieces, for the texts opened next
	//	bool TurnOnStill(Engine&, const Circuit&, std::string& error)  the same matrices as TurnOn, kept in the same way, with nothing changed in them
	//	void TurnOff(Engine&)                                     the model as it was
	//
	// One proof on one text. The rest of the circuit stays on. False: the engine failed; the verdict is not one.
	// needAll: every piece has to act on this word. If not, the ones that act are the ones proved.
	template <class Text>
	bool RunProof(Text& text, const Circuit& circuit, const Proof& proof, bool needAll, std::mt19937& random, Verdict& verdict, std::string& error)
	{
		verdict = Verdict{};
		verdict.name = proof.name;
		std::vector<Action> rest;
		for (const Proof& other : circuit.proofs)
			if (&other != &proof)
				rest.insert(rest.end(), other.actions.begin(), other.actions.end());
		auto withRest = [&](const std::vector<Action>& actions)
		{
			std::vector<Action> all = rest;
			all.insert(all.end(), actions.begin(), actions.end());
			return all;
		};
		double base = 0, margin = 0, energy = 0;
		if (!ReadMargin(text, {}, base, error) || !ReadMargin(text, withRest(proof.actions), margin, error))
			return false;
		verdict.base = base;
		verdict.first = GetFirstWord(text);
		verdict.together = margin - base;
		if (proof.target >= 0)
		{
			Tokens answer;
			if (!ReadAnswer(text, withRest(proof.actions), 1, circuit.stop, answer, error))
				return false;
			if (verdict.first == proof.target || answer != Tokens{ proof.target })
			{
				verdict.outcome = OUTCOME_FAILS;
				verdict.why = verdict.first == proof.target ? "already correct before" : "wrong first token after";
				return true;
			}
		}
		for (int i = 0; i < 2; i++)
		{
			if (!ReadMargin(text, withRest(ChangeDose(proof.actions, DOSES[i])), margin, error))
				return false;
			verdict.doses[i] = margin - base;
		}

		Proof acting = { proof.name, proof.draws, {}, {} };
		for (const Action& action : proof.actions)
		{
			double push = GetPush(action, GetPieceSize(text, action.piece));
			if (push > 0)
				acting.actions.push_back(action);
			energy += push * push;
		}
		verdict.acting = (uint32_t)acting.actions.size();
		for (const Action& action : proof.actions) // To read, not to judge.
		{
			double push = GetPush(action, GetPieceSize(text, action.piece));
			verdict.alone.push_back(NAN);
			verdict.equalPush.push_back(NAN);
			if (!(push > 0))
				continue;
			if (!ReadMargin(text, withRest({ action }), margin, error))
				return false;
			verdict.alone.back() = margin - base;
			if (!ReadMargin(text, withRest(ChangeDose({ action }, std::sqrt(energy) / push)), margin, error))
				return false;
			verdict.equalPush.back() = margin - base;
		}
		if (needAll && acting.actions.size() < proof.actions.size())
		{
			verdict.why = "some of the pieces did not act on this word";
			return true;
		}
		if (!circuit.between.empty() && std::find(circuit.between.begin(), circuit.between.end(), verdict.first) == circuit.between.end())
		{
			verdict.why = "the first choice here is neither of the two words";
			return true;
		}
		if (acting.actions.empty())
		{
			verdict.outcome = OUTCOME_FAILS;
			verdict.why = "none of the pieces acted on this word";
			return true;
		}

		std::vector<Group> seen;
		for (uint32_t i = 0; i < DrawCount(proof); i++)
		{
			double moved = 0;
			if (!RunDraw(text, acting, rest, random, seen, base, moved, verdict.why, error))
				return false;
			if (!verdict.why.empty())
				return true;
			verdict.draws.push_back(moved);
		}
		double bar = GetLargest(verdict.draws);
		verdict.outcome = OUTCOME_FAILS;
		if (!(std::fabs(verdict.together) > bar))
			verdict.why = "a drawn group moved the answer as much";
		else if (verdict.together * verdict.doses[0] <= 0 || verdict.together * verdict.doses[1] <= 0)
			verdict.why = "a small change of strength turns it around";
		else if (!(std::fabs(verdict.doses[0]) > bar) || !(std::fabs(verdict.doses[1]) > bar))
			verdict.why = "with a small change of strength it no longer beats the draws";
		else
			verdict.outcome = OUTCOME_HOLDS;
		return true;
	}

	struct ProofReport
	{
		std::string name;
		std::vector<Verdict> verdicts; // One for each question.
		uint32_t held = 0;             // Questions where it holds, all moved to the same side.
		uint32_t needed = 1;
		Outcome outcome = OUTCOME_UNTESTED;
		double chance = 1; // At most, of an unrelated group passing by luck. It counts on nothing about how alike the questions are.
	};

	struct AnswerReport
	{
		Tokens before, after;
		int32_t changedAt = -1; // First word of the answer that is another. -1: none.
	};

	struct Report
	{
		std::vector<ProofReport> proofs;
		std::vector<AnswerReport> kept;
	};

	inline void JudgeProof(const Proof& proof, ProofReport& report)
	{
		uint32_t count = (uint32_t)report.verdicts.size(), up = 0, down = 0, untested = 0;
		for (const Verdict& verdict : report.verdicts)
		{
			untested += verdict.outcome == OUTCOME_UNTESTED;
			up += verdict.outcome == OUTCOME_HOLDS && verdict.together > 0;
			down += verdict.outcome == OUTCOME_HOLDS && verdict.together < 0;
		}
		report.held = std::max(up, down);
		report.needed = proof.target >= 0 ? count : (uint32_t)std::ceil(MIN_SHARE * count);
		report.outcome = report.held >= report.needed ? OUTCOME_HOLDS : report.held + untested >= report.needed ? OUTCOME_UNTESTED : OUTCOME_FAILS;
		report.chance = std::min(1.0, (double)count / report.needed / (DrawCount(proof) + 1)); // Markov: holds in 1 of draws + 1 questions on average.
	}

	template <class Engine>
	bool ReadKept(Engine& engine, const Circuit& circuit, const std::vector<Action>& actions, Tokens AnswerReport::*side, Report& report, std::string& error)
	{
		report.kept.resize(circuit.kept.size());
		for (size_t i = 0; i < circuit.kept.size(); i++)
		{
			typename Engine::Text open;
			if (!OpenText(engine, circuit.kept[i].question, {}, open, error) || !ReadAnswer(open, actions, circuit.kept[i].words, circuit.stop, report.kept[i].*side, error))
				return false;
		}
		return true;
	}

	// Each proof on its questions, or on `text` if it has none.
	template <class Engine>
	bool RunProofs(Engine& engine, const Circuit& circuit, const Tokens& text, uint32_t seed, Report& report, std::string& error)
	{
		std::mt19937 random(seed);
		for (const Proof& proof : circuit.proofs)
		{
			bool one = proof.questions.empty();
			report.proofs.emplace_back();
			ProofReport& now = report.proofs.back();
			now.name = proof.name;
			for (const Tokens& question : one ? std::vector<Tokens>{ text } : proof.questions)
			{
				typename Engine::Text open;
				now.verdicts.emplace_back();
				if (!OpenText(engine, question, circuit.between, open, error) || !RunProof(open, circuit, proof, one, random, now.verdicts.back(), error))
					return false;
			}
			JudgeProof(proof, now);
		}
		return true;
	}

	// The proofs, with what the circuit leaves in the weights already there, and the answers to keep, without and with all of it.
	// At the end the model is as it was, also after an error.
	// A matrix that a circuit changes leaves its 8 bits for 32, and that alone may change a word. So the answers without the circuit are
	// read with the same matrices in 32 bits: what is other after it is of the circuit.
	template <class Engine>
	bool ProveCircuit(Engine& engine, Circuit& circuit, const Tokens& text, uint32_t seed, Report& report, std::string& error)
	{
		report = Report{};
		circuit.proven = false;
		if (!CheckCircuit(circuit, error))
			return false;
		if (circuit.proofs.empty() && circuit.kept.empty())
		{
			error = circuit.name + " has nothing to prove: no Prove and no Keep";
			return false;
		}
		bool still = !circuit.distortions.empty() && !circuit.kept.empty();
		if (still && !TurnOnStill(engine, circuit, error))
			return false;
		bool read = ReadKept(engine, circuit, {}, &AnswerReport::before, report, error);
		if (still)
			TurnOff(engine);
		if (!read)
			return false;
		if (IsSteady(circuit) && !TurnOn(engine, circuit, error))
			return false;
		bool good = RunProofs(engine, circuit, text, seed, report, error) && ReadKept(engine, circuit, ListActions(circuit), &AnswerReport::after, report, error);
		if (IsSteady(circuit))
			TurnOff(engine);
		if (!good)
			return false;
		bool all = true;
		for (const ProofReport& proof : report.proofs)
			all = all && proof.outcome == OUTCOME_HOLDS;
		for (AnswerReport& now : report.kept)
		{
			if (now.before != now.after)
				now.changedAt = (int32_t)(std::mismatch(now.before.begin(), now.before.end(), now.after.begin(), now.after.end()).first - now.before.begin());
			all = all && now.changedAt < 0;
		}
		circuit.proven = all;
		return true;
	}
}
