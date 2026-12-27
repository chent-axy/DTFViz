"""Prepare ASE structures, periodic geometry and per-site data for an offline viewer."""
from itertools import combinations_with_replacement, product
import json
from pathlib import Path

import numpy as np
from ase import Atoms
from ase.data import atomic_numbers, covalent_radii
from ase.data.colors import jmol_colors
from ase.geometry import complete_cell, minkowski_reduce
from ase.io import read
from ase.io.formats import UnknownFileTypeError
from ase.neighborlist import neighbor_list
from plotly.offline import get_plotlyjs

from analysis import analysis_data
from fields import density_data, normal_modes, read_cube
from gaussian_output import load_output
from readers import READERS


def element_style(symbol):
    number = atomic_numbers[symbol]
    colors = {"Fe": "#485a77", "O": "#f15b55", "H": "#f9fafc"}
    rgb = jmol_colors[number] if number < len(jmol_colors) else [0.45, 0.55, 0.65]
    color = colors.get(symbol, "#" + bytes(np.rint(rgb * 255).astype("uint8")).hex())
    return {"color": color, "radius": float(covalent_radii[number])}


def bond_segments(atoms, styles, options):
    """Across a periodic face draw two short stubs instead of a long diagonal."""
    factor = options.get("bond_factor", 1.16)
    overrides = options.get("bond_cutoffs", {})
    cutoffs = {}
    for a, b in combinations_with_replacement(styles, 2):
        default = factor * (styles[a]["radius"] + styles[b]["radius"])
        cutoff = overrides.get(f"{a}-{b}", overrides.get(f"{b}-{a}", default))
        if cutoff > 0:
            cutoffs[a, b] = cutoff
    if not cutoffs:
        return []
    indices, neighbors, shifts = neighbor_list("ijS", atoms, cutoffs)
    segments = []
    for i, j, shift in zip(indices, neighbors, shifts):
        if shift.any():
            midpoint = (atoms.positions[i] + atoms.positions[j] + shift @ atoms.cell) / 2
            segments.append([int(i), int(j), midpoint.round(7).tolist()])
        elif i < j:
            segments.append([int(i), int(j)])
    return segments


def periodic_geometry(atoms):
    # In a reduced cell the nearest image lies among the adjacent translations.
    basis, _ = minkowski_reduce(complete_cell(atoms.cell), pbc=atoms.pbc)
    fractional = np.linalg.solve(np.asarray(basis).T, atoms.positions.T).T
    offsets = list(product(*[(-1, 0, 1) if periodic else (0,) for periodic in atoms.pbc]))
    return {
        "cell": atoms.cell.tolist(), "pbc": atoms.pbc.tolist(),
        "basis": np.asarray(basis).tolist(), "fractional": fractional.tolist(),
        "offsets": (np.array(offsets) @ basis).tolist(),
    }


def attributes(root, config, states, sites):
    metrics = config.get("metrics", {})
    if not metrics:
        return {state: {"task": ""} for state in states}, ""
    data = dict(config["data"], states=states)
    table, note = READERS[data["reader"]](root / data["path"], data)
    fields = {}
    for state in states:
        group = table[table["state"] == state].set_index("site")
        if not group.index.is_unique or set(group.index) != set(sites):
            raise ValueError(f"{state} 的属性表与结构原子编号不一致，请按元素和全局序号逐一匹配。")
        values = group.loc[sites, list(metrics)].to_numpy(dtype=float)
        if not np.isfinite(values).all():
            raise ValueError(f"{state} 的原子属性包含缺失或无效数值。")
        task = group["task"].iloc[0] if data["reader"] == "round2_sites" else ""
        fields[state] = {"values": values.tolist(), "task": task}
    return fields, note


def read_structure(path):
    suffix = path.suffix.lower()
    if suffix in {".cube", ".cub"}:
        # A Cube grid alone does not establish periodic boundary conditions.
        numbers, positions = read_cube(path, header_only=True)
        return Atoms(numbers, positions=positions)
    if suffix in {".out", ".log"}:
        calculation = load_output(path)
        last = calculation.frames[-1]
        note = f"{calculation.method} · {calculation.status} · 末次 SCF {last.energy:.9f} Ha"
        return Atoms(last.atomic_numbers, positions=last.positions, info={"gaussian_note": note})
    return read(path)


def model(root: Path, config: dict, *, cache=None):
    options = config.get("structure", {})
    sources = config["structures"]
    repeat = options.get("repeat", [1, 1, 1])
    if len(repeat) != 3 or any(type(n) is not int or n < 1 for n in repeat):
        raise ValueError("repeat 需要三个正整数。")
    if not sources:
        raise ValueError("请在 [structures] 中指定结构文件。")
    states = list(sources)
    frames = []
    for state, path in sources.items():
        try:
            atoms = read_structure(root / path)
        except (UnknownFileTypeError, IndexError, RuntimeError) as exc:
            raise ValueError(f"读取 {path} 失败，{exc}") from exc
        if not len(atoms) or not np.isfinite(atoms.positions).all():
            raise ValueError(f"{state} 缺少有效原子坐标。")
        if "pbc" in options:
            atoms.pbc = options["pbc"]
        if np.any((atoms.pbc | (np.asarray(repeat) > 1)) & ~atoms.cell.mask()):
            raise ValueError(f"{state} 的周期方向或扩胞方向缺少晶格矢量。")
        if not frames:
            symbols = atoms.get_chemical_symbols()
            styles = {s: element_style(s) for s in dict.fromkeys(symbols)}
            sites = [f"{s}{i}" for i, s in enumerate(symbols, 1)]
            fields, note = attributes(root, config, states, sites)
            if len(states) == 1 and not note:
                note = atoms.info.get("gaussian_note", "")
        elif atoms.get_chemical_symbols() != symbols:
            raise ValueError(f"{state} 与 {states[0]} 的元素或原子顺序不一致。")
        expanded = atoms.repeat(repeat)
        frames.append({
            "name": state, "positions": expanded.positions.tolist(),
            "bonds": bond_segments(expanded, styles, options),
            **periodic_geometry(expanded),
        })
    labels = [site if image == 0 else f"{site} · {image+1}"
              for image in range(int(np.prod(repeat))) for site in sites]
    for site in [options.get("selected", sites[0]), *options.get("highlight", []),
                 *options.get("measure", [])]:
        if site not in labels:
            raise ValueError(f"找不到原子 {site}。")
    if "measure" in options and len(options["measure"]) != 2:
        raise ValueError("measure 需要两个原子编号。")
    if options.get("color_by", "element") not in ["element", *config.get("metrics", {})]:
        raise ValueError("color_by 应为 element 或 [metrics] 中的列名。")
    analysis = None
    if any(config.get(k) for k in ("metrics", "energy", "pdos", "density", "vibration")):
        datasets = [{"fields": fields, "note": note}]
        for choice in config.get("analysis", {}).get("alternatives", []):
            other_config = {**config, "data": {**config["data"], **choice}}
            other, source = attributes(root, other_config, states, sites)
            if source != note:
                datasets.append({"fields": other, "note": source})
        analysis = analysis_data(root, config, frames, sites, datasets)
        lookup = {frame["name"]: frame for frame in frames}
        if "density" in config:
            settings = dict(config["density"], repeat=repeat)
            if cache:
                analysis["density"] = cache.density(root, settings, lookup, symbols)
            else:
                analysis["density"] = density_data(root, settings, lookup, symbols)
            analysis["levels"] = settings.get("levels", {})
            analysis["anchor"] = sites.index(settings.get("anchor", sites[0]))
        if "vibration" in config:
            settings = {"frames": 48, "amplitude": 0.3, "fps": 20, **config["vibration"], "repeat": repeat}
            if (type(settings["frames"]) is not int or not 4 <= settings["frames"] <= 360
                    or not 1 <= settings["fps"] <= 60 or not 0 < settings["amplitude"] <= 2):
                raise ValueError("振动参数范围为 4–360 帧、1–60 fps、0 至 2 Å 的正振幅。")
            modes = normal_modes(root, settings, lookup, sites)
            if settings.get("movies"):
                from movies import encode
                for item in modes:
                    encoder = cache.movie if cache else encode
                    item["movies"] = encoder(item, lookup[item["state"]], settings, symbols, styles)
            analysis["vibration"] = {**settings, "modes": modes}
    for frame in frames:
        frame.update(fields[frame["name"]])
    return {
        "title": config["view"]["title"], "options": options,
        "session": config.get("session", {}),
        "symbols": symbols, "labels": labels, "styles": styles,
        "metrics": config.get("metrics", {}), "note": note, "frames": frames, "analysis": analysis,
    }


def build_viewer(root: Path, config: dict):
    return viewer_html(model(root, config))


def viewer_html(data):
    payload = json.dumps(data, ensure_ascii=False, allow_nan=False,
                         separators=(",", ":")).replace("<", "\\u003c")
    template = Path(__file__).with_name("viewer.html").read_text(encoding="utf-8")
    script = "\n".join(Path(__file__).with_name(name).read_text(encoding="utf-8")
                       for name in ("analysis.js", "density.js", "vibration.js"))
    return (template.replace("/*PLOTLY*/", get_plotlyjs(), 1)
            .replace("/*ANALYSIS*/", script, 1).replace("/*MODEL*/", payload, 1))
