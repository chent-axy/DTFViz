# DFTViz 1.0

DFTViz 是一个在本机运行的计算化学可视化工具。打开 Gaussian 输出、分子或晶体结构、Cube 密度文件和 CSV 位点表，在同一个窗口里检查键长、比较电荷与能量，或把当前视图导出为能离线打开的交互式 HTML。

![苯环优化后的三维结构、C1 电荷与 C1–C2 距离](docs/benzene.png)

## 快速开始

使用 Python 3.11 或更高版本、Tkinter 和支持 WebGL 的浏览器。以下命令适用于 Windows PowerShell。查看已有数据和运行示例只需安装 Python 依赖。

```powershell
git clone https://github.com/chent-axy/DTFViz.git
cd DTFViz
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe app.py
```

安装完成后也可以双击 `DFTViz.cmd`。程序在 `127.0.0.1` 的随机端口启动，优先使用 Edge 独立窗口。需要自己选择浏览器时，在 `app.py` 后加 `--no-window` 并打开终端打印的地址。

## 先试三个示例

| 左侧项目 | 操作 | 可核对的结果 |
| --- | --- | --- |
| 苯环几何优化 | 切换“初始”和“优化后”，观察 C1–C2，再打开“反应能量” | 键长从 1.4000 Å 变为 1.3966 Å，SCF 能量降低约 0.01930 eV |
| Mulliken 电荷 | 在“项目参数”中将热力图改为分组柱状图，筛选 `C*` | 优化后六个碳原子的净电荷均为 −0.128553 e |
| 水分子电子密度 | 选择 O1 为锚点，将切片方向改为 YZ | 切面经过三个原子，示例网格积分约为 9.99952 e |

![水分子的电子密度等值面和沿分子平面的切片](docs/water.png)

示例来自 Gaussian 16 的 B3LYP/6-31G(d) 气相计算。[苯环项目](examples/benzene.toml)使用优化起点与终点的坐标、SCF 电子能和 Mulliken 净电荷。[水分子 Cube](examples/water.cube) 对原网格按 5 × 5 × 5 个格点分块取均值，舍去边缘不完整的分块，得到 36 × 44 × 38 的演示网格。定量分析密度细节时请加载原始分辨率的 Cube。

## 导入自己的数据

点击 **打开项目或数据** 选择文件。修改 **项目参数** 后点击 **应用并预览**，也可以在同一窗口直接编辑 TOML。

| 文件 | 读取和显示方式 |
| --- | --- |
| Gaussian `.out`、`.log` | 显示最后一次完整 `SCF Done` 对应的结构、能量与任务结束状态。包含不同体系或方法的多段作业需先拆分。 |
| `.xyz`、`.extxyz`、`.cif` | 通过 ASE 读取结构，支持旋转、测距、标注和按元素着色。周期测距和扩胞需要相应的晶格矢量。 |
| `.cube`、`.cub` | 读取单标量场，支持电子密度和自旋密度。网格轴须与坐标轴同向，坐标单位为 Bohr。界面以 Å 和 e/Å³ 显示。 |
| `.csv` | 选择构型列、位点列和数值列，绘制热力图或分组柱状图。每个构型与位点组合需要唯一的数值。 |
| `.toml` | 将多份结构、位点属性、能量、密度或振动数据连接为一个项目。相对路径以 TOML 文件所在目录为准。 |

**另存项目** 保存设置、当前视图和原始文件引用。移动项目时请一并移动数据文件并保留相对目录。**导出 HTML** 会嵌入图形脚本和可视化数据，适合直接分享。结构和分析图还可以导出 PNG，图表数据可导出 CSV。

### 配置多构型项目

复制 [examples](examples) 目录后，修改 `benzene.toml` 中的 `[structures]` 和 `[data]` 即可复用示例。各构型的原子顺序必须一致。位点使用元素符号加从 1 起算的全局原子序号，例如苯中第一个氢是 `H7`。CSV 与结构联动时需覆盖每个构型的全部原子。

```toml
[view]
kind = "structure"
title = "优化前后"
output = "compare.html"

[structures]
initial = "before.xyz"
optimized = "after.xyz"

[structure]
measure = ["C1", "C2"]
show_bonds = true
bond_factor = 1.16
```

更多分析可按需加入项目配置。

- **位点与能量**　在 `[metrics]` 指定 CSV 数值列和显示单位。用 `[analysis]` 指定参考构型、分层高度差及吸附物编号。在 `[[energy.sources]]` 中指定构型列和以 eV 为单位的能量列，见[完整示例](examples/benzene.toml)。
- **CP2K 投影态密度**　在 `[pdos]` 设置 `root` 和 `directories`，按构型映射任务目录。目录需包含 `run.inp`、`run.out` 和双自旋的 `*-ALPHA_listN-1.pdos`、`*-BETA_listN-1.pdos`。每个 `&LDOS` 块用 `LIST` 指定单个原子。程序展示占据态投影和高斯展宽曲线。
- **差分密度**　在 `[density.files.构型名]` 指定 `electron` 和 `fragments` 文件列表。程序校验网格和原子坐标后，从全体系密度减去片段密度之和。`stride` 控制显示采样，积分使用文件内的完整网格。
- **虚频动画**　在 `[[vibration.modes]]` 中设置 `state`、`number`、`frequency`（虚频绝对值，cm⁻¹）、`file` 和测距原子对 `pairs`。向量文件按原子顺序每行提供 `x y z dx dy dz`，前三列为参考坐标（Å）。可下载 XYZ 轨迹，在 `[vibration]` 设置 `movies = true` 可生成 GIF 和 MP4。

## 命令行与测试

激活虚拟环境后，可从项目根目录直接启动指定文件、生成离线 HTML 或运行回归测试。

```sh
python app.py examples/water.cube
python render.py examples/benzene.toml
python render.py examples/charges.toml
python -m unittest discover -s tests -v
```

`render.py` 按 `[view].output` 写入 HTML。应用的最近记录和预览缓存位于 `.local/`。可选的 `.local/examples.toml` 支持用 `[[projects]]` 添加个人快捷入口，每项填写 `title`、`subtitle` 和相对于程序目录的 `path`。
