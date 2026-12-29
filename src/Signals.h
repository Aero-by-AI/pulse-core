#pragma once
// Signals and rules: the part of a circuit that is decided while the model answers. This file knows no engine.
//
//	signal   how much what leaves a layer points along a direction, from -1 to 1 (the cosine). With several streams, their mean:
//	         it is where the directions of the live-weights are measured
//	rule     when some signals pass their limits (or from the first word of the answer), for how long, and what changes:
//	         the strength of pieces, a push along a direction, the experts of a layer left out, or the end of the thinking or of the answer
//	route    a strength that follows a signal: base + gain * signal
//
// Words are counted from the last word of the question, 0: it is the one that decides the first word of the answer.
// A rule is judged when its last signal is read. In the same word it changes the layers after that one; that layer and the ones
// before it, already done, change from the next word on. A rule that holds in the very word in which it would leave stays, without
// waiting again. What leaves a layer as zeros has the signal 0.

#include <map>

#include "Pulse.h"

namespace Pulse
{
	struct Signal
	{
		uint32_t layer = 0;
		std::vector<float> direction; // [hidden]
	};

	struct Limit
	{
		uint32_t signal = 0;
		bool above = true;
		float value = 0;
	};

	// base + gain * signal. No signal: only the base.
	struct Gain
	{
		float base = 1;
		float gain = 0;
		int32_t signal = -1;
	};

	struct Push
	{
		uint32_t layer = 0;
		Gain strength; // 1: as large as what enters the experts of the layer.
		std::vector<float> direction;
	};

	enum StopKind
	{
		STOP_NOTHING,
		STOP_THINKING,
		STOP_ANSWER,
	};

	inline constexpr const char* STOP_NAMES[] = { "nothing", "thinking", "answer" };

	struct Rule
	{
		std::vector<Limit> when; // All of them. None: from the first word of the answer.
		uint32_t wait = 0;       // Words between the moment it holds and the first change.
		uint32_t last = 1;       // Words with the whole strength, counted again while it holds. 0: to the end.
		uint32_t fade = 0;       // Words of the way out, weaker and weaker.
		bool once = false;       // Only the first time that it holds.
		std::vector<std::pair<Piece, Gain>> scales;
		std::vector<Push> pushes;
		std::vector<uint32_t> skips; // Layers without experts.
		StopKind stop = STOP_NOTHING;
		Tokens stopWords;            // What is written to stop. The first one is the mark that it has already ended.
		int32_t opens = -1;          // STOP_THINKING: the word that opens it. While it is not open there is nothing to stop. -1: it is open.
	};

	struct Rules
	{
		std::vector<Signal> signals;
		std::vector<Rule> list;
	};

	inline void ListSignals(const Rule& rule, std::vector<int32_t>& used)
	{
		used.clear();
		for (const Limit& limit : rule.when)
			used.push_back((int32_t)limit.signal);
		for (const auto& [piece, strength] : rule.scales)
			used.push_back(strength.signal);
		for (const Push& push : rule.pushes)
			used.push_back(push.strength.signal);
		used.erase(std::remove(used.begin(), used.end(), -1), used.end());
	}

	// The layer where the rule is judged: that of its last signal. -1: before the first layer.
	inline int32_t GetJudgeLayer(const Rules& rules, const Rule& rule)
	{
		std::vector<int32_t> used;
		ListSignals(rule, used);
		int32_t layer = -1;
		for (int32_t signal : used)
			layer = std::max(layer, (int32_t)rules.signals[(size_t)signal].layer);
		return layer;
	}

	inline bool CheckGain(const Gain& strength) { return std::isfinite(strength.base) && std::isfinite(strength.gain) && (strength.signal >= 0 || strength.gain == 0); }

	inline const char* CheckRule(const Rules& rules, const Rule& rule)
	{
		std::vector<int32_t> used;
		ListSignals(rule, used);
		for (int32_t signal : used)
			if (signal < 0 || (size_t)signal >= rules.signals.size())
				return "a rule uses a signal that does not exist";
		if (rule.scales.empty() && rule.pushes.empty() && rule.skips.empty() && rule.stop == STOP_NOTHING)
			return "a rule changes nothing";
		if ((rule.stop == STOP_NOTHING) != rule.stopWords.empty())
			return "a stop needs the words it writes";
		if (rule.opens >= 0 && rule.stop != STOP_THINKING)
			return "only the thinking has a word that opens it";
		if (rule.last == 0 && rule.fade)
			return "a rule that never ends does not fade";
		for (const Limit& limit : rule.when)
			if (!std::isfinite(limit.value))
				return "a limit is not a number";
		for (size_t i = 0; i < rule.scales.size(); i++)
		{
			const Gain& strength = rule.scales[i].second;
			if (!CheckGain(strength) || (strength.gain == 0 && strength.base == 1))
				return "a rule leaves a piece as it is";
			for (size_t j = 0; j < i; j++)
				if (rule.scales[i].first == rule.scales[j].first)
					return "a rule changes a piece twice";
		}
		for (const Push& push : rule.pushes)
			if (!CheckGain(push.strength) || (push.strength.gain == 0 && push.strength.base == 0) || push.direction.empty())
				return "a push without strength or direction";
		return nullptr;
	}

	inline bool CheckRules(const Rules& rules, std::string& error)
	{
		error.clear();
		for (const Signal& signal : rules.signals)
		{
			double size = 0;
			for (float value : signal.direction)
				size += (double)value * value;
			if (!(std::fabs(size - 1) < 1e-3))
				error = "the direction of a signal has to have size 1";
		}
		for (const Rule& rule : rules.list)
			if (const char* wrong = CheckRule(rules, rule))
				error = wrong;
		return error.empty();
	}

	// ---- while the model answers

	struct RuleState
	{
		int64_t begun = -1; // The word in which it held for the first time of this turn. -1: at rest.
		int64_t held = -1;  // The last one in which it held.
		bool spent = false; // A `once` that has already gone.
	};

	// What the rules do in the word being read. The engine asks for these numbers and applies them.
	struct SignalRun
	{
		const Rules* rules = nullptr;
		std::vector<float> values; // Of each signal, in the last word it was read.
		std::vector<RuleState> states;
		std::vector<double> weights;                  // Of each rule: 0 at rest, 1 whole.
		std::vector<std::vector<float>> scales, pushes; // [rule][item]: the strength now.
		std::vector<std::vector<bool>> skips;
		std::vector<std::vector<float>> laterScales, laterPushes; // For the layers that were already done.
		std::vector<std::vector<bool>> laterSkips;
		int64_t word = -1;
		std::vector<bool> stopped; // [StopKind]: it already ended by itself or by a rule.
		Tokens forced;             // To be written before the model chooses again.
	};

	inline void StartSignals(SignalRun& run, const Rules& rules)
	{
		run = SignalRun{};
		run.rules = &rules;
		run.values.assign(rules.signals.size(), 0.0f);
		run.states.assign(rules.list.size(), RuleState{});
		run.weights.assign(rules.list.size(), 0.0);
		for (const Rule& rule : rules.list)
		{
			run.scales.emplace_back(rule.scales.size(), 1.0f);
			run.pushes.emplace_back(rule.pushes.size(), 0.0f);
			run.skips.emplace_back(rule.skips.size(), false);
		}
		run.laterScales = run.scales;
		run.laterPushes = run.pushes;
		run.laterSkips = run.skips;
		run.stopped.assign(3, false);
		for (const Rule& rule : rules.list)
			if (rule.opens >= 0)
				run.stopped[STOP_THINKING] = true;
	}

	// How strong the rule is in this word, from 0 to 1.
	inline double TimeRule(const Rule& rule, RuleState& state, bool holds, int64_t word)
	{
		if (holds && !state.spent)
		{
			if (state.begun < 0)
				state.begun = word;
			state.held = word;
			state.spent = rule.once;
		}
		if (state.begun < 0 || word < state.begun + (int64_t)rule.wait)
			return 0;
		if (rule.last == 0)
			return 1;
		int64_t over = word - std::max(state.held, state.begun + (int64_t)rule.wait) - (int64_t)rule.last; // 0: the first word past the whole ones.
		if (over < 0)
			return 1;
		if (over < (int64_t)rule.fade)
			return 1 - (double)(over + 1) / ((double)rule.fade + 1);
		state.begun = -1;
		return 0;
	}

	inline float GetStrength(const SignalRun& run, const Gain& strength)
	{
		return strength.signal < 0 ? strength.base : strength.base + strength.gain * run.values[(size_t)strength.signal];
	}

	inline void JudgeRule(SignalRun& run, size_t r, int32_t layer)
	{
		const Rule& rule = run.rules->list[r];
		bool holds = !rule.when.empty() || run.word == 0;
		for (const Limit& limit : rule.when)
			holds = holds && (limit.above ? run.values[limit.signal] > limit.value : run.values[limit.signal] < limit.value);
		double weight = run.weights[r] = TimeRule(rule, run.states[r], holds, run.word);

		for (size_t i = 0; i < rule.scales.size(); i++)
		{
			float strength = weight == 1 ? GetStrength(run, rule.scales[i].second) : (float)(1 + (GetStrength(run, rule.scales[i].second) - 1) * weight);
			run.laterScales[r][i] = strength;
			if ((int32_t)rule.scales[i].first.layer > layer)
				run.scales[r][i] = strength;
		}
		for (size_t i = 0; i < rule.pushes.size(); i++)
		{
			float strength = (float)(GetStrength(run, rule.pushes[i].strength) * weight);
			run.laterPushes[r][i] = strength;
			if ((int32_t)rule.pushes[i].layer > layer)
				run.pushes[r][i] = strength;
		}
		for (size_t i = 0; i < rule.skips.size(); i++)
		{
			run.laterSkips[r][i] = weight > 0;
			if ((int32_t)rule.skips[i] > layer)
				run.skips[r][i] = weight > 0;
		}
		if (rule.stop != STOP_NOTHING && weight > 0 && !run.stopped[rule.stop] && !run.stopped[STOP_ANSWER])
		{
			run.stopped[rule.stop] = true;
			run.forced = rule.stopWords;
		}
	}

	// Before the first layer of a word of the answer.
	inline void BeginWord(SignalRun& run)
	{
		run.word++;
		run.scales = run.laterScales;
		run.pushes = run.laterPushes;
		run.skips = run.laterSkips;
		for (size_t r = 0; r < run.rules->list.size(); r++)
			if (GetJudgeLayer(*run.rules, run.rules->list[r]) < 0)
				JudgeRule(run, r, -1);
	}

	inline bool NeedsLayer(const Rules& rules, uint32_t layer)
	{
		return std::any_of(rules.signals.begin(), rules.signals.end(), [&](const Signal& signal) { return signal.layer == layer; });
	}

	// leaving: what the layer left for the next one, the sum or the mean of the streams (the size does not count).
	inline void ReadLayer(SignalRun& run, uint32_t layer, const std::vector<float>& leaving)
	{
		if (!NeedsLayer(*run.rules, layer))
			return;
		double size = 0;
		for (float value : leaving)
			size += (double)value * value;
		size = std::sqrt(size);
		for (size_t s = 0; s < run.values.size(); s++)
		{
			const Signal& signal = run.rules->signals[s];
			if (signal.layer != layer)
				continue;
			double along = 0;
			for (size_t i = 0; i < leaving.size(); i++)
				along += (double)leaving[i] * signal.direction[i];
			run.values[s] = size > 0 ? (float)(along / size) : 0.0f;
		}
		for (size_t r = 0; r < run.rules->list.size(); r++)
			if (GetJudgeLayer(*run.rules, run.rules->list[r]) == (int32_t)layer)
				JudgeRule(run, r, (int32_t)layer);
	}

	inline bool SkipsLayer(const SignalRun& run, uint32_t layer)
	{
		for (size_t r = 0; r < run.skips.size(); r++)
			for (size_t i = 0; i < run.skips[r].size(); i++)
				if (run.skips[r][i] && run.rules->list[r].skips[i] == layer)
					return true;
		return false;
	}

	// block: what the experts of the layer wrote. entering: what they read, which gives the push its size.
	inline void AddPushes(const SignalRun& run, uint32_t layer, const std::vector<float>& entering, std::vector<float>& block)
	{
		double size = -1;
		for (size_t r = 0; r < run.pushes.size(); r++)
			for (size_t i = 0; i < run.pushes[r].size(); i++)
			{
				const Push& push = run.rules->list[r].pushes[i];
				if (push.layer != layer || run.pushes[r][i] == 0)
					continue;
				if (size < 0)
				{
					size = 0;
					for (float value : entering)
						size += (double)value * value;
					size = std::sqrt(size);
				}
				for (size_t k = 0; k < block.size(); k++)
					block[k] += (float)(run.pushes[r][i] * size * push.direction[k]);
			}
	}

	// Any word, of the question or of the answer: does it open or close the thinking?
	inline void HearWord(SignalRun& run, int32_t word)
	{
		for (const Rule& rule : run.rules->list)
			if (rule.stop == STOP_THINKING && (word == rule.stopWords[0] || (rule.opens >= 0 && word == rule.opens)))
				run.stopped[STOP_THINKING] = word == rule.stopWords[0];
	}

	// The word that is written: the one the model chose, or the ones of a stop.
	inline int32_t TakeWord(SignalRun& run, int32_t chosen)
	{
		int32_t word = chosen;
		if (!run.forced.empty())
		{
			word = run.forced[0];
			run.forced.erase(run.forced.begin());
		}
		HearWord(run, word);
		for (const Rule& rule : run.rules->list) // What ended by itself needs no stop.
			if (rule.stop == STOP_ANSWER && word == rule.stopWords[0])
				run.stopped[STOP_ANSWER] = true;
		return word;
	}

	// ---- the lines of the compiled file. They go inside a circuit, the signals first.

	inline std::string WriteGain(const Gain& strength)
	{
		return WriteShort(strength.base) + (strength.signal < 0 ? "" : " " + WriteShort(strength.gain) + " " + std::to_string(strength.signal));
	}

	inline std::string WriteRules(const Rules& rules)
	{
		std::string out;
		for (const Signal& signal : rules.signals)
			out += "signal " + std::to_string(signal.layer) + " " + WriteBits(signal.direction) + "\n";
		for (const Rule& rule : rules.list)
		{
			out += "rule " + std::to_string(rule.wait) + " " + std::to_string(rule.last) + " " + std::to_string(rule.fade) + (rule.once ? " once\n" : " again\n");
			for (const Limit& limit : rule.when)
				out += "when " + std::to_string(limit.signal) + (limit.above ? " above " : " below ") + WriteShort(limit.value) + "\n";
			for (const auto& [piece, strength] : rule.scales)
				out += "scale " + WritePiece(piece) + " " + WriteGain(strength) + "\n";
			for (const Push& push : rule.pushes)
				out += "push " + std::to_string(push.layer) + " " + WriteBits(push.direction) + " " + WriteGain(push.strength) + "\n";
			for (uint32_t layer : rule.skips)
				out += "skip " + std::to_string(layer) + "\n";
			if (rule.stop != STOP_NOTHING)
				out += std::string("end_of ") + STOP_NAMES[rule.stop] + (rule.stop == STOP_THINKING ? " " + std::to_string(rule.opens) : "") + WriteTokens(rule.stopWords);
		}
		return out;
	}

	inline bool ReadGain(std::istream& words, Gain& strength)
	{
		if (!(words >> strength.base))
			return false;
		if (!(words >> strength.gain))
		{
			strength.gain = 0;
			bool ended = words.eof();
			words.clear();
			return ended;
		}
		return (bool)(words >> strength.signal) && strength.signal >= 0;
	}

	// One line. False: it is not a line of rules, or it is wrong; then `error` says why.
	inline bool ReadRuleLine(const std::string& line, Rules& rules, bool& mine, std::string& error)
	{
		std::istringstream words(line);
		std::string kind, text, rest;
		words >> kind;
		static const char* const KINDS[] = { "signal", "rule", "when", "scale", "push", "skip", "end_of" };
		mine = std::any_of(std::begin(KINDS), std::end(KINDS), [&](const char* name) { return kind == name; });
		if (!mine)
			return false;
		bool good = false;
		Rule* rule = rules.list.empty() ? nullptr : &rules.list.back();
		if (kind == "signal")
		{
			Signal signal;
			good = (bool)(words >> signal.layer >> text) && ReadBits(text, signal.direction) && !rule;
			rules.signals.push_back(signal);
		}
		else if (kind == "rule")
		{
			Rule made;
			good = (bool)(words >> made.wait >> made.last >> made.fade >> text) && (text == "once" || text == "again");
			made.once = text == "once";
			rules.list.push_back(made);
		}
		else if (!rule)
			error = "'" + kind + "' before any rule";
		else if (kind == "when")
		{
			Limit limit;
			good = (bool)(words >> limit.signal >> text >> limit.value) && (text == "above" || text == "below");
			limit.above = text == "above";
			rule->when.push_back(limit);
		}
		else if (kind == "scale")
		{
			Piece piece;
			Gain strength;
			words >> text >> piece.layer;
			for (PieceKind name : { PIECE_HEAD, PIECE_EXPERT, PIECE_SHARED })
				if (text == KIND_NAMES[name])
				{
					piece.kind = name;
					good = true;
				}
			if (piece.kind != PIECE_SHARED && words.peek() == ' ')
				words >> piece.index;
			good = good && words.peek() == ' ' && ReadGain(words, strength);
			rule->scales.push_back({ piece, strength });
		}
		else if (kind == "push")
		{
			Push push;
			good = (bool)(words >> push.layer >> text) && ReadBits(text, push.direction) && ReadGain(words, push.strength);
			rule->pushes.push_back(push);
		}
		else if (kind == "skip")
		{
			uint32_t layer = 0;
			good = (bool)(words >> layer);
			rule->skips.push_back(layer);
		}
		else
		{
			words >> text;
			for (StopKind name : { STOP_THINKING, STOP_ANSWER })
				if (text == STOP_NAMES[name] && rule->stop == STOP_NOTHING)
				{
					rule->stop = name;
					good = true;
				}
			if (rule->stop == STOP_THINKING)
				good = good && words >> rule->opens && rule->opens >= -1;
			for (int32_t token; words >> token;)
				rule->stopWords.push_back(token);
			good = good && words.eof() && std::all_of(rule->stopWords.begin(), rule->stopWords.end(), [](int32_t token) { return token >= 0; });
			words.clear();
		}
		words >> rest;
		if ((!good || !rest.empty()) && error.empty())
			error = "not a line of rules: " + line.substr(0, 60);
		return error.empty();
	}

	// ---- a circuit with everything: what Pulse.h knows and its rules

	struct RuledCircuit
	{
		Circuit circuit; // Empty, only with the name and what to keep, if all it has are rules.
		Rules rules;
	};

	inline bool HasOnlyRules(const Circuit& circuit) { return ListActions(circuit).empty() && !IsSteady(circuit); }

	inline bool CheckRuled(const RuledCircuit& ruled, std::string& error)
	{
		if (!CheckRules(ruled.rules, error) || (!(HasOnlyRules(ruled.circuit) && !ruled.rules.list.empty()) && !CheckCircuit(ruled.circuit, error)))
			return false;
		for (const Action& action : ListActions(ruled.circuit))
			for (const Rule& rule : ruled.rules.list)
				for (const auto& [piece, strength] : rule.scales)
					if (piece == action.piece)
						error = ruled.circuit.name + ": " + WritePiece(piece) + " has a proof that would not count the rule that also changes it";
		return error.empty();
	}

	// The lines of the rules are taken out, and ReadCircuits reads the rest as it always did.
	inline bool ReadRuledCircuits(std::istream& in, std::vector<RuledCircuit>& circuits, std::string& error)
	{
		error.clear();
		std::vector<std::string> lines;
		std::vector<Rules> rules;
		std::vector<bool> lonely; // Only rules: ReadCircuits would find it empty, so it gets a piece that leaves again.
		size_t firstRule = 0;
		bool open = false, others = false;
		for (std::string line; std::getline(in, line);)
		{
			std::string bare = line.substr(0, line.find('#')), kind;
			std::istringstream(bare) >> kind;
			lines.push_back(line);
			if (kind == "circuit")
			{
				rules.emplace_back();
				lonely.push_back(false);
				open = true;
				others = false;
			}
			others = others || kind == "prove" || kind == "always" || kind == "remove" || kind == "add";
			Rules outside;
			bool mine = false, any = open && !(rules.back().list.empty() && rules.back().signals.empty());
			if (!ReadRuleLine(bare, open ? rules.back() : outside, mine, error) && mine)
			{
				error = "line " + std::to_string(lines.size()) + ": " + error;
				return false;
			}
			if (mine && !open)
			{
				error = "line " + std::to_string(lines.size()) + ": a rule outside a circuit";
				return false;
			}
			if (mine)
				lines.back().clear();
			if (mine && !any)
				firstRule = lines.size() - 1;
			if (kind == "end" && open)
			{
				open = false;
				lonely.back() = !others && !rules.back().list.empty();
				if (lonely.back())
					lines[firstRule] = "always shared 0 0";
			}
		}
		std::string rest;
		for (const std::string& line : lines)
			rest += line + "\n";
		std::istringstream stream(rest);
		std::vector<Circuit> read;
		error.clear();
		if (!ReadCircuits(stream, read, error))
			return false;
		std::vector<RuledCircuit> made;
		for (size_t i = 0; i < read.size(); i++)
		{
			made.push_back({ read[i], rules[i] });
			if (lonely[i])
				made.back().circuit.always.clear();
			if (!CheckRuled(made.back(), error))
				return false;
		}
		circuits = std::move(made);
		return true;
	}

	// The rules of another circuit after the ones already there.
	inline void AddRules(Rules& all, const Rules& more)
	{
		int32_t before = (int32_t)all.signals.size();
		all.signals.insert(all.signals.end(), more.signals.begin(), more.signals.end());
		for (Rule rule : more.list)
		{
			for (Limit& limit : rule.when)
				limit.signal += (uint32_t)before;
			for (auto& [piece, strength] : rule.scales)
				strength.signal += strength.signal < 0 ? 0 : before;
			for (Push& push : rule.pushes)
				push.strength.signal += push.strength.signal < 0 ? 0 : before;
			all.list.push_back(rule);
		}
	}
}
