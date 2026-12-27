"""Read scalar Cube fields and subtract geometry-matched fragment densities."""
from base64 import b64encode
from dataclasses import dataclass
from pathlib import Path

import numpy as np
from ase.data import atomic_numbers
from ase.geometry import find_mic
from ase.units import Bohr


@dataclass
class Cube:
    numbers: np.ndarray
    positions: np.ndarray
    origin: np.ndarray
    axes: np.ndarray
    values: np.ndarray

    def match_grid(self, other):
        if (self.values.shape != other.values.shape
                or not np.allclose(self.origin, other.origin, atol=1e-7, rtol=0)
                or not np.allclose(self.axes, other.axes, atol=1e-7, rtol=0)):
            raise ValueError("差分要求 Cube 原点、网格步长、方向和尺寸完全一致。")


def read_cube(path: Path, spin=False, header_only=False):
    with path.open("rb") as stream:
        stream.readline()
        description = stream.readline().lower()
        if not header_only and ((b"spin density" in description and not spin)
                                or (spin and b"sum of alpha" in description)):
            raise ValueError(f"{path} 的密度类型与配置不一致。")
        head = stream.readline().split()
        if len(head) < 4 or int(head[0]) <= 0 or (len(head) > 4 and int(head[4]) != 1):
            raise ValueError(f"{path} 需要单个标量场。")
        origin = np.array(head[1:4], float)
        grid = np.array([stream.readline().split() for _ in range(3)], float)
        if grid.shape != (3, 4) or not np.isfinite(grid).all() or not np.isfinite(origin).all():
            raise ValueError(f"{path} 的网格头无效。")
        shape = grid[:, 0].astype(int)
        axes = grid[:, 1:]
        if (np.any(shape < 2) or np.any(np.diag(axes) <= 0)
                or not np.allclose(axes, np.diag(np.diag(axes)))):
            raise ValueError(f"{path} 需使用正向正交网格，坐标单位为 Bohr。")
        atoms = np.array([stream.readline().split() for _ in range(int(head[0]))], float)
        if atoms.shape != (int(head[0]), 5) or not np.isfinite(atoms).all():
            raise ValueError(f"{path} 原子表无效。")
        if header_only:
            return atoms[:, 0].astype(int), atoms[:, 2:]*Bohr
        raw = stream.read().replace(b"D", b"E").replace(b"-0.", b" -0.")
        values = np.fromstring(raw, dtype=np.float32, sep=" ")
    if values.size != np.prod(shape) or not np.isfinite(values).all():
        raise ValueError(f"{path} 的密度网格不完整。")
    if not spin and (values.min() < -1.e-5 or values.max() <= 0):
        raise ValueError(f"{path} 含异常负密度或空场，请核对文件类型。")
    return Cube(atoms[:, 0].astype(int), atoms[:, 2:]*Bohr, origin*Bohr,
                axes*Bohr, values.reshape(shape)/np.float32(Bohr**3))


def fragment_difference(total, parts):
    """Match the union of all fragments to the original atoms, allowing reordering."""
    unused = set(range(len(total.numbers)))
    delta = total.values.copy()
    for part in parts:
        total.match_grid(part)
        for number, pos in zip(part.numbers, part.positions):
            matches = np.flatnonzero((total.numbers == number)
                                     & (np.linalg.norm(total.positions-pos, axis=1) < 2.e-5))
            if len(matches) != 1 or int(matches[0]) not in unused:
                raise ValueError("片段中含有位置改变、重复或不属于全体系的原子。")
            unused.remove(int(matches[0]))
        delta -= part.values
    if unused:
        raise ValueError("片段未覆盖全部原子。")
    return delta


def density_data(root, settings, frames, symbols):
    stride = settings.get("stride", 2)
    if type(stride) is not int or stride < 1:
        raise ValueError("density.stride 需为正整数。")
    result = {}
    for state, paths in settings["files"].items():
        if state not in frames:
            continue
        frame = frames[state]
        primary = "electron" if paths.get("electron") else "spin"
        total = read_cube(root / paths[primary], spin=primary == "spin")
        if (not np.array_equal(total.numbers, [atomic_numbers[s] for s in symbols])
                or not np.allclose(total.positions, frame["positions"][:len(symbols)], atol=2.e-5, rtol=0)):
            raise ValueError(f"{state} 密度与结构的原子顺序或坐标不符。")
        shape = np.array(total.values.shape)
        if np.any(shape // stride < 2):
            raise ValueError(f"{state} 的采样步长过大。")
        steps = np.diag(total.axes)
        if all(frame["pbc"]):
            cell = np.asarray(frame["cell"]) / np.asarray(settings["repeat"])[:, None]
            if not np.allclose(total.axes * shape[:, None], cell, atol=2.e-4, rtol=0):
                raise ValueError(f"{state} 的 Cube 与晶胞不一致。")
            steps = np.diag(cell) / shape
        fields = {primary: total.values}
        if primary == "electron" and paths.get("spin"):
            spin = read_cube(root / paths["spin"], spin=True)
            total.match_grid(spin)
            if (not np.array_equal(total.numbers, spin.numbers)
                    or not np.allclose(total.positions, spin.positions, atol=2.e-5, rtol=0)):
                raise ValueError(f"{state} 的自旋与电子密度原子不一致。")
            fields["spin"] = spin.values
        if paths.get("fragments"):
            if primary != "electron":
                raise ValueError("吸附差分需要全体系电子密度。")
            if len(paths["fragments"]) < 2:
                raise ValueError("吸附差分至少需要两个片段。")
            parts = (read_cube(root / filename) for filename in paths["fragments"])
            fields["delta"] = fragment_difference(total, parts)
        grids = {}
        for key, values in fields.items():
            integral = float(values.sum(dtype=np.float64)*np.prod(steps))
            if key in settings.get("integrals", {}) and abs(integral-settings["integrals"][key]) > 0.03:
                raise ValueError(f"{state} 的 {key} 积分 {integral} 超出设定容差。")
            sample = values[::stride, ::stride, ::stride].astype("<f4")
            grids[key] = {"integral": integral, "data": b64encode(sample.tobytes()).decode("ascii")}
        result[state] = {
            "shape": list(sample.shape), "origin": total.origin.tolist(),
            "steps": (steps*stride).tolist(), "fields": grids,
            "source": settings.get("source", paths[primary]), "stride": stride,
        }
    return result


def normal_modes(root, settings, frames, sites):
    result = []
    for item in settings["modes"]:
        if item["state"] not in frames:
            continue
        frame = frames[item["state"]]
        data = np.loadtxt(root / item["file"], ndmin=2)
        if data.shape != (len(sites), 6) or not np.isfinite(data).all():
            raise ValueError(f"{item['file']} 需要每个原子一行 x y z dx dy dz。")
        delta = data[:, :3] - frame["positions"][:len(sites)]
        if any(frame["pbc"]):
            cell = np.asarray(frame["cell"]) / np.asarray(settings["repeat"])[:, None]
            delta = find_mic(delta, cell, frame["pbc"])[0]
        if np.linalg.norm(delta, axis=1).max() > 2.e-5:
            raise ValueError(f"{item['file']} 的参考坐标与结构不一致。")
        vectors = data[:, 3:]
        maximum = np.linalg.norm(vectors, axis=1).max()
        if maximum <= 0 or item["frequency"] <= 0:
            raise ValueError("振动向量和虚频绝对值需大于零。")
        pairs = [[sites.index(a), sites.index(b)] for a,b in item["pairs"]]
        if not pairs:
            raise ValueError("每个振动模式至少选择一对测距原子。")
        result.append({**item, "pairs": pairs, "vectors": (vectors/maximum).tolist()})
    return result
