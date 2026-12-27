"""Prepare matched, source-labelled data for the linked offline analysis panels."""
from pathlib import Path
import re

import numpy as np
import pandas as pd


def layers(positions, sites, options):
    """Fix membership once in the reference geometry, before replication."""
    gap = options.get("layer_gap", 0.45)
    separate = set(options.get("adsorbates", []))
    if gap <= 0 or not separate.issubset(sites):
        raise ValueError("layer_gap 需为正数，adsorbates 需使用原胞内的有效位点。")
    result = []
    lattice = [i for i, site in enumerate(sites) if site not in separate]
    if separate:
        result.append({"name": "吸附组", "ids": [i for i, s in enumerate(sites) if s in separate]})
    heights = [p[2] for p in positions]
    previous = None
    level = 0
    for i in sorted(lattice, key=heights.__getitem__, reverse=True):
        if previous is None or previous - heights[i] > gap:
            level += 1
            result.append({"name": f"L{level}", "ids": []})
        result[-1]["ids"].append(i)
        previous = heights[i]
    for group in result:
        group["z"] = float(np.mean([heights[i] for i in group["ids"]]))
    return result


def energy_series(root, config, states):
    settings = config.get("energy", {})
    series = []
    if "paths" in settings:
        paths = pd.read_csv(root / settings["paths"], encoding="utf-8-sig", keep_default_na=False)
        for _, row in paths.iterrows():
            tasks = {"R": row["参考R"]}
            values = {"R": 0.0}
            for state in states:
                if state != "R" and row.get(state):
                    tasks[state] = row[state]
                    values[state] = float(row[state + "减R_eV"])
            name = f"{row['网格_Ry']} Ry · {row['批次']} / {row['初始组']}"
            series.append({"name": name, "values": values, "tasks": tasks})
    reference = settings.get("reference", states[0])
    for source in settings.get("sources", []):
        table = pd.read_csv(root / source["path"], encoding="utf-8-sig")
        table = table.set_index(source["state_column"])
        subset = table.loc[source.get("states", states), source["energy_column"]]
        if not subset.index.is_unique or not np.isfinite(subset).all():
            raise ValueError(f"{source['name']} 存在重复构型或缺失能量。")
        series.append({"name": source["name"], "values": (subset - subset[reference]).to_dict()})
    return series


def projection(file, index, conversion):
    with file.open(encoding="utf-8") as stream:
        header = stream.readline()
        if not re.search(rf"list\s+{index}\s+of\s+1\s+atoms?", header):
            raise ValueError(f"{file} 需要单原子 LDOS 投影。")
        highest = None
        for line in stream:
            if "E(HOCO)" in line:
                highest = float(line.split()[-2])
            if "Energy[a.u.]" in line:
                break
        else:
            raise ValueError(f"{file} 缺少以原子单位记录的能量列。")
        columns = line.lstrip("# ").split()
        values = np.loadtxt(stream, ndmin=2)
    if (columns[:4] != ["MO", "Energy[a.u.]", "Occupation", "Total"]
            or values.shape[1] != len(columns) or not np.isfinite(values).all()
            or not np.array_equal(values[:, 0], np.arange(1, len(values) + 1))):
        raise ValueError(f"{file} 的 PDOS 列或轨道序号异常。")
    occupied = values[:, 2] > 0
    if not occupied.any():
        raise ValueError(f"{file} 没有占据态。")
    weights = values[occupied, 3:] * values[occupied, 2, None]
    if not np.allclose(weights[:, 0], weights[:, 1:].sum(axis=1), atol=1e-6):
        raise ValueError(f"{file} 的分轨道投影与总投影不一致。")
    orbitals = {name: weights[:, i].tolist() for i, name in enumerate(columns[3:])}
    energies = (values[occupied, 1] * conversion).round(8)
    if highest is None:
        highest = float(energies.max())
    elif abs(highest - energies.max()) > 2.e-5:
        raise ValueError(f"{file} 的最高占据能量与表头不符。")
    return energies.tolist(), orbitals, highest


def spectrum(folder: Path, sites, population=None):
    """Read CP2K single-site LDOS lists without assuming a fixed atom order or spin count."""
    text = (folder / "run.inp").read_text(encoding="utf-8")
    blocks = re.findall(r"(?is)&LDOS\b(.*?)&END\s+LDOS", text)
    indices = []
    for block in blocks:
        match = re.fullmatch(r"\s*LIST\s+(\d+)\s*", block, re.I)
        if not match or not 1 <= int(match[1]) <= len(sites):
            raise ValueError(f"{folder} 的每个 LDOS 块需指定一个有效原子编号。")
        indices.append(int(match[1]) - 1)
    if not indices or len(indices) != len(set(indices)):
        raise ValueError(f"{folder} 的 LDOS 位点缺失或重复。")
    log = (folder / "run.out").read_text(encoding="utf-8", errors="replace")
    factor = re.search(r"\[a.u.\] -> \[eV\]\s+(\S+)", log)
    if not factor:
        raise ValueError(f"{folder} 缺少 Ha 到 eV 的转换系数。")
    spins = {}
    for channel, sign in (("ALPHA", 1), ("BETA", -1)):
        data = {}
        grid = None
        for index, atom in enumerate(indices, 1):
            files = list(folder.glob(f"*-{channel}_list{index}-1.pdos"))
            if len(files) != 1:
                raise ValueError(f"{folder} 中 {channel} list{index} 应有一个 PDOS 文件。")
            energies, orbitals, highest = projection(files[0], index, float(factor[1]))
            if grid is not None and energies != grid:
                raise ValueError(f"{files[0]} 与同自旋通道的能级不匹配。")
            grid = energies
            site = sites[atom]
            if population is not None:
                row = population.loc[site]
                expected = (row["Lowdin_N"] + sign * row["Lowdin_自旋"]) / 2
                if abs(sum(orbitals["Total"]) - expected) > 1.e-4:
                    raise ValueError(f"{files[0]} 的投影总和与 {site} 的 Löwdin 布居不符。")
            data[site] = orbitals
        spins[channel] = {"energies": grid, "sites": data, "highest": highest}
    if any(spins["ALPHA"]["sites"][s].keys() != spins["BETA"]["sites"][s].keys()
           for s in spins["ALPHA"]["sites"]):
        raise ValueError(f"{folder} 的双自旋轨道列不一致。")
    return {"zero": max(spin["highest"] for spin in spins.values()), **spins}


def analysis_data(root, config, frames, sites, datasets):
    options = config.get("analysis", {})
    states = [f["name"] for f in frames]
    ref = options.get("reference", states[0])
    paths = options.get("branches", {"构型": states})
    for name, path in paths.items():
        if not path or not set(path).issubset(states):
            raise ValueError(f"反应分支 {name} 的构型与 [structures] 不匹配。")
    if ref not in states:
        raise ValueError(f"参考构型 {ref} 缺失。")
    energies = energy_series(root, config, states)
    for dataset in datasets:
        tasks = {s: data["task"] for s, data in dataset["fields"].items()}
        matches = [i for i, item in enumerate(energies) if item.get("tasks") == tasks]
        if config.get("energy", {}).get("paths") and not matches:
            raise ValueError(f"能量表缺少与 {dataset['note']} 一致的构型和参考任务。")
        dataset["energy"] = matches[0] if matches else 0
    pdos = config.get("pdos", {})
    spectra = {}
    if pdos:
        populations = None
        if config.get("data", {}).get("reader") == "round2_sites":
            populations = pd.read_csv(root / config["data"]["path"] / "populations.csv",
                                      encoding="utf-8-sig").set_index(["任务", "原子"])
        for dataset in datasets:
            for name, field in dataset["fields"].items():
                task = field["task"] or pdos.get("directories", {}).get(name)
                if not task:
                    continue
                field["spectrum"] = task
                if task not in spectra:
                    population = populations.loc[task] if populations is not None else None
                    spectra[task] = spectrum(root / pdos["root"] / task, sites, population)
    return {
        "layers": layers(frames[states.index(ref)]["positions"], sites, options),
        "reference": ref, "branches": paths, "settings": options, "sets": datasets,
        "energies": energies, "energy": config.get("energy", {}),
        "spectra": spectra, "pdos": pdos,
    }
