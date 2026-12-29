"""Pulse, from the command line.

    pulse.py compile PROGRAM.pulse                                                              program -> .circuit file
    pulse.py assemble TRACE.jsonl [--rank direct|path] [--take 8] [--strength 0] [--draws 5]    trace -> program
Both write to the screen, or to the file of -o."""
import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent / 'compiler'))
import from_trace  # noqa: E402
import pulse_front  # noqa: E402


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('what', choices=('compile', 'assemble'))
    parser.add_argument('file')
    parser.add_argument('-o', '--out')
    parser.add_argument('--rank', choices=from_trace.RANKS, default='direct')
    parser.add_argument('--take', type=int, default=8)
    parser.add_argument('--strength', type=float, default=0.0)
    parser.add_argument('--draws', type=int, default=5)
    a = parser.parse_args()
    path = Path(a.file)
    try:
        if a.what == 'assemble':
            text = from_trace.assemble(from_trace.read_trace(path), path.stem, a.rank, a.take, a.strength, a.draws)
        else:
            plan = pulse_front.compile_program(path.read_text(encoding='utf-8'))
            if pulse_front.needs_words(plan):
                sys.exit(f'{path.name}: no errors, but it has questions, Between or Keep. They become numbers with the tokenizer of a model, '
                         'which is not part of Pulse: see "With questions" in docs/language.md')
            text = pulse_front.write_circuits(plan)
    except (pulse_front.SourceError, from_trace.TraceError, OSError, ValueError) as e:
        sys.exit(f'{path.name}: {e}')
    if a.out:
        Path(a.out).write_text(text, encoding='utf-8', newline='\n')
    else:
        sys.stdout.write(text)


if __name__ == '__main__':
    main()
