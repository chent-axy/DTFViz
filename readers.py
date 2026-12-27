"""Readers return a table with state, site, numeric measurements and a source note."""
from pathlib import Path

import pandas as pd


def csv_table(path: Path, data: dict):
    table = pd.read_csv(path, encoding="utf-8-sig", dtype=str, keep_default_na=False)
    table = table.rename(columns={data["state_column"]: "state", data["site_column"]: "site"})
    return table, data.get("note", path.name)


def selected_path(path: Path, data: dict):
    paths = pd.read_csv(path / "paths.csv", encoding="utf-8-sig", keep_default_na=False)
    selected = paths[
        (paths["批次"] == data["batch"])
        & (paths["初始组"] == data["group"])
        & (paths["网格_Ry"] == data["cutoff"])
        & (paths["REL_Ry"] == data["rel_cutoff"])
    ]
    if len(selected) != 1:
        raise ValueError(f"paths.csv 匹配到 {len(selected)} 行，请核对批次、初始组和网格。")
    return selected.iloc[0]


def round2(path: Path, data: dict):
    row = selected_path(path, data)
    changes = pd.read_csv(path / "changes.csv", encoding="utf-8-sig", keep_default_na=False)
    subset = changes[
        (changes["批次"] == row["批次"])
        & (changes["初始组"] == row["初始组"])
        & (changes["参考R"] == row["参考R"])
    ]
    frames = []
    for state in data["states"]:
        if not row.get(state):
            raise ValueError(f"选定的路径缺少 {state} 对应的任务。")
        frame = subset[subset["任务"] == row[state]]
        if frame.empty:
            raise ValueError(f"changes.csv 缺少 {row[state]} 相对 {row['参考R']} 的数据。")
        frames.append(frame.assign(state=state, site=frame["原子"]))
    note = f"{row['网格_Ry']} Ry · {row['批次']} / {row['初始组']} · 参考 {row['参考R']}"
    return pd.concat(frames, ignore_index=True), note


def round2_sites(path: Path, data: dict):
    """Use absolute populations and calculate changes against the selected R."""
    row = selected_path(path, data)
    populations = pd.read_csv(path / "populations.csv", encoding="utf-8-sig")
    columns = ["Lowdin_N", "Lowdin_自旋", "Mulliken_N", "Mulliken_自旋"]

    def sites(task):
        subset = populations[populations["任务"] == task]
        if subset.empty or subset["原子"].duplicated().any():
            raise ValueError(f"populations.csv 中任务 {task} 缺失或有重复位点。")
        return subset.set_index("原子")[columns]

    reference = sites(row["参考R"])
    frames = []
    for state in data["states"]:
        task = row["参考R"] if state == "R" else row.get(state)
        if not task:
            raise ValueError(f"选定的路径缺少 {state} 对应的任务。")
        table = sites(task)
        for method in ("Lowdin", "Mulliken"):
            table[f"{method}_dN"] = table[f"{method}_N"] - reference[f"{method}_N"]
            table[f"{method}_自旋变化"] = table[f"{method}_自旋"] - reference[f"{method}_自旋"]
        frames.append(table.assign(site=table.index, state=state, task=task))
    note = f"{row['网格_Ry']} Ry · {row['批次']} / {row['初始组']} · 参考 {row['参考R']}"
    return pd.concat(frames, ignore_index=True), note


READERS = {"csv": csv_table, "round2": round2, "round2_sites": round2_sites}
