// Signals.h alone, without an engine: the time of a rule against a table written by hand, what changes in which word, the stops and the file.
//
// test_rules FILE.circuit [FILE.circuit ...]     each one has to come back equal after reading and writing

#include <fstream>

#include "../src/Judged.h"

using namespace Pulse;

static int g_failures = 0, g_checks = 0;

static void Check(const std::string& name, bool good, const std::string& more = "")
{
	g_checks++;
	g_failures += !good;
	if (!good)
		printf("FAIL %s %s\n", name.c_str(), more.c_str());
}

// One signal in layer 5 of a model of 2 numbers: `value` is its cosine in each word.
static void GiveWord(SignalRun& run, float value)
{
	BeginWord(run);
	for (uint32_t layer = 0; layer < 10; layer++)
		ReadLayer(run, layer, { value * 7, std::sqrt(1 - value * value) * 7 });
}

static Rules MakeRules(uint32_t wait, uint32_t last, uint32_t fade, bool once)
{
	Rules rules;
	rules.signals.push_back({ 5, { 1, 0 } });
	Rule rule;
	rule.when.push_back({ 0, true, 0.5f });
	rule.wait = wait, rule.last = last, rule.fade = fade, rule.once = once;
	rule.scales.push_back({ Head(6, 0), { 0, 0, -1 } });
	rules.list.push_back(rule);
	return rules;
}

// held: 1 where the signal passes the limit. wanted: the weight in quarters, so that 3 letters of a fade of 3 are 3 2 1.
static void TestTime()
{
	struct Case
	{
		const char* name;
		uint32_t wait, last, fade;
		bool once;
		const char* held;
		const char* wanted;
	};
	const Case cases[] = {
		{ "only while it holds", 0, 1, 0, false, "0110010", "0440040" },
		{ "lasts", 0, 3, 0, false, "0100000", "0444000" },
		{ "is counted again", 0, 3, 0, false, "0101000", "0444440" },
		{ "fades", 0, 1, 3, false, "0100000", "0432100" },
		{ "comes back in the fade", 0, 1, 3, false, "0100100", "0432432" },
		{ "waits", 2, 1, 0, false, "0100000", "0004000" },
		{ "waits and holds", 2, 1, 0, false, "1111100", "0044400" },
		{ "waits again", 2, 1, 0, false, "1000100", "0040004" },
		{ "holds in the word it would leave", 2, 1, 0, false, "1001000", "0044000" },
		{ "holds a word after it left", 2, 1, 0, false, "1000100", "0040004" },
		{ "once", 0, 2, 0, true, "0111011", "0440000" },
		{ "once and fades", 1, 1, 3, true, "1111111", "0432100" },
		{ "to the end", 1, 0, 0, false, "0100000", "0044444" },
		{ "never", 0, 5, 3, false, "0000000", "0000000" },
	};
	for (const Case& one : cases)
	{
		Rules rules = MakeRules(one.wait, one.last, one.fade, one.once);
		SignalRun run;
		StartSignals(run, rules);
		std::string got;
		for (const char* p = one.held; *p; p++)
		{
			GiveWord(run, *p == '1' ? 0.75f : 0.25f);
			got += (char)('0' + (int)std::lround(run.weights[0] * 4));
			Check("strength follows the weight", std::fabs(run.scales[0][0] - (1 - run.weights[0])) < 1e-6);
		}
		Check(one.name, got == one.wanted, got);
	}
	Rules rules = MakeRules(0, 2, 1, false);
	rules.list[0].when.clear();
	SignalRun run;
	StartSignals(run, rules);
	std::string got;
	for (int i = 0; i < 5; i++)
	{
		GiveWord(run, 1);
		got += (char)('0' + (int)std::lround(run.weights[0] * 4));
	}
	Check("from the first word", got == "44200", got);
}

static void TestLimits()
{
	Rules rules = MakeRules(0, 1, 0, false);
	rules.signals.push_back({ 7, { 0, 1 } });
	rules.list[0].when = { { 0, true, 0.5f }, { 1, false, 0.7f } }; // Both: above in one, below in the other.
	rules.list[0].scales = { { Head(7, 0), { 0, 0, -1 } }, { Head(8, 0), { 0, 0, -1 } } };
	SignalRun run;
	StartSignals(run, rules);
	Check("judged at the last signal", GetJudgeLayer(rules, rules.list[0]) == 7);
	GiveWord(run, 0.6f); // The other is 0.8.
	Check("one is not enough", run.weights[0] == 0);
	GiveWord(run, 0.9f); // The other is 0.436.
	Check("both", run.weights[0] == 1 && run.scales[0][1] == 0);
	Check("the layer of the signal waits a word", run.scales[0][0] == 1);
	GiveWord(run, 0.6f);
	Check("and leaves a word later", run.scales[0][0] == 0 && run.scales[0][1] == 1);
	GiveWord(run, 0.6f);
	Check("both out", run.scales[0][0] == 1 && run.scales[0][1] == 1);
	Rules edge = MakeRules(0, 1, 0, false);
	edge.list[0].when[0].value = 1;
	StartSignals(run, edge);
	GiveWord(run, 1);
	Check("the limit itself does not pass", run.weights[0] == 0);
}

static void TestRoute()
{
	Rules rules = MakeRules(0, 0, 0, false);
	Rule& rule = rules.list[0];
	rule.when.clear();
	rule.scales = { { Head(8, 1), { 1, -2, 0 } } };
	rule.pushes = { { 6, { 0.1f, 0.5f, 0 }, { 0.6f, 0.8f } } };
	rule.skips = { 9 };
	SignalRun run;
	StartSignals(run, rules);
	for (float value : { 0.25f, -0.5f, 1.0f })
	{
		GiveWord(run, value);
		Check("follows the signal", std::fabs(run.scales[0][0] - (1 - 2 * value)) < 1e-5 && std::fabs(run.pushes[0][0] - (0.1f + 0.5f * value)) < 1e-5);
		std::vector<float> block = { 1, 2 };
		AddPushes(run, 6, { 3, 4 }, block); // Size 5.
		Check("push", std::fabs(block[0] - (1 + 5 * 0.6 * run.pushes[0][0])) < 1e-5 && std::fabs(block[1] - (2 + 5 * 0.8 * run.pushes[0][0])) < 1e-5);
		block = { 1, 2 };
		AddPushes(run, 5, { 3, 4 }, block);
		Check("only in its layer", block == std::vector<float>({ 1, 2 }) && SkipsLayer(run, 9) && !SkipsLayer(run, 8));
	}
	// Of the layer of the signal and of the one after it: the second changes in the same word, the first a word later.
	Rules late = MakeRules(0, 1, 0, false);
	late.list[0].scales.clear();
	late.list[0].pushes = { { 5, { 0.5f, 0, -1 }, { 1, 0 } }, { 6, { 0.5f, 0, -1 }, { 1, 0 } } };
	late.list[0].skips = { 5, 6 };
	SignalRun other;
	StartSignals(other, late);
	std::string got;
	for (float value : { 0.0f, 1.0f, 0.0f, 0.0f })
	{
		GiveWord(other, value);
		got += std::string(other.pushes[0][0] ? "1" : "0") + (other.pushes[0][1] ? "1" : "0") + (SkipsLayer(other, 5) ? "1" : "0") + (SkipsLayer(other, 6) ? "1" : "0") + " ";
	}
	Check("push and skip of the same layer wait a word", got == "0000 0101 1010 0000 ", got);
	std::vector<float> zero = { 0, 0 };
	ReadLayer(run, 5, zero);
	Check("nothing to read", run.values[0] == 0);
}

static void TestStops()
{
	Rules rules = MakeRules(0, 1, 0, false);
	rules.list[0].scales.clear();
	rules.list[0].stop = STOP_THINKING;
	rules.list[0].stopWords = { 40, 41 };
	auto say = [&](std::vector<float> values, Tokens chosen)
	{
		SignalRun run;
		StartSignals(run, rules);
		Tokens said;
		for (size_t i = 0; i < values.size(); i++)
		{
			GiveWord(run, values[i]);
			said.push_back(TakeWord(run, chosen[i]));
		}
		return said;
	};
	Check("nothing to stop", say({ 0, 0, 0 }, { 1, 2, 3 }) == Tokens({ 1, 2, 3 }));
	Check("stops once", say({ 0, 1, 1, 1, 1 }, { 1, 2, 3, 4, 5 }) == Tokens({ 1, 40, 41, 4, 5 }));
	Check("it had already ended", say({ 0, 0, 1, 1 }, { 1, 40, 3, 4 }) == Tokens({ 1, 40, 3, 4 }));
	Rule end;
	end.when = { { 0, false, -0.5f } };
	end.stop = STOP_ANSWER;
	end.stopWords = { 50 };
	rules.list.push_back(end);
	auto thinks = [&](Tokens question, Tokens chosen)
	{
		Rules both = rules;
		both.list[0].opens = 39;
		both.list[0].last = 0;
		SignalRun run;
		StartSignals(run, both);
		for (int32_t word : question)
			HearWord(run, word);
		Tokens said;
		for (int32_t word : chosen)
		{
			GiveWord(run, 1);
			said.push_back(TakeWord(run, word));
		}
		return said;
	};
	Check("open", thinks({ 7, 39, 8 }, { 1, 2, 3 }) == Tokens({ 40, 41, 3 }));
	Check("closed in the question", thinks({ 39, 40, 41 }, { 1, 2, 3 }) == Tokens({ 1, 2, 3 }));
	Check("an old turn", thinks({ 39, 40, 41, 50, 39 }, { 1, 2, 3 }) == Tokens({ 40, 41, 3 }));
	Check("opened by the model", thinks({ 7 }, { 1, 39, 3, 4, 5 }) == Tokens({ 1, 39, 40, 41, 5 }));
	Check("the answer too", say({ 1, 0, -1, 1 }, { 1, 2, 3, 4 }) == Tokens({ 40, 41, 50, 4 }));
	Check("the answer had already ended", say({ 0, -1 }, { 50, 2 }) == Tokens({ 50, 2 }));
	end.when = rules.list[0].when;
	rules.list = { end, rules.list[0] };
	Check("the end of the answer goes before that of the thinking", say({ 1 }, { 1 }) == Tokens({ 50 }));
}

static bool ReadAll(const std::string& text, Rules& rules, std::string& error)
{
	std::istringstream in(text);
	error.clear();
	for (std::string line; std::getline(in, line);)
	{
		bool mine;
		if (!ReadRuleLine(line, rules, mine, error))
			return false;
	}
	return CheckRules(rules, error);
}

static void TestFile()
{
	Rules rules = MakeRules(2, 8, 4, true);
	rules.signals.push_back({ 7, { 0.6f, -0.8f } });
	rules.list[0].when.push_back({ 1, false, -0.25f });
	rules.list[0].scales.push_back({ Shared(9), { 1, -0.3f, 1 } });
	rules.list[0].scales.push_back({ Expert(9, 200), { 0.1f, 0, -1 } });
	rules.list[0].pushes = { { 8, { 0.1f, 0, -1 }, { 1, 2 } }, { 9, { 0, 0.7f, 0 }, { 3, -4 } } };
	rules.list[0].skips = { 6, 7 };
	Rule end;
	end.last = 0;
	end.stop = STOP_ANSWER;
	end.stopWords = { 50, 7 };
	rules.list.push_back(end);
	end.stop = STOP_THINKING;
	end.opens = 39;
	end.stopWords = { 40, 41 };
	rules.list.push_back(end);
	std::string text = WriteRules(rules), error;
	Rules back;
	Check("reads", ReadAll(text, back, error), error);
	Check("comes back equal", WriteRules(back) == text && back.list.size() == 3 && back.list[2].opens == 39 && back.list[2].stopWords.size() == 2 && back.list[0].when.size() == 2 && back.list[0].scales.size() == 3);
	const char* bad[][2] = { { "signal 5", "signal x" }, { "signal 7 ", "signal 7 0" }, { "once", "twice" }, { "rule 2 8 4", "rule 2 8" }, { "rule 2 8 4", "rule 2 0 4" }, { "above", "over" }, { "when 1", "when 2" }, { "when 1 below -0.25", "when 1 below" },
		{ "scale head", "scale tail" }, { "scale shared 9 1 ", "scale shared 9 " }, { "-0.300000012 1", "-0.300000012" }, { "-0.300000012 1", "-0.300000012 -1" }, { "scale expert 9 200 0.100000001", "scale expert 9 200 1" }, { "scale shared 9", "scale head 6 0" }, { "skip 6", "skip" },
		{ "end_of answer", "end_of nothing" }, { "end_of answer 50 7", "end_of answer" }, { "50 7", "50 x" }, { "50 7", "50 -7" }, { "thinking 39 40 41", "thinking 39" }, { "thinking 39", "thinking -2" }, { "thinking 39 40 41", "thinking" } };
	for (auto& pair : bad)
	{
		std::string other = text;
		size_t at = other.find(pair[0]);
		if (at == std::string::npos)
		{
			Check(std::string("planted ") + pair[0], false);
			continue;
		}
		Rules read;
		Check(pair[1], !ReadAll(other.replace(at, std::string(pair[0]).size(), pair[1]), read, error) && !error.empty());
	}
	Rules read;
	Check("before a rule", !ReadAll("skip 3\n", read, error));
	bool mine = true;
	Check("not mine", !ReadRuleLine("prove key 5", read, mine, error) && !mine);
	for (float& value : rules.signals[0].direction)
		value *= 2;
	Check("a direction that is not of size 1", !CheckRules(rules, error));
	Rules nothing;
	nothing.list.emplace_back();
	Check("changes nothing", !CheckRules(nothing, error));
}

// What the proof said, kept in the file of the circuit.
static void TestJudged()
{
	RuledCircuit ruled;
	ruled.circuit = MakeCircuit("Marked");
	Scale(ruled.circuit, { Head(0, 1) }, 0);
	Prove(ruled.circuit, { Head(0, 1) }, Random(19));
	const std::string file = "judged_test.circuit", text = "pulse 1\n" + WriteCircuit(ruled.circuit) + "# a comment\n";
	std::ofstream(file, std::ios::binary) << text;
	std::string error;
	Check("never", FindDoubt(ReadJudged(file), ruled, "my model.gguf") == "never proved");
	for (bool proven : { false, true, true })
		Check("saves", SaveJudged(file, { { "Marked", SumCircuit(ruled), proven, "my model.gguf" } }, error), error);
	std::vector<Judged> all = ReadJudged(file);
	Check("one for each model", all.size() == 1 && all[0].proven && all[0].model == "my model.gguf");
	Check("proven", FindDoubt(all, ruled, "my model.gguf").empty());
	Check("another model", FindDoubt(all, ruled, "other.gguf") == "proved only in my model.gguf");
	std::ifstream in(file, std::ios::binary);
	std::string now((std::istreambuf_iterator<char>(in)), {});
	in.close();
	Check("the rest of the file stays", now == text + WriteJudgedLine(all[0]));
	std::istringstream again(now);
	std::vector<RuledCircuit> circuits;
	Check("still a circuit", ReadRuledCircuits(again, circuits, error) && circuits.size() == 1, error);
	all[0].proven = false;
	Check("refused", FindDoubt(all, ruled, "my model.gguf") == "refused by its proof");
	ruled.circuit.proofs[0].draws = 20;
	Check("changed", FindDoubt(all, ruled, "my model.gguf") == "changed after its proof");
	Check("no file", !SaveJudged("not_there/x.circuit", all, error) && !error.empty());
	std::remove(file.c_str());
}

// A whole file, with everything a circuit can have. The rules are the last lines before the `end`.
static void TestWhole(const char* path)
{
	std::ifstream file(path, std::ios::binary);
	std::string text((std::istreambuf_iterator<char>(file)), {}), error, back = "pulse 1\n";
	std::istringstream in(text);
	std::vector<RuledCircuit> circuits;
	Check("reads the file", ReadRuledCircuits(in, circuits, error), error);
	for (const RuledCircuit& one : circuits)
	{
		std::string lines = WriteCircuit(one.circuit);
		back += lines.insert(lines.size() - 4, WriteRules(one.rules));
	}
	Check("the file comes back equal", back == text && !circuits.empty(), path);
}

int main(int count, char** paths)
{
	for (int i = 1; i < count; i++)
		TestWhole(paths[i]);
	RuledCircuit marked;
	marked.circuit = MakeCircuit("Marked");
	Scale(marked.circuit, { Head(0, 1) }, 0);
	Prove(marked.circuit, { Head(0, 1) }, Random(19));
	Judged proof;
	Check("read verdict", ReadJudgedLine(WriteJudgedLine({ "Marked", SumCircuit(marked), true, "test model" }), proof));
	Check("missing verdict", !FindDoubt({}, marked, "test model").empty());
	Check("same model", FindDoubt({ proof }, marked, "test model").empty());
	Check("another model", !FindDoubt({ proof }, marked, "other").empty());
	marked.circuit.proofs[0].target = 2;
	Check("changed target", !FindDoubt({ proof }, marked, "test model").empty());
	TestTime();
	TestLimits();
	TestRoute();
	TestStops();
	TestFile();
	TestJudged();
	printf("%d of %d passed\n", g_checks - g_failures, g_checks);
	return g_failures != 0;
}
