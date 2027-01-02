// The verdict kept in the file of a circuit: what makes it worth nothing, and the file whole when the disk fails.
//     g++ -std=c++17 tests/test_judged.cpp -o test_judged && ./test_judged [FOLDER]
#include <cstdio>

#include "../src/Judged.h"

#ifdef __linux__
#include <cerrno>
#include <sys/syscall.h>
#include <unistd.h>

// In the place of the one of the system: after `g_reads` more reads the file seems to end (0) or the disk fails (-1).
static int g_reads = -1, g_then = 0, g_hits = 0;
extern "C" ssize_t read(int file, void* to, size_t size)
{
	if (g_reads == 0)
	{
		g_hits++;
		errno = EIO;
		return g_then;
	}
	if (g_reads < 0)
		return syscall(SYS_read, file, to, size);
	g_reads--; // In small pieces, so that the failure comes in the middle of the file.
	return syscall(SYS_read, file, to, size < 8000 ? size : 8000);
}
#endif

using namespace Pulse;

static int g_checks = 0, g_failures = 0;

static void Check(const char* name, bool good, const std::string& told = "")
{
	g_checks++;
	if (good)
		return;
	g_failures++;
	printf("FAIL %s %s\n", name, told.c_str());
}

static std::string ReadAll(const std::string& file)
{
	std::ifstream in(file, std::ios::binary);
	std::ostringstream text;
	text << in.rdbuf();
	return text.str();
}

static void WriteAll(const std::string& file, const std::string& text)
{
	std::ofstream(file, std::ios::binary) << text;
}

static RuledCircuit MakeProved(uint32_t draws)
{
	RuledCircuit made;
	made.circuit = MakeCircuit("Made");
	Scale(made.circuit, { Head(0, 1) }, 0);
	Prove(made.circuit, { Head(0, 1) }, Random(draws));
	return made;
}

// The sum of the files written when the proof ran only the draws that the circuit asks.
static uint64_t SumLines(const RuledCircuit& ruled)
{
	uint64_t sum = 14695981039346656037ull;
	for (char letter : WriteCircuit(ruled.circuit) + WriteRules(ruled.rules))
		sum = (sum ^ (uint8_t)letter) * 1099511628211ull;
	return sum;
}

static void TestDraws()
{
	RuledCircuit few = MakeProved(5), enough = MakeProved(19), many = MakeProved(99);
	auto ask = [](const RuledCircuit& ruled, uint64_t sum, bool proven)
	{
		std::vector<Judged> all(1);
		all[0].name = "Made", all[0].sum = sum, all[0].proven = proven, all[0].model = "m";
		return FindDoubt(all, ruled, "m");
	};
	std::string told = ask(few, SumLines(few), true);
	Check("proved with 5", told == "proved with fewer draws than now needed", told);
	Check("refused with 5", ask(few, SumLines(few), false) == "refused by its proof");
	Check("5 asked, 19 made", ask(few, SumCircuit(few), true).empty());
	Check("19", SumCircuit(enough) == SumLines(enough) && ask(enough, SumLines(enough), true).empty());
	Check("99", SumCircuit(many) == SumLines(many));
	Check("another circuit", ask(few, SumLines(enough), true) == "changed after its proof");
}

static void TestFile(const std::string& folder)
{
	std::string file = folder + "/judged.circuit", error;
	std::string text = WriteCircuit(MakeProved(19).circuit);
	while (text.size() < 200000)
		text += "# a line of comment, only to make the file longer than one read\n";
	std::vector<Judged> fresh = { { "Made", 7, true, "a model.gguf" } };
	WriteAll(file, text);
	Check("saved", SaveJudged(file, fresh, error) && ReadAll(file) == text + WriteJudgedLine(fresh[0]), error);
	fresh[0].proven = false;
	Check("in the place of the old one", SaveJudged(file, fresh, error) && ReadAll(file) == text + WriteJudgedLine(fresh[0]), error);
	WriteAll(file, text + "# no end of line");
	Check("last line with no end", SaveJudged(file, fresh, error) && ReadAll(file) == text + "# no end of line\n" + WriteJudgedLine(fresh[0]), error);
	WriteAll(file, "");
	Check("empty", !SaveJudged(file, fresh, error) && ReadAll(file).empty());
	Check("missing", !SaveJudged(folder + "/none.circuit", fresh, error) && !std::filesystem::exists(folder + "/none.circuit"));
#ifdef __linux__
	for (int then : { -1, 0 })
		for (int reads : { 0, 1, 3 })
		{
			WriteAll(file, text);
			error.clear();
			g_hits = 0, g_then = then, g_reads = reads;
			bool saved = SaveJudged(file, fresh, error);
			g_reads = -1;
			std::string now = ReadAll(file), name = (then ? "disk fails after " : "ends after ") + std::to_string(reads);
			Check("the failure was made", g_hits > 0, name);
			Check("whole after a failure", now == text, name + " reads: " + std::to_string(now.size()) + " of " + std::to_string(text.size()) + " letters left");
			Check("the failure is told", !saved && !error.empty(), name);
			Check("nothing beside", !std::filesystem::exists(file + ".new"), name);
		}
#endif
	std::filesystem::remove(file);
}

int main(int count, char** words)
{
	std::string folder = count > 1 ? words[1] : ".";
	std::filesystem::create_directories(folder);
	TestDraws();
	TestFile(folder);
	printf("%d of %d passed\n", g_checks - g_failures, g_checks);
	return g_failures != 0;
}
