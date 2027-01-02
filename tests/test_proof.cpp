// Pulse.h alone: the file format, the C++ words and the judgement of the proof, on an invented engine whose answer is known.
//
// test_proof FILE.circuit [FILE.circuit ...]     each one has to come back equal after reading and writing

#include <fstream>
#include <map>

#include "../src/Pulse.h"

static int g_failures = 0, g_checks = 0;

static void Check(const char* name, bool good)
{
	g_checks++;
	g_failures += !good;
	if (!good)
		printf("FAIL %s\n", name);
}

namespace Pulse
{
	// Layer 0 holds the answer; the others are the draws. Each piece adds effect * (strength - 1).
	struct FakeText
	{
		std::map<uint32_t, double> effects, sizes; // By index, all experts of layer 0.
		double drawnEffect = 0.1, drawnSize = 1;
		uint32_t drawable = 100;
		bool oddSmall = false; // Half of the pieces to draw are too small.
		bool turns = false; // The answer goes back if the push passes 1.
		bool broken = false;
		int32_t first = 1;
		Tokens said = { 5, 6, 7, 8, 9 };
		int changesAt = -1; // With the circuit on, the word of the answer that is another.
		std::vector<std::vector<Action>> asked;
	};

	inline bool ReadMargin(FakeText& text, const std::vector<Action>& actions, double& margin, std::string& error)
	{
		text.asked.push_back(actions);
		margin = 10;
		for (const Action& action : actions)
		{
			double push = (double)action.strength - 1;
			double effect = action.piece.layer == 0 ? text.effects[action.piece.index] : text.drawnEffect;
			margin += effect * (text.turns && action.piece.layer == 0 && std::fabs(push) > 1.1 ? -push : push);
		}
		error = "broken";
		return !text.broken;
	}

	// The texts by their first number.
	struct FakeEngine
	{
		using Text = FakeText;
		std::map<int32_t, FakeText> texts;
		std::vector<std::vector<int32_t>> between; // What was asked, one for each text opened.
		std::vector<int> in;                       // For each text opened, how many circuits were in the weights.
		std::vector<bool> stills;                  // For each text opened, whether the one that is in changes nothing.
		int now = 0;
		bool still = false;
		bool refuses = false;
	};

	inline bool OpenText(FakeEngine& engine, const Tokens& tokens, const std::vector<int32_t>& between, FakeText& text, std::string& error)
	{
		error = "no such text";
		if (tokens.empty() || !engine.texts.count(tokens[0]))
			return false;
		engine.between.push_back(between);
		engine.in.push_back(engine.now);
		engine.stills.push_back(engine.still);
		text = engine.texts[tokens[0]];
		error.clear();
		return true;
	}

	inline bool TurnOn(FakeEngine& engine, const Circuit&, std::string& error)
	{
		error = engine.refuses ? "refused" : "";
		engine.now += !engine.refuses;
		return !engine.refuses;
	}

	inline bool TurnOnStill(FakeEngine& engine, const Circuit& circuit, std::string& error)
	{
		engine.still = TurnOn(engine, circuit, error);
		return engine.still;
	}

	inline void TurnOff(FakeEngine& engine)
	{
		engine.now--;
		engine.still = false;
	}

	inline int32_t GetFirstWord(const FakeText& text) { return text.first; }

	inline bool ReadAnswer(FakeText& text, const std::vector<Action>& actions, uint32_t words, int32_t stop, Tokens& answer, std::string&)
	{
		answer.clear();
		for (size_t i = 0; i < text.said.size() && answer.size() < words && (answer.empty() || answer.back() != stop); i++)
			answer.push_back(!actions.empty() && (int)i == text.changesAt ? 99 : text.said[i]);
		return true;
	}

	inline double GetPieceSize(FakeText& text, const Piece& piece) { return piece.layer == 0 ? text.sizes[piece.index] : text.oddSmall && piece.index % 2 ? 0.01 : text.drawnSize; }

	inline bool DrawPieces(FakeText& text, const Group& group, const std::vector<Action>&, std::mt19937& random, Group& drawn)
	{
		drawn.clear();
		for (size_t i = 0; i < group.size(); i++)
			drawn.push_back(Expert(1 + (uint32_t)i, random() % text.drawable));
		return text.drawable > 1;
	}
}

using namespace Pulse;

static Circuit MakeTwo(float strength)
{
	Group key = { Expert(0, 1), Expert(0, 2) };
	Circuit circuit = MakeCircuit("Two");
	Scale(circuit, key, strength);
	Prove(circuit, key, Random(5));
	return circuit;
}

static bool ProveOne(FakeText text, Circuit& circuit, std::vector<Verdict>& verdicts, std::string& error, Report* whole = nullptr)
{
	FakeEngine engine;
	engine.texts[1] = text;
	Report report;
	bool good = ProveCircuit(engine, circuit, { 1 }, 7, report, error);
	verdicts.clear();
	for (const ProofReport& proof : report.proofs)
		verdicts.push_back(proof.verdicts.empty() ? Verdict{} : proof.verdicts[0]);
	if (whole)
		*whole = report;
	return good;
}

static Verdict Judge(FakeText text, Circuit circuit, bool& proven, double* chance = nullptr)
{
	std::vector<Verdict> verdicts;
	std::string error;
	Report report;
	Check("runs", ProveOne(text, circuit, verdicts, error, &report));
	proven = circuit.proven;
	if (chance)
		*chance = report.proofs[0].chance;
	return verdicts.empty() ? Verdict{} : verdicts[0];
}

static bool Near(double a, double b) { return std::fabs(a - b) < 1e-5; }

static void TestJudgement()
{
	bool proven = false;
	FakeText text;
	text.effects = { { 1, 3 }, { 2, 1 } };
	text.sizes = { { 1, 1 }, { 2, 2 } };
	double chance = 0;
	Verdict v = Judge(text, MakeTwo(0), proven, &chance);
	Check("holds", v.outcome == OUTCOME_HOLDS && proven && v.why.empty());
	Check("together", Near(v.together, -4) && Near(v.doses[0], -3.2) && Near(v.doses[1], -4.8));
	Check("alone", v.alone.size() == 2 && Near(v.alone[0], -3) && Near(v.alone[1], -1));
	Check("equal push", Near(v.equalPush[0], -3 * std::sqrt(5.0)) && Near(v.equalPush[1], -std::sqrt(5.0) / 2));
	Check("draws", v.draws.size() == 19 && Near(v.draws[0], -0.3)); // 0.1 each, stretched by 1 and by 2.
	Check("chance", Near(chance, 1.0 / 20) && v.acting == 2 && v.first == 1 && Near(v.base, 10));
	Circuit aimed = MakeTwo(0);
	aimed.proofs[0].target = 99;
	aimed.proofs[0].draws = 39;
	FakeText corrected = text;
	corrected.changesAt = 0;
	Check("wrong after", Judge(text, aimed, proven).outcome == OUTCOME_FAILS && !proven);
	Check("corrected on second attempt", Judge(corrected, aimed, proven, &chance).draws.size() == 39 && proven && Near(chance, 1.0 / 40));
	corrected.first = 99;
	Check("right before", Judge(corrected, aimed, proven).outcome == OUTCOME_FAILS && !proven);
	FakeEngine many;
	many.texts[1] = corrected;
	corrected.first = 1;
	many.texts[2] = many.texts[3] = many.texts[4] = corrected;
	aimed.proofs[0].questions = { { 1 }, { 2 }, { 3 }, { 4 } };
	Report targeted;
	std::string message;
	Check("each target must improve", ProveCircuit(many, aimed, {}, 7, targeted, message) && !aimed.proven && targeted.proofs[0].held == 3);
	many.texts[1] = corrected;
	Check("all corrected", ProveCircuit(many, aimed, {}, 7, targeted, message) && aimed.proven);
	std::istringstream saved("pulse 1\n" + WriteCircuit(aimed));
	std::vector<Circuit> loaded;
	std::string reason;
	Check("target round trip", ReadCircuits(saved, loaded, reason) && loaded[0].proofs[0].target == 99);
	v = Judge(text, MakeTwo(2), proven); // Stronger instead of off: the draws go the same way.
	Check("stronger", v.outcome == OUTCOME_HOLDS && Near(v.together, 4) && Near(v.draws[0], 0.3));

	FakeText strong = text;
	strong.drawnEffect = 1.5; // The draws move 4.5, more than the circuit.
	v = Judge(strong, MakeTwo(0), proven);
	Check("draw wins", v.outcome == OUTCOME_FAILS && !proven && v.why.find("drawn") != std::string::npos);
	strong.drawnEffect = 1.2; // 3.6: under the 4 of the circuit and over the 3.2 of the weaker dose.
	v = Judge(strong, MakeTwo(0), proven);
	Check("weaker dose", v.outcome == OUTCOME_FAILS && !proven && v.why.find("no longer") != std::string::npos);
	FakeText turning = text;
	turning.turns = true;
	v = Judge(turning, MakeTwo(0), proven);
	Check("turns", v.outcome == OUTCOME_FAILS && !proven && v.why.find("turns it around") != std::string::npos);

	FakeText small = text;
	small.drawnSize = 0.4; // The second would need 5 times its size.
	v = Judge(small, MakeTwo(0), proven);
	Check("small draws", v.outcome == OUTCOME_UNTESTED && !proven);
	small.drawnSize = 0.5; // Exactly the limit.
	Check("limit", Judge(small, MakeTwo(0), proven).outcome == OUTCOME_HOLDS);
	small.oddSmall = true; // Drawn again until it is fair.
	v = Judge(small, MakeTwo(0), proven);
	Check("draws again", v.outcome == OUTCOME_HOLDS && v.draws.size() == 19 && Near(GetLargest(v.draws), 0.6));
	FakeText few = text;
	few.drawable = 1;
	Check("no draws", Judge(few, MakeTwo(0), proven).outcome == OUTCOME_UNTESTED && !proven);
	few.drawable = 2; // Two for each of the two: only 4 different groups.
	v = Judge(few, MakeTwo(0), proven);
	Check("repeated draws", v.outcome == OUTCOME_UNTESTED && !proven && v.why == "only 4 fair and different groups like this one to draw");
	FakeText absent = text;
	absent.sizes[2] = 0;
	v = Judge(absent, MakeTwo(0), proven);
	Check("absent", v.outcome == OUTCOME_UNTESTED && !proven && std::isnan(v.alone[1]) && !std::isnan(v.alone[0]));
	FakeText still = text;
	still.effects.clear();
	still.drawnEffect = 0;
	Check("nothing moves", Judge(still, MakeTwo(0), proven).outcome == OUTCOME_FAILS && !proven);
	FakeText broken = text;
	broken.broken = true;
	Circuit circuit = MakeTwo(0);
	circuit.proven = true;
	std::vector<Verdict> verdicts;
	std::string error;
	Check("engine error", !ProveOne(broken, circuit, verdicts, error) && !circuit.proven && error == "broken");
}

// Two proofs: while one runs the other stays on, also in the draws.
static void TestRest()
{
	FakeText text;
	text.effects = { { 1, 3 }, { 2, 2 } };
	text.sizes = { { 1, 1 }, { 2, 1 } };
	Circuit circuit = MakeCircuit("Rest");
	Scale(circuit, { Expert(0, 1), Expert(0, 2) }, 0);
	Prove(circuit, { Expert(0, 1) }, Random(5), "first");
	std::string error;
	Check("loose", !CheckCircuit(circuit, error) && error == "Rest: expert 0 2 is changed but never proved");
	Prove(circuit, { Expert(0, 2) }, Random(6), "second");
	std::vector<Verdict> verdicts;
	Check("both", ProveOne(text, circuit, verdicts, error) && verdicts.size() == 2 && verdicts[1].draws.size() == 19);
	Check("rest on", Near(verdicts[0].together, -5) && Near(verdicts[0].draws[0], -2.1) && Near(verdicts[1].draws[0], -3.1));
	Check("proven", circuit.proven);
	Scale(circuit, { Expert(0, 3) }, 0);
	Check("changed after", !circuit.proven);
	text.effects[2] = 0; // One that holds nothing brings the circuit down.
	Circuit other = MakeCircuit("Other");
	Scale(other, { Expert(0, 1), Expert(0, 2) }, 0);
	Prove(other, { Expert(0, 2) }, Random(5));
	Prove(other, { Expert(0, 1) }, Random(5));
	Check("one falls", ProveOne(text, other, verdicts, error) && !other.proven && verdicts[0].outcome == OUTCOME_FAILS && verdicts[1].outcome == OUTCOME_HOLDS);
}

// Many questions: 3 of each 4 have to hold, all to the same side.
static void TestQuestions()
{
	FakeText good, bad, back, away, absent, half;
	good.effects = { { 1, 3 }, { 2, 1 } };
	good.sizes = { { 1, 1 }, { 2, 2 } };
	bad = back = away = absent = half = good;
	bad.drawnEffect = 1.5;
	back.effects = { { 1, -3 }, { 2, -1 } };
	away.first = 3;
	absent.sizes.clear();
	half.sizes[2] = 0;
	auto prove = [](const std::vector<FakeText>& texts, bool between, bool& proven, FakeEngine* used = nullptr)
	{
		FakeEngine engine;
		std::vector<Tokens> questions;
		for (size_t i = 0; i < texts.size(); i++)
		{
			engine.texts[(int32_t)i] = texts[i];
			questions.push_back({ (int32_t)i, 4 });
		}
		Group key = { Expert(0, 1), Expert(0, 2) };
		Circuit circuit = MakeCircuit("Many");
		if (between)
			Between(circuit, 1, 2);
		Scale(circuit, key, 0);
		Prove(circuit, key, Random(5), "key", questions);
		Report report;
		std::string error;
		Check("runs questions", ProveCircuit(engine, circuit, {}, 7, report, error) && report.proofs.size() == 1 && report.proofs[0].verdicts.size() == texts.size());
		proven = circuit.proven;
		if (used)
			*used = engine;
		return report.proofs[0];
	};
	bool proven = false;
	FakeEngine used;
	ProofReport r = prove({ good, good, good, good }, true, proven, &used);
	Check("all hold", r.outcome == OUTCOME_HOLDS && proven && r.held == 4 && r.needed == 3 && Near(r.chance, 4.0 / 3 / 20));
	Check("the two words", used.between.size() == 4 && used.between[3] == std::vector<int32_t>({ 1, 2 }));
	r = prove({ good, bad, good, good }, true, proven);
	Check("3 of 4", r.outcome == OUTCOME_HOLDS && proven && r.held == 3 && r.verdicts[1].outcome == OUTCOME_FAILS);
	r = prove({ good, bad, bad, good }, true, proven);
	Check("2 of 4", r.outcome == OUTCOME_FAILS && !proven && r.held == 2);
	r = prove({ good, good, good, bad, bad }, true, proven);
	Check("3 of 5", r.outcome == OUTCOME_FAILS && r.needed == 4 && !proven);
	r = prove({ good, back, good, back }, true, proven);
	Check("two sides", r.outcome == OUTCOME_FAILS && !proven && r.held == 2 && r.verdicts[1].outcome == OUTCOME_HOLDS);
	r = prove({ back, back, back, good }, true, proven);
	Check("the other side", r.outcome == OUTCOME_HOLDS && proven && r.held == 3);
	r = prove({ good, away, away, good }, true, proven);
	Check("no dispute there", r.outcome == OUTCOME_UNTESTED && !proven && r.verdicts[1].outcome == OUTCOME_UNTESTED && r.verdicts[1].why.find("neither") != std::string::npos);
	r = prove({ good, away, away, good }, false, proven);
	Check("any words", r.outcome == OUTCOME_HOLDS && proven);
	r = prove({ good, absent, absent, good }, true, proven);
	Check("acts in no word", r.outcome == OUTCOME_FAILS && !proven && r.verdicts[1].acting == 0);
	r = prove({ good, half, good, good }, true, proven);
	Check("half acts", r.outcome == OUTCOME_HOLDS && r.verdicts[1].acting == 1 && Near(r.verdicts[1].draws[0], -0.1) && std::isnan(r.verdicts[1].alone[1]));
}

static void TestKept()
{
	FakeText text;
	text.effects = { { 1, 3 }, { 2, 1 } };
	text.sizes = { { 1, 1 }, { 2, 2 } };
	auto keep = [&](int changesAt, uint32_t words, int32_t stop, Report& report)
	{
		FakeEngine engine;
		engine.texts[1] = engine.texts[2] = text;
		engine.texts[2].changesAt = changesAt;
		Circuit circuit = MakeTwo(0);
		Keep(circuit, { 2 }, words);
		circuit.stop = stop;
		std::string error;
		Check("runs kept", ProveCircuit(engine, circuit, { 1 }, 7, report, error) && report.kept.size() == 1 && report.proofs[0].outcome == OUTCOME_HOLDS && engine.between.back().empty());
		return circuit.proven;
	};
	Report report;
	Check("kept", keep(-1, 5, -1, report) && report.kept[0].changedAt == -1 && report.kept[0].before == Tokens({ 5, 6, 7, 8, 9 }));
	Check("not kept", !keep(3, 5, -1, report) && report.kept[0].changedAt == 3 && report.kept[0].after == Tokens({ 5, 6, 7, 99, 9 }));
	Check("changed later", keep(3, 3, -1, report) && report.kept[0].before.size() == 3);
	Check("changed after the end", keep(3, 5, 7, report) && report.kept[0].before == Tokens({ 5, 6, 7 }));
	Check("first word", !keep(0, 1, -1, report) && report.kept[0].changedAt == 0);
}

// What goes in the weights: in for the proofs and for the second reading of the answers to keep, and out at the end.
static void TestSteady()
{
	FakeText text;
	text.effects = { { 1, 3 }, { 2, 1 } };
	text.sizes = { { 1, 1 }, { 2, 2 } };
	FakeEngine engine;
	engine.texts[1] = engine.texts[2] = text;
	Report report;
	std::string error;
	Circuit circuit = MakeTwo(0);
	Remove(circuit, 3, { 3, 4 }, 1);
	Keep(circuit, { 2 }, 5);
	Check("steady", ProveCircuit(engine, circuit, { 1 }, 7, report, error) && circuit.proven && engine.in == std::vector<int>({ 1, 1, 1 }) && engine.stills == std::vector<bool>({ true, false, false }) && engine.now == 0);
	Check("size one", Near(circuit.distortions[0].up[0], 0.6) && Near(circuit.distortions[0].up[1], 0.8));
	Remove(circuit, 3, { 3, 4 }, 1);
	Check("distort needs a new proof", !circuit.proven);
	circuit.proven = true;
	ScaleAlways(circuit, { Head(1, 1) }, 0);
	Check("always needs a new proof", !circuit.proven);
	engine.texts[1].broken = true;
	Check("out after an error", !ProveCircuit(engine, circuit, { 1 }, 7, report, error) && engine.now == 0 && !circuit.proven);
	engine.texts[1].broken = false;
	engine.refuses = true;
	Check("does not go in", !ProveCircuit(engine, circuit, { 1 }, 7, report, error) && error == "refused" && engine.now == 0);
	engine.refuses = false;
	Circuit bare = MakeCircuit("Bare");
	ScaleAlways(bare, { Head(1, 1) }, 0);
	Check("nothing to prove", CheckCircuit(bare, error) && !ProveCircuit(engine, bare, { 1 }, 7, report, error) && error.find("nothing to prove") != std::string::npos);
	Keep(bare, { 2 }, 5);
	Check("only keep", ProveCircuit(engine, bare, {}, 7, report, error) && bare.proven && report.proofs.empty() && report.kept.size() == 1);
	Check("no matrix, nothing to hold still", engine.in[engine.in.size() - 2] == 0 && engine.in.back() == 1);
}

static void TestRules()
{
	auto refuse = [](const char* name, const Circuit& circuit, const char* part)
	{
		std::string error;
		Check(name, !CheckCircuit(circuit, error) && error.find(part) != std::string::npos);
	};
	refuse("empty", MakeCircuit("Empty"), "changes nothing");
	refuse("one", MakeTwo(1), "as it is");
	refuse("nan", MakeTwo(NAN), "not a number");
	Circuit twice = MakeTwo(0);
	Scale(twice, { Expert(0, 1) }, 2);
	Prove(twice, { Expert(0, 1) }, Random(5));
	refuse("twice", twice, "changed twice");
	Circuit few = MakeCircuit("Few");
	Scale(few, { Head(3, 1) }, 0);
	Prove(few, { Head(3, 1) }, Random(4));
	refuse("few draws", few, "at least 5");
	Circuit wrong = MakeTwo(0);
	Prove(wrong, { Head(3, 1) }, Random(5), "ghost");
	refuse("no piece", wrong, "ghost has no piece");
	auto ask = [](const std::vector<Tokens>& questions)
	{
		Circuit circuit = MakeCircuit("Ask");
		Scale(circuit, { Head(3, 1) }, 0);
		Prove(circuit, { Head(3, 1) }, Random(5), "key", questions);
		return circuit;
	};
	std::string error;
	Circuit asked = ask({ { 1 }, { 2 }, { 3 }, { 4 } });
	Check("four questions", CheckCircuit(asked, error));
	refuse("three questions", ask({ { 1 }, { 2 }, { 3 } }), "at least 4");
	refuse("same question", ask({ { 1 }, { 2 }, { 3 }, { 1 } }), "is twice");
	asked.proven = true;
	Keep(asked, { 3 });
	Check("keep needs a new proof", !asked.proven);
	refuse("asked and kept", asked, "also one to keep");
	Circuit mixed = ask({ { 1 }, { 2 }, { 3 }, { 4 } });
	Scale(mixed, { Head(3, 2) }, 0);
	Prove(mixed, { Head(3, 2) }, Random(5));
	refuse("mixed", mixed, "either all the proofs");
	Circuit same = MakeTwo(0);
	same.proven = true;
	Between(same, 4, 4);
	Check("between needs a new proof", !same.proven);
	refuse("same word", same, "two different words");
	auto distort = [](const Distortion& d)
	{
		Circuit circuit = MakeCircuit("Bend");
		Distort(circuit, d);
		return circuit;
	};
	Check("remove", CheckCircuit(distort({ 1, MATRIX_ALL, 1, 1, { 0, 1 }, {} }), error));
	Check("add", CheckCircuit(distort({ 1, MATRIX_SHARED, 1, 2, { 0, 1, 2, 3 }, { 1, 1 } }), error));
	Check("route", CheckCircuit(distort({ 1, MATRIX_ALL, 1, 1, { 0, 1 }, {}, { 1, 0 } }), error));
	refuse("route of another size", distort({ 1, MATRIX_ALL, 1, 1, { 0, 1 }, {}, { 1, 0, 0 } }), "wrong size");
	refuse("route and add", distort({ 1, MATRIX_SHARED, 1, 1, { 0, 1 }, { 1 }, { 1, 0 } }), "wrong size");
	refuse("route not of size 1", distort({ 1, MATRIX_ALL, 1, 1, { 0, 1 }, {}, { 1, 1 } }), "size 1");
	refuse("no strength", distort({ 1, MATRIX_ALL, 0, 1, { 0, 1 }, {} }), "without strength");
	refuse("not of size 1", distort({ 1, MATRIX_ALL, 1, 1, { 1, 1 }, {} }), "size 1");
	refuse("not a number", distort({ 1, MATRIX_ALL, 1, 1, { NAN, 1 }, {} }), "not a number");
	refuse("add to all", distort({ 1, MATRIX_ALL, 1, 1, { 0, 1 }, { 1 } }), "needs one matrix");
	refuse("rank", distort({ 1, MATRIX_SHARED, 1, 2, { 0, 1, 2 }, { 1, 1 } }), "wrong size");
	Circuit both = MakeTwo(0);
	ScaleAlways(both, { Expert(0, 1) }, 2);
	refuse("last word and always", both, "changed twice");
}

static void TestFile(const std::string& path)
{
	std::ifstream file(path);
	std::stringstream whole;
	whole << file.rdbuf();
	std::vector<Circuit> circuits;
	std::string error, back = "pulse 1\n";
	std::istringstream in(whole.str());
	bool read = ReadCircuits(in, circuits, error);
	for (const Circuit& circuit : circuits)
		back += WriteCircuit(circuit);
	Check(path.c_str(), read && back == whole.str());
	if (!read)
		printf("%s\n", error.c_str());
}

static void TestBadFiles()
{
	const std::string good = "pulse 1\ncircuit A\nprove key 5\nlast_word expert 3 7 0\nlast_word shared 2 0.5\nend\n";
	auto reads = [](const std::string& text)
	{
		std::vector<Circuit> circuits(3);
		std::string error;
		std::istringstream in(text);
		bool read = ReadCircuits(in, circuits, error);
		return read ? circuits.size() == 1 : circuits.size() == 3 && !error.empty() ? false : throw std::string("half read");
	};
	auto change = [&](const std::string& from, const std::string& to)
	{
		std::string text = good;
		return text.replace(text.find(from), from.size(), to);
	};
	Check("good", reads(good));
	Check("comments", reads("# made by hand\n\n" + good));
	const char* bad[][2] = { { "pulse 1", "pulse 2" }, { "pulse 1\n", "" }, { "end\n", "" }, { "expert 3 7 0", "expert 3 7" }, { "expert 3 7 0", "expert 3 7 0 9" }, { "expert", "neuron" },
		{ "prove key 5", "prove key 2" }, { "prove key 5\n", "" }, { "circuit A\n", "" }, { "circuit A", "circuit A\ncircuit B" }, { "7 0", "7 1" }, { "0.5", "x" } };
	for (auto& pair : bad)
		Check(pair[0], !reads(change(pair[0], pair[1])));
	Check("nothing", !reads(""));
	const std::string bent = "pulse 1\ncircuit A\nalways head 2 1 0.5\nremove 3 all -1.5 1 3f19999a3f4ccccd\nadd 4 ssm 1 1 3f8000003f800000 3f800000\nend\n";
	Check("good distortions", reads(bent));
	const std::string way = "pulse 1\ncircuit A\nroute 3 all 0.5 1 000000003f800000 3f80000000000000\nend\n";
	std::vector<Circuit> routed;
	std::istringstream stream(way);
	std::string why;
	Circuit made = MakeCircuit("A");
	Route(made, 3, { 2, 0 }, { 0, 5 }, 0.5f);
	Check("route file", ReadCircuits(stream, routed, why) && "pulse 1\n" + WriteCircuit(routed[0]) == way && "pulse 1\n" + WriteCircuit(made) == way);
	Check("route with one side", !reads("pulse 1\ncircuit A\nroute 3 all 0.5 1 000000003f800000\nend\n"));
	const char* broken[][2] = { { "all -1.5", "none -1.5" }, { "all -1.5", "all" }, { "3f19999a3f4ccccd", "3f19999a3f4cccc" }, { "3f19999a3f4ccccd", "3F19999A3F4CCCCD" }, { "3f19999a3f4ccccd", "3f800000" "3f800000" }, { "3f19999a3f4ccccd", "3f19999a3f4ccccd 3f800000" },
		{ " 3f800000\nend", "\nend" }, { "add 4 ssm", "add 4 all" }, { "always head 2 1 0.5", "always head 2 0.5" }, { "always head 2 1 0.5", "always head 2 1 1" } };
	for (auto& pair : broken)
	{
		std::string text = bent;
		Check(pair[1], !reads(text.replace(text.find(pair[0]), std::string(pair[0]).size(), pair[1])));
	}
	const std::string asked = "pulse 1\ncircuit A\nbetween 4 9\nstop 2\nprove key 5\nlast_word expert 3 7 0\nquestion 1 5\nquestion 1 6\nquestion 1 7\nquestion 1 8\nkeep 3 1 9\nend\n";
	Check("good questions", reads(asked));
	const char* worse[][2] = { { "between 4 9", "between 4" }, { "between 4 9", "between 4 9 1" }, { "between 4 9", "between 4 4" }, { "between 4 9", "between 4 9\nbetween 4 9" }, { "stop 2", "stop" }, { "stop 2", "stop -2" }, { "question 1 5", "question" },
		{ "question 1 5", "question 1 x" }, { "question 1 5", "question 1 -5" }, { "question 1 5", "question 1 5.5" }, { "question 1 5\n", "" }, { "question 1 5", "question 1 6" }, { "keep 3 1 9", "keep 0 1 9" }, { "keep 3 1 9", "keep 3" }, { "keep 3 1 9", "keep 3 1 5" } };
	for (auto& pair : worse)
	{
		std::string text = asked;
		Check(pair[1], !reads(text.replace(text.find(pair[0]), std::string(pair[0]).size(), pair[1])));
	}
}

int main(int argc, char** argv)
{
	TestJudgement();
	TestRest();
	TestQuestions();
	TestKept();
	TestSteady();
	TestRules();
	TestBadFiles();
	for (int i = 1; i < argc; i++)
		TestFile(argv[i]);
	printf("%d of %d passed\n", g_checks - g_failures, g_checks);
	return g_failures != 0;
}
