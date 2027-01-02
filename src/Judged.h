#pragma once
// What the proof said of a circuit, kept in its own file. One line for each circuit and model, after the circuits; who does not know it skips
// it as a comment:
//     # judged NAME SUM proven|refused MODEL.gguf
// SUM is of the circuit as it was proved: a line changed after the proof makes the verdict worth nothing.

#include <cstdio>
#include <cstdlib>
#include <filesystem>
#include <fstream>

#include "Signals.h"

namespace Pulse
{
	struct Judged
	{
		std::string name;
		uint64_t sum = 0;
		bool proven = false;
		std::string model; // The name of its file, which may have spaces.
	};

	// FNV-1a over the lines of the circuit, as this library writes them: spaces and comments do not count. A proof that runs more draws
	// than the circuit asks counts them too: a verdict from when it ran fewer is not the one of now. `asWritten` leaves them out.
	inline uint64_t SumCircuit(const RuledCircuit& ruled, bool asWritten = false)
	{
		std::string text = WriteCircuit(ruled.circuit) + WriteRules(ruled.rules);
		for (const Proof& proof : ruled.circuit.proofs)
			if (!asWritten && DrawCount(proof) != proof.draws)
				text += "draws " + std::to_string(DrawCount(proof)) + "\n";
		uint64_t sum = 14695981039346656037ull;
		for (char letter : text)
			sum = (sum ^ (uint8_t)letter) * 1099511628211ull;
		return sum;
	}

	inline bool ReadJudgedLine(std::string line, Judged& judged)
	{
		if (!line.empty() && line.back() == '\r')
			line.pop_back();
		std::istringstream words(line);
		std::string mark, kind, sum, verdict;
		if (!(words >> mark >> kind >> judged.name >> sum >> verdict) || mark != "#" || kind != "judged" || sum.size() != 16 || (verdict != "proven" && verdict != "refused"))
			return false;
		char* end = nullptr;
		judged.sum = std::strtoull(sum.c_str(), &end, 16);
		judged.proven = verdict == "proven";
		std::getline(words >> std::ws, judged.model);
		return !*end && !judged.model.empty();
	}

	inline std::string WriteJudgedLine(const Judged& judged)
	{
		char sum[24];
		snprintf(sum, sizeof(sum), "%016llx", (unsigned long long)judged.sum);
		return "# judged " + judged.name + " " + sum + (judged.proven ? " proven " : " refused ") + judged.model + "\n";
	}

	inline std::vector<Judged> ReadJudged(const std::string& file)
	{
		std::vector<Judged> all;
		std::ifstream in(file, std::ios::binary);
		Judged judged;
		for (std::string line; std::getline(in, line);)
			if (ReadJudgedLine(line, judged))
				all.push_back(judged);
		return all;
	}

	// The whole file or nothing. Not every system tells a failed read from the end of the file, so the size has to match too.
	inline bool ReadWhole(const std::string& file, std::string& text)
	{
		std::error_code wrong;
		uintmax_t size = std::filesystem::file_size(file, wrong);
		std::ifstream in(file, std::ios::binary);
		if (wrong || !in)
			return false;
		text.resize((size_t)size);
		in.read(&text[0], (std::streamsize)size);
		return in && in.peek() == std::char_traits<char>::eof() && !in.bad();
	}

	// The new verdicts take the place of the ones of the same circuit in the same model. The rest of the file stays as it is, letter by letter.
	inline bool SaveJudged(const std::string& file, const std::vector<Judged>& fresh, std::string& error)
	{
		std::string whole, text;
		if (!ReadWhole(file, whole) || whole.empty())
		{
			error = "cannot read " + file + " to write the verdict in it";
			return false;
		}
		std::istringstream in(whole);
		for (std::string line; std::getline(in, line);)
		{
			Judged old;
			bool mine = ReadJudgedLine(line, old) && std::any_of(fresh.begin(), fresh.end(), [&](const Judged& judged) { return judged.name == old.name && judged.model == old.model; });
			if (!mine)
				text += line + "\n";
		}
		for (const Judged& judged : fresh)
			text += WriteJudgedLine(judged);
		std::string beside = file + ".new"; // A stop in the middle leaves the circuit whole.
		std::ofstream out(beside, std::ios::binary);
		out << text;
		out.close();
		std::error_code wrong;
		if (out)
			std::filesystem::rename(beside, file, wrong);
		if (!out || wrong)
		{
			std::remove(beside.c_str());
			error = "the verdict could not be written in " + file;
			return false;
		}
		return true;
	}

	// Why this circuit, in this model, does not count as proven. Empty: it was proved here, just as it is.
	inline std::string FindDoubt(const std::vector<Judged>& all, const RuledCircuit& ruled, const std::string& model)
	{
		uint64_t sum = SumCircuit(ruled), written = SumCircuit(ruled, true);
		std::string doubt = "never proved";
		bool here = false; // What was said in this model counts more than in the others.
		for (const Judged& judged : all)
		{
			if (judged.name != ruled.circuit.name)
				continue;
			if (judged.model == model && judged.sum == sum)
				return judged.proven ? "" : "refused by its proof";
			if (judged.model == model && judged.sum == written)
				return judged.proven ? "proved with fewer draws than now needed" : "refused by its proof";
			if (judged.model == model)
				doubt = "changed after its proof";
			else if (!here)
				doubt = (judged.proven ? "proved only in " : "never proved here, and refused in ") + judged.model;
			here = here || judged.model == model;
		}
		return doubt;
	}
}
