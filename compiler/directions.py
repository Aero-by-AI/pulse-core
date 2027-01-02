"""Where the concepts of a program come from: a folder with one direction for each layer of a model, measured before.
    NAME.npy    a table [layers][hidden] of 32 bit numbers
    NAME.npz    the same table in the field `dir`, as live-weights saves a region
All the files have to be of the same model: the size of that model, or else of the first one read, is the one the others must have.
Read here without numpy: the compiler needs nothing installed."""
import ast
import io
import math
import struct
import zipfile
from pathlib import Path


class DirectionError(ValueError):
    pass


def read_array(raw):
    """a .npy of 32 bit numbers -> (shape, bytes)"""
    f = io.BytesIO(raw)
    if f.read(6) != b'\x93NUMPY':
        raise DirectionError('it is not a .npy file')
    size = '<H' if f.read(2)[0] == 1 else '<I'
    head = ast.literal_eval(f.read(struct.unpack(size, f.read(struct.calcsize(size)))[0]).decode('latin-1'))
    body = f.read()
    if head['descr'] != '<f4' or head['fortran_order'] or len(head['shape']) != 2 or len(body) != 4 * math.prod(head['shape']):
        raise DirectionError(f"directions have to be a table of 32 bit numbers, [layers][hidden], and these are {head['descr']} {head['shape']}")
    return tuple(head['shape']), body


class Directions:
    def __init__(self, folder, shape=None):
        self.folder, self.shape = Path(folder), shape                   # shape: (layers, hidden) of the model, None if it is not known
        self.names = sorted({f.stem for f in self.folder.glob('*.np[yz]')})
        self.read = {}

    def load(self, name):
        path = self.folder / f'{name}.npz'
        if not path.exists():
            shape, body = read_array((self.folder / f'{name}.npy').read_bytes())
        else:
            with zipfile.ZipFile(path) as z:
                if 'dir.npy' not in z.namelist():
                    raise DirectionError(f'"{name}" has no direction inside')
                shape, body = read_array(z.read('dir.npy'))
        self.shape = self.shape or shape
        if shape != self.shape:
            raise DirectionError(f'"{name}" is of another model: {shape[0]} layers of {shape[1]}, and here there are {self.shape[0]} of {self.shape[1]}')
        return body

    def get(self, name, layer):
        if name not in self.read:
            self.read[name] = self.load(name)
        layers, hidden = self.shape
        if not 0 <= layer < layers:
            raise DirectionError(f'layer {layer} does not exist: "{name}" goes from 0 to {layers - 1}')
        return struct.unpack_from(f'<{hidden}f', self.read[name], layer * hidden * 4)

    def mix(self, concept, layer):
        """the unit direction of a concept, {name: weight}"""
        total = None
        for name, weight in concept.items():
            d = self.get(name, layer)
            size = math.sqrt(math.fsum(v * v for v in d)) + 1e-30
            total = [t + weight * v / size for t, v in zip(total or [0.0] * len(d), d)]
        size = math.sqrt(math.fsum(v * v for v in total))
        if not size > 1e-6:                                             # also what is not a number
            raise DirectionError(f"the concept {' + '.join(concept)} has no direction in layer {layer}")
        return [t / size for t in total]


def write_bits(values):
    return struct.pack(f'>{len(values)}f', *values).hex()
