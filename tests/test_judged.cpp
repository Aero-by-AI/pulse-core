// The verdict kept in the file of a circuit, and the file whole when the disk fails.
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
	g_reads -= g_reads > 0;
	return syscall(SYS_read, file, to, size);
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
			// The end may be told right after the last letter: then the file was read whole, and the verdict goes in.
			bool done = saved && now == text + WriteJudgedLine(fresh[0]), untouched = !saved && !error.empty() && now == text;
			Check("the failure was made", g_hits > 0 || done, name);
			Check("done or untouched", then && g_hits ? untouched : done || untouched, name + " reads: " + std::to_string(now.size()) + " of " + std::to_string(text.size()) + " letters left");
			Check("nothing beside", !std::filesystem::exists(file + ".new"), name);
		}
#endif
	std::filesystem::remove(file);
}

int main(int count, char** words)
{
	std::string folder = count > 1 ? words[1] : ".";
	std::filesystem::create_directories(folder);
	TestFile(folder);
	printf("%d of %d passed\n", g_checks - g_failures, g_checks);
	return g_failures != 0;
}
