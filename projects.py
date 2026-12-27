"""Local project loading, parameter editing and portable HTML export."""
import hashlib
import json
import os
from copy import deepcopy
from pathlib import Path
from tempfile import NamedTemporaryFile
import tomllib

import pandas as pd
import tomli_w
from plotly.offline import get_plotlyjs

import fields
import movies
from render import table_figure
from structure import model, viewer_html


ROOT = Path(__file__).resolve().parent
LOCAL = ROOT / ".local"


def example_catalog():
    """Keep optional local shortcuts separate from the portable examples."""
    examples = {}
    shortcuts = LOCAL / "examples.toml"
    if shortcuts.is_file():
        for item in tomllib.loads(shortcuts.read_text(encoding="utf-8-sig"))["projects"]:
            path = (ROOT / item["path"]).resolve()
            if path.is_file():
                examples[path] = (item["title"], item["subtitle"])
    examples.update({
        ROOT / "examples/benzene.toml": ("苯环几何优化", "结构、位点电荷与能量"),
        ROOT / "examples/charges.toml": ("Mulliken 电荷", "热力图与柱状图"),
        ROOT / "examples/water.cube": ("水分子电子密度", "Gaussian Cube · 精简网格"),
    })
    return examples


EXAMPLE_LABELS = example_catalog()
EXAMPLES = list(EXAMPLE_LABELS)


def write_file(path, text):
    """Finish writing beside the destination before replacing an existing file."""
    temp = NamedTemporaryFile(mode="w", encoding="utf-8", dir=path.parent, delete=False)
    try:
        with temp:
            temp.write(text)
        os.replace(temp.name, path)
    finally:
        Path(temp.name).unlink(missing_ok=True)


def stamp(path):
    stat = path.stat()
    return str(path.resolve()), stat.st_size, stat.st_mtime_ns


class PreviewCache:
    """One recent grid bundle and one video per mode, shared across app launches."""

    def __init__(self, directory):
        self.directory = directory

    def get(self, name, inputs, generate):
        key = hashlib.sha256(json.dumps(inputs, allow_nan=False, sort_keys=True).encode()).hexdigest()
        target = self.directory / f"{name}.json"
        try:
            entry = json.loads(target.read_bytes())
            if entry["key"] == key:
                return entry["value"]
        except (OSError, ValueError, TypeError, KeyError):
            pass
        result = generate()
        try:
            self.directory.mkdir(exist_ok=True, parents=True)
            write_file(target, json.dumps({"key": key, "value": result}, allow_nan=False))
        except OSError:
            pass
        return result

    def density(self, root, settings, frames, symbols):
        sources_by_state = {}
        for state, sources in settings["files"].items():
            if state in frames:
                sources_by_state[state] = {
                    kind: [stamp(root / name) for name in value] if isinstance(value, list)
                    else stamp(root / value) for kind, value in sources.items()
                }
        geometry = {name: [f["positions"], f["pbc"], f["cell"]] for name, f in frames.items()}
        key = [stamp(Path(fields.__file__)), {**settings, "files": sources_by_state}, geometry, symbols]
        name = "density" if len(settings["files"]) > 1 else "single"
        return self.get(name, key, lambda: fields.density_data(root, settings, frames, symbols))

    def movie(self, item, frame, settings, symbols, styles):
        name = hashlib.sha256(f'{item["state"]}-{item["number"]}'.encode()).hexdigest()[:16]
        # The mode vectors and the reference geometry already contain the file contents.
        inputs = [stamp(Path(movies.__file__)), {k: v for k, v in item.items() if k != "file"},
                  frame, {k: settings[k] for k in ("frames", "amplitude", "fps", "repeat")},
                  symbols, styles]
        return self.get(name, inputs, lambda: movies.encode(item, frame, settings, symbols, styles))


def csv_columns(path):
    return pd.read_csv(path, encoding="utf-8-sig", nrows=0).columns.tolist()


def csv_config(path, mapping):
    state, site, metric = (mapping[key] for key in ("state", "site", "metric"))
    if len({state, site, metric}) != 3:
        raise ValueError("构型、位点和指标请分别选择不同的列。")
    table = pd.read_csv(path, encoding="utf-8-sig", dtype=str, keep_default_na=False)
    if table.empty or (table[[state, site]] == "").any().any():
        raise ValueError("CSV 为空或存在缺失的构型、位点。")
    return {
        "view": {"title": path.stem, "kind": mapping["kind"], "output": path.stem + ".html"},
        "data": {"reader": "csv", "path": path.name, "state_column": state,
                 "site_column": site, "states": table[state].unique().tolist()},
        "metrics": {metric: metric},
    }


def load_config(path, mapping=None):
    suffix = path.suffix.lower()
    if suffix == ".toml":
        return tomllib.loads(path.read_text(encoding="utf-8-sig"))
    if suffix == ".csv":
        return csv_config(path, mapping)
    if suffix not in {".xyz", ".extxyz", ".cif", ".cube", ".cub", ".out", ".log"}:
        raise ValueError("请选择 TOML、XYZ、CIF、Gaussian OUT/LOG、Cube 或 CSV。")
    config = {
        "view": {"kind": "structure", "title": path.stem, "output": path.stem + ".html"},
        "structures": {"S1": path.name},
    }
    if suffix in {".cube", ".cub"}:
        with path.open("rb") as stream:
            description = stream.readline() + stream.readline()
        kind = "spin" if b"spin density" in description.lower() else "electron"
        config["density"] = {"source": path.name, "stride": 2, "files": {"S1": {kind: path.name}}}
        config["session"] = {"view": "density"}
    return config


def relocate(config, root, destination):
    """Rebase input references, keeping all raw data in its original location."""
    result = deepcopy(config)

    def relative(value):
        source = (root / value).resolve()
        try:
            return Path(os.path.relpath(source, destination.parent)).as_posix()
        except ValueError:  # Different Windows drives.
            return source.as_posix()

    def redirect(section, key):
        if key in section:
            section[key] = relative(section[key])

    for name in result.get("structures", {}):
        redirect(result["structures"], name)
    redirect(result.get("data", {}), "path")
    for choice in result.get("analysis", {}).get("alternatives", []):
        redirect(choice, "path")
    energy = result.get("energy", {})
    redirect(energy, "paths")
    for source in energy.get("sources", []):
        redirect(source, "path")
    redirect(result.get("pdos", {}), "root")
    for source in result.get("density", {}).get("files", {}).values():
        for key in ("electron", "spin"):
            redirect(source, key)
        if "fragments" in source:
            source["fragments"] = [relative(v) for v in source["fragments"]]
    for mode in result.get("vibration", {}).get("modes", []):
        redirect(mode, "file")
    result["view"]["output"] = destination.with_suffix(".html").name
    return result


def table_html(figure, values, session):
    active = session.get("metric", 0)
    if type(active) is not int or not 0 <= active < len(values.columns):
        active = 0
    menu = figure.layout.updatemenus[0]
    menu.active = active
    for trace, visible in zip(figure.data, menu.buttons[active].args[0]["visible"]):
        trace.visible = visible
    rows = [values[[key]].reset_index().to_csv(index=False) for key in values.columns]
    template = (ROOT / "table.html").read_text(encoding="utf8")
    return (template.replace("/*PLOTLY*/", get_plotlyjs(), 1)
            .replace("/*CSV*/", json.dumps(rows).replace("<", "\\u003c"), 1)
            .replace("/*FIGURE*/", figure.to_json().replace("<", "\\u003c"), 1))


class Project:
    def __init__(self, path, config, cache):
        self.path = path
        self.config = config
        view = config["view"]
        if not view["title"].strip():
            raise ValueError("项目标题不能为空。")
        view.setdefault("output", path.stem + ".html")
        if not view["output"].lower().endswith(".html"):
            raise ValueError("输出文件请使用 .html 后缀。")
        json.dumps(config, allow_nan=False)
        self.data = None
        if view["kind"] == "structure":
            self.data = model(path.parent, config, cache=cache)
        elif view["kind"] in {"heatmap", "bars"}:
            self.figure, self.values = table_figure(path.parent, config)
        else:
            raise ValueError("view.kind 应为 structure、heatmap 或 bars。")

    def describe(self):
        return {"path": str(self.path), "config": self.config, "text": tomli_w.dumps(self.config)}

    def html(self, session=None):
        if self.data is not None:
            return viewer_html(self.data if session is None else {**self.data, "session": session})
        if session is None:
            session = self.config.get("session", {})
        return table_html(self.figure, self.values, session)

    def save(self, destination, session):
        if destination.suffix.lower() != ".toml":
            raise ValueError("请使用 .toml 扩展名。")
        if destination in EXAMPLES:
            raise ValueError("请为示例项目选择新的文件名。")
        config = relocate({**self.config, "session": session}, self.path.parent, destination)
        write_file(destination, tomli_w.dumps(config))
        self.path, self.config = destination, config
        if self.data is not None:
            self.data["session"] = session
