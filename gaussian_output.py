"""Reader for Gaussian text output with Cartesian coordinates and SCF energies."""

from dataclasses import dataclass
from math import dist, isfinite
from pathlib import Path
import re


HARTREE_TO_KJ_MOL = 2625.49964
ELEMENTS = (
    "X H He Li Be B C N O F Ne Na Mg Al Si P S Cl Ar K Ca Sc Ti V Cr Mn Fe Co Ni "
    "Cu Zn Ga Ge As Se Br Kr Rb Sr Y Zr Nb Mo Tc Ru Rh Pd Ag Cd In Sn Sb Te I Xe "
    "Cs Ba La Ce Pr Nd Pm Sm Eu Gd Tb Dy Ho Er Tm Yb Lu Hf Ta W Re Os Ir Pt Au Hg "
    "Tl Pb Bi Po At Rn Fr Ra Ac Th Pa U Np Pu Am Cm Bk Cf Es Fm Md No Lr Rf Db Sg "
    "Bh Hs Mt Ds Rg Cn Nh Fl Mc Lv Ts Og"
).split()
NUMBER = r"[+-]?(?:\d+\.?\d*|\.\d+)(?:[DEde][+-]?\d+)?"
ENERGY = re.compile(rf"SCF Done:\s+E\(([^)]+)\)\s*=\s*({NUMBER})")
CHARGE = re.compile(r"Charge\s*=\s*(-?\d+)\s+Multiplicity\s*=\s*(\d+)")
Point = tuple[float, float, float]


@dataclass(frozen=True)
class Frame:
    atomic_numbers: tuple[int, ...]
    positions: tuple[Point, ...]
    energy: float


@dataclass(frozen=True)
class Mode:
    frequency: float
    intensity: float | None
    vectors: tuple[Point, ...]


@dataclass
class Calculation:
    frames: list[Frame]
    modes: list[Mode]
    formula: str
    method: str
    charge: str
    status: str
    scan: bool

    @property
    def relative_energies(self):
        minimum = min(frame.energy for frame in self.frames)
        return [(frame.energy - minimum) * HARTREE_TO_KJ_MOL for frame in self.frames]

    @property
    def scan_distances(self):
        if self.scan and len(self.frames[0].positions) == 2:
            return [dist(*frame.positions) for frame in self.frames]
        return []


def number(value):
    result = float(value.replace("D", "E").replace("d", "e"))
    if not isfinite(result):
        raise ValueError("数值超出可显示范围。")
    return result


def read_geometry(lines, start):
    numbers, positions = [], []
    for index in range(start + 5, len(lines)):
        fields = lines[index].split()
        if lines[index].strip().startswith("----"):
            return tuple(numbers), tuple(positions)
        if len(fields) < 5 or not fields[0].isdigit():
            break
        numbers.append(int(fields[1]))
        positions.append(tuple(map(number, fields[-3:])))
    return (), ()


def read_modes(lines, start, atomic_numbers):
    frequencies = [number(item) for item in lines[start].split("--", 1)[1].split()]
    count = len(frequencies)
    intensities = [None] * count
    vectors = [[] for _ in frequencies]
    for index in range(start + 1, min(start + 18, len(lines))):
        line = lines[index].strip()
        if line.startswith("Frequencies"):
            break
        if line.startswith("IR Inten") and "--" in line:
            for j, value in enumerate(line.split("--", 1)[1].split()[:count]):
                if re.fullmatch(NUMBER, value):
                    intensities[j] = number(value)
        if re.match(r"Atom\s+AN\s+", line):
            rows = lines[index + 1:index + 1 + len(atomic_numbers)]
            for atom, row in zip(atomic_numbers, rows):
                fields = row.split()
                if len(fields) < 2 + 3 * count or fields[1] != str(atom):
                    break
                for j in range(count):
                    offset = 2 + 3 * j
                    vectors[j].append(tuple(map(number, fields[offset:offset + 3])))
            break
    return [
        Mode(freq, intensity, tuple(vec) if len(vec) == len(atomic_numbers) else ())
        for freq, intensity, vec in zip(frequencies, intensities, vectors)
    ]


def load_output(path: Path) -> Calculation:
    lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
    frames, modes = [], []
    atoms, positions = (), ()
    formula = charge = "—"
    route = method = basis = ""
    status = "未见正常结束"
    scan = False
    for i, line in enumerate(lines):
        text = line.strip()
        if text.startswith("#") and not route:
            route = text
        elif text.startswith("Stoichiometry "):
            formula = text.split()[1]
        elif text.startswith("Standard basis:"):
            current_basis = text.split()[2]
            if frames and basis and current_basis != basis:
                raise ValueError("输出中有不同的基组，请分别打开各任务的结果。")
            basis = current_basis
        elif match := CHARGE.search(text):
            charge = f"{match[1]}  /  {match[2]}"
        elif text in ("Standard orientation:", "Input orientation:", "Z-Matrix orientation:"):
            atoms, positions = read_geometry(lines, i)
        elif match := ENERGY.search(text):
            if not positions:
                continue
            if modes:
                raise ValueError("频率计算后还有其他计算，请单独打开需要查看的任务。")
            if frames and (frames[0].atomic_numbers != atoms or method != match[1]):
                raise ValueError("文件包含不同体系或方法，请分别打开单个任务的输出。")
            method = match[1]
            frame = Frame(atoms, positions, number(match[2]))
            # Opt Freq often repeats the converged geometry in the frequency job.
            if not frames or frame != frames[-1]:
                frames.append(frame)
        elif re.match(r"Frequencies\s+--\s+", text) and frames:
            modes.extend(read_modes(lines, i, frames[-1].atomic_numbers))
        elif "Summary of the potential surface scan" in text:
            scan = True
        elif "Normal termination of Gaussian" in text:
            status = "正常结束"
        elif "Error termination" in text:
            status = "异常结束"
        elif "Proceeding to internal job step" in text or "Entering Gaussian System" in text:
            status = "未见正常结束"

    if not frames:
        raise ValueError("未找到完整的原子坐标和 SCF Done 能量。请选择 Gaussian 文本输出。")
    scan = scan or bool(re.search(r"\bscan\b", route, re.I))
    level = re.search(r"([\w()+*-]+/[^\s]+)", route)
    label = level[1] if level else "/".join(filter(None, (method, basis)))
    return Calculation(frames, modes, formula, label, charge, status, scan)
