"""Render a local, interactive HTML figure from a TOML specification."""
import argparse
from fnmatch import fnmatchcase
from html import escape
from pathlib import Path
import tomllib

import numpy as np
import pandas as pd
import plotly.graph_objects as go

from readers import READERS


def select_table(table, states, patterns, metrics):
    missing = {"state", "site", *metrics}.difference(table.columns)
    if missing:
        raise ValueError(f"缺少列 {sorted(missing)}")
    if not states or len(set(states)) != len(states) or not metrics:
        raise ValueError("请指定互不重复的状态和至少一个指标。")
    table = table[table["state"].isin(states)].copy()
    sites = []
    available = table["site"].unique()
    for pattern in patterns:
        matches = [site for site in available if fnmatchcase(site, pattern)]
        if not matches:
            raise ValueError(f"找不到位点 {pattern}")
        sites.extend(site for site in matches if site not in sites)
    if not sites:
        raise ValueError("请至少选择一个位点。")
    table = table[table["site"].isin(sites)]
    index = pd.MultiIndex.from_product([sites, states], names=["site", "state"])
    table = table.set_index(["site", "state"])
    if not table.index.is_unique:
        duplicate = table.index[table.index.duplicated()][0]
        raise ValueError(f"位点与状态 {duplicate} 有重复记录，请先选定一组计算结果。")
    table = table.reindex(index)
    values = table[list(metrics)].apply(pd.to_numeric, errors="coerce")
    for column in values:
        invalid = values.index[~np.isfinite(values[column])]
        if len(invalid):
            raise ValueError(f"{column} 在 {invalid[0]} 缺少有效数值，请调整位点或指标。")
    return values, sites


def heatmap(sites, states, matrix, view, digits):
    bound = float(np.abs(matrix).max()) or 1.0
    return [go.Heatmap(
        x=states, y=sites, z=matrix, zmin=-bound, zmax=bound,
        colorscale=view.get("colors", ["#b14423", "#faf9f4", "#086b94"]),
        xgap=3, ygap=3, texttemplate=f"%{{z:+.{digits}f}}",
        hovertemplate="%{y} · %{x}<br>%{z:+.6f}<extra></extra>",
        colorbar=dict(thickness=14, len=0.9),
    )]


def bars(sites, states, matrix, view, digits):
    return [
        go.Bar(
            name=state, x=sites, y=matrix[:, i],
            texttemplate=f"%{{y:+.{digits}f}}", textposition="auto",
            hovertemplate="%{x}<br>%{y:+.6f}<extra>%{fullData.name}</extra>",
        )
        for i, state in enumerate(states)
    ]


PLOTS = {"heatmap": heatmap, "bars": bars}


def build(config_path: Path):
    config = tomllib.loads(config_path.read_text(encoding="utf-8-sig"))
    if config["view"]["kind"] == "structure":
        from structure import build_viewer
        return build_viewer(config_path.parent, config), config_path.parent / config["view"]["output"]
    figure, _ = table_figure(config_path.parent, config)
    return figure, config_path.parent / config["view"]["output"]


def table_figure(root: Path, config: dict):
    data, view, metrics = config["data"], config["view"], config["metrics"]
    reader = READERS[data["reader"]]
    table, note = reader(root / data["path"], data)
    states = data["states"]
    values, sites = select_table(table, states, view.get("sites", ["*"]), metrics)
    kind = view["kind"]
    figure = go.Figure()
    owners = []
    for column in metrics:
        matrix = values[column].to_numpy().reshape(len(sites), len(states))
        traces = PLOTS[kind](sites, states, matrix, view, view.get("digits", 3))
        for trace in traces:
            trace.visible = column == next(iter(metrics))
            figure.add_trace(trace)
            owners.append(column)

    buttons = [
        dict(label=label, method="update", args=[{"visible": [key == col for key in owners]}])
        for col, label in metrics.items()
    ]
    figure.update_layout(
        title=dict(text=f"{escape(view['title'])}<br><sup>{escape(note)}</sup>",
                   x=0.05, y=1, yanchor="top", pad=dict(t=16)),
        font=dict(family="Microsoft YaHei, Arial, sans-serif", color="#153449", size=14),
        template="plotly_white", margin=dict(t=155, b=75, l=88, r=70),
        height=max(590, 230 + 40 * len(sites)) if kind == "heatmap" else 620,
        updatemenus=[dict(buttons=buttons, x=0, y=1, xanchor="left", yanchor="bottom",
                          pad=dict(b=22), bgcolor="#f3f7fa")],
        xaxis=dict(type="category"), legend=dict(orientation="h", y=-0.15),
    )
    if kind == "heatmap":
        figure.update_yaxes(type="category", autorange="reversed", dtick=1)
    else:
        figure.update_yaxes(zeroline=True, zerolinecolor="#50677a")
    return figure, values


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="根据 TOML 配置生成交互式 HTML")
    parser.add_argument("config", type=Path)
    args = parser.parse_args()
    try:
        figure, output = build(args.config.resolve())
        if output.suffix.lower() != ".html":
            raise ValueError("输出文件请使用 .html 后缀。")
        output.parent.mkdir(parents=True, exist_ok=True)
        if isinstance(figure, str):
            output.write_text(figure, encoding="utf-8")
        else:
            figure.write_html(output, include_plotlyjs=True, config={"displaylogo": False})
        print(output)
    except (KeyError, ValueError, OSError) as error:
        parser.error(str(error))
