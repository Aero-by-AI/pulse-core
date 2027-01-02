"""Pulse, from the command line.

    pulse.py compile PROGRAM.pulse [--model MODEL.gguf] [--directions FOLDER]                   program -> .circuit file
    pulse.py assemble TRACE.jsonl [--rank direct|path] [--take 8] [--strength 0] [--draws 5]    trace of an answer -> program
    pulse.py assemble CASE.json                                                                 case of the Pulse tab of live-weights -> program
--model: whose words they are, if the program has questions, Between, Keep or a stop. The first file is enough; no weight is read.
--directions: where the measured directions (.npy, .npz) are, if the program has a Region.
All of them write to the screen, or to the file of -o."""
import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent / 'compiler'))
import from_case  # noqa: E402
import from_trace  # noqa: E402
import pulse_front  # noqa: E402
from directions import Directions  # noqa: E402
from words import Words  # noqa: E402


def compile_file(path, folder, model):
    words = Words(model) if model else None
    directions = Directions(folder, words and (words.layers, words.hidden)) if folder else None
    plan = pulse_front.compile_program(path.read_text(encoding='utf-8'), directions.names if directions else None)
    for line, message in plan.get('warnings', ()):
        print(f'{path.name}: warning, line {line}: {message}', file=sys.stderr)
    if pulse_front.needs_words(plan) and not words:
        sys.exit(f'{path.name}: no errors, but it has questions, Between, Keep or a stop: say of which model with --model')
    if pulse_front.needs_directions(plan) and not directions:
        sys.exit(f'{path.name}: no errors, but it has a Region: say where the directions are with --directions')
    return pulse_front.write_circuits(plan, words, directions)


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('what', choices=('compile', 'assemble'))
    parser.add_argument('file')
    parser.add_argument('-o', '--out')
    parser.add_argument('--model')
    parser.add_argument('--directions')
    parser.add_argument('--rank', choices=from_trace.RANKS, default='direct')
    parser.add_argument('--take', type=int, default=8)
    parser.add_argument('--strength', type=float, default=0.0)
    parser.add_argument('--draws', type=int, default=5)
    a = parser.parse_args()
    path = Path(a.file)
    try:
        if a.what == 'compile':
            text = compile_file(path, a.directions, a.model)
        elif path.suffix == '.json':
            text = from_case.assemble(path)
        else:
            text = from_trace.assemble(from_trace.read_trace(path), path.stem, a.rank, a.take, a.strength, a.draws)
    except (pulse_front.SourceError, from_trace.TraceError, OSError, ValueError) as e:
        sys.exit(f'{path.name}: {e}')
    if a.out:
        Path(a.out).write_text(text, encoding='utf-8', newline='\n')
    else:
        sys.stdout.write(text)


if __name__ == '__main__':
    main()
