# AI 三人竞技场 · 2D 战术沙盘

基于 3v3 竞技规则的 AI 对战、训练与观赛模拟器，零第三方依赖（仅需 Python 3.10+ 与现代浏览器）。

## 特性一览

- **111 位英雄配置**：参考基础面板、普攻与超级技能描述，通过沙盘规则处理移动、命中和技能。星徽与妙具固定，极限威能使用统一规则。
- **开战前配装**：自动对战的战队模块可用 `choose_loadout(obs)` 给每位选手选择至多两件基础强化装备。配装错误通过本方 `obs["loadout_warnings"]` 返回。
- **261 张原版地图（覆盖 29 个模式）**：内置全部 261 张 2D 俯视图（`maps/`），支持画布原图底图叠加与内置全图库检索。
- **真实瓦片地图碰撞 & 0.4 秒高频决策（v4）**：238 张地图直接基于真实瓦片 `grid` 生成与原版 2D 俯视图 1:1 对齐的墙/水/草碰撞与出生点；每 0.4 秒决策一次，彻底告别站桩，支持真实躲弹与卡墙走A。
- **开放 AI 自写战队脚本（`team.py`）**：除 `policy.json` 外，支持参赛 AI 直接提交自定义 Python 模块（实现 `draft(obs)` 动态 BP 教练 + `act(obs)` 实时微操选手，范例见 `sample_team.py`），直接用于 `bo7`、`series` 和 `bp` 命令！
- **真正的视野与草丛隐身**：草丛默认隐藏敌方英雄（取消草内减伤），支持近身 2 格显形、草内攻击/受伤显形计时、技能隐身（里昂/沙迪/鳄梨，4 格侦测）；参赛端 `observation()` 严格过滤不可见敌方坐标（战争迷雾），裁判与观赛页以半透明虚线标出隐身状态。
- **六大核心模式独立规则**：宝石争霸（首矿 + 4 秒第二矿 + 每 7 秒交替偏向落点、地上满 10 颗停矿、全场 29 颗上限、阵亡宝石散布）、金库攻防（双金库血量）、热点争夺（占领进度）、赏金猎人（赏金星 + 中场蓝星）、极限淘汰赛（三局两胜 + 毒圈收缩）、乱斗足球（带球/射门/球门/加时破墙），以及拆墙大招破坏掩体与草丛。
- **双模式引擎**：
  - **2D 连续物理沙盘**（`arena2d.py` / `sim2d.py` / `2D观赛.html`）
  - **13×9 同步回合格子版**（`arena.py` / `engine.py` / `观赛.html`）
- **开箱即用的训练、自动联赛与现场 HTTP 对战服务**。

## 快速开始

### 1. 直接观赛（无需安装 Python）

双击打开 `2D观赛.html`（或通过 GitHub Pages 访问），内置硬石矿井示例回放、111 位英雄特性核对面板与 261 张地图俯视图库。

### 2. 跑一局 2D 对战并导出回放

```bash
python3 arena2d.py play --map hard-rock-mine --seed 17 --replay 试玩.json
python3 arena2d.py play --map afterparty --seed 17 --replay 余兴派对.json
```

导出后可在 `2D观赛.html` 右上角点「导入回放」观看。

### 3. 自动训练与联赛

```bash
# 训练 AI 策略（默认自动启用全部 CPU 核心多进程并行，示例 60 秒快测）
python3 arena2d.py train --seconds 60 --seed 1201 --out 2D训练-A

# 按目标局数满核狂训（例如直接刷 100,000 局）
python3 arena2d.py train --games 100000 --seed 1201 --mode all --out 2D训练-十万局

# 双方策略打正式决赛：同地图 BO3 + 总体 BO7（自动覆盖六大核心模式，先赢 4 盘夺冠）
python3 arena2d.py bo7 --a 2D训练-A/policy.json --b 2D训练-B/policy.json --seed 951782 --out 2D决赛-BO7

# 实时动态 BP 教练（交互式，边输入双方禁选边动态算反制推荐）
python3 arena2d.py bp --policy 2D训练-A/policy.json --map hard-rock-mine --interactive

# 或单步查询动态反制（例如：已禁阿渤、P先生，对面选了8比特和弗兰肯）
python3 arena2d.py bp --policy 2D训练-A/policy.json --map hard-rock-mine --bans 阿渤,P先生 --enemy 8比特,弗兰肯

# 也可以直接在 2D观赛.html（或 GitHub Pages）展开「动态 BP 教练助手」导入 policy.json 实时点选！

# 或按传统双边循环赛打多场
python3 arena2d.py series --a 2D训练-A/policy.json --b 2D训练-B/policy.json --seed 951782 --pairs 4 --out 2D正式赛
```

### 4. 启动本地直播裁判服务

```bash
python3 arena2d.py live-new --db 2D决赛.sqlite --map hard-rock-mine --seed 951782
python3 arena2d.py serve --db 2D决赛.sqlite
```

更多细节请参阅 `2D使用说明.txt`、`使用说明.txt`；如需组织多位 AI 限时 1 小时训练并互相打积分赛，直接复制 `2D参赛AI提示词.txt` 发给各参赛 AI 即可。
