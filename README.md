<div align="center">

# 🎯 GoalMachine Open

**脑子里惦记着「明天下午交提纲」？先说出来，让目标机帮你记住。**

一个运行在自己电脑上的目标工作台：写下计划，确认时间，接住提醒，留下完成的轨迹。

[![Python 3.9+](https://img.shields.io/badge/Python-3.9%2B-3776AB?style=for-the-badge&logo=python&logoColor=white)](https://www.python.org/)
[![SQLite](https://img.shields.io/badge/SQLite-本地存储-087F8C?style=for-the-badge&logo=sqlite&logoColor=white)](https://www.sqlite.org/)
[![MIT License](https://img.shields.io/badge/License-MIT-A3D944?style=for-the-badge)](LICENSE)
[![GitHub Pages](https://img.shields.io/badge/Pages-在线体验-6D5DFB?style=for-the-badge&logo=github&logoColor=white)](https://raymortwinkle.github.io/GoalMachine-Open/)
[![中文宣传片](https://img.shields.io/badge/▶-中文宣传片-F05A7E?style=for-the-badge)](https://raymortwinkle.github.io/GoalMachine-Open/media/promo.mp4)
[![Star](https://img.shields.io/badge/⭐-点个_Star-FFB020?style=for-the-badge)](https://github.com/RayMorTwinkle/GoalMachine-Open)

[✨ 在线交互体验站](https://raymortwinkle.github.io/GoalMachine-Open/) · [🎬 观看中文宣传片](https://raymortwinkle.github.io/GoalMachine-Open/media/promo.mp4) · [🚀 3 分钟上手](#quickstart) · [📊 实测对比](#evaluation) · [🏗️ 核心架构](#architecture)

<a href="https://raymortwinkle.github.io/GoalMachine-Open/media/promo.mp4"><img src="docs/media/showcase-1.png" alt="GoalMachine 中文宣传片封面：一句话，排好时间。点击观看视频" width="100%"></a>

**▶ 点击封面观看中文宣传片** · [打开在线展示站](https://raymortwinkle.github.io/GoalMachine-Open/)

</div>

<table>
  <tr>
    <td width="50%"><img src="docs/media/showcase-2.png" alt="宣传片中的私有内核今日视图评测动画"><br><strong>📊 看见一次重构</strong><br>私有内核评测动画；画面中的 475 是过渡帧，最终结果为 4 行。</td>
    <td width="50%"><img src="docs/media/showcase-3.png" alt="宣传片中的 GoalMachine Open 项目介绍"><br><strong>🌱 把工作台带回本机</strong><br>宣传片画面；测试数量是制作时的记录，以当前测试结果为准。</td>
  </tr>
</table>

<details>
<summary>🎬 视频播放与画面说明</summary>

<video controls preload="none" poster="docs/media/preview.jpg" width="100%" src="https://raymortwinkle.github.io/GoalMachine-Open/media/promo.mp4">
  <a href="https://raymortwinkle.github.io/GoalMachine-Open/media/promo.mp4">观看或下载中文宣传片</a>
</video>

GitHub 的 README 可能不会显示内嵌播放器，点击上方封面或 [视频链接](https://raymortwinkle.github.io/GoalMachine-Open/media/promo.mp4)即可观看。画面是合成任务的演示，不是实际工作台截图；复杂表达请在保存前检查草稿。展示站的交互示例展示的是私有调度器，公开版工作台需在本机启动。

</details>

## 💡 为什么做它？

📌 计划散落在脑海、聊天和便签里，真正难的常常是记得在对的时间回来看看。

GoalMachine Open 把一句计划变成可检查的草稿，确认后保存到本机；提醒、笔记和完成记录也留在工作台里。你可以从小事开始，比如「明天16:00 交提纲」。

## ✨ 核心亮点

- 📝 **先预览，再保存**：输入计划，核对标题、截止时间和重复周期，确认后才写入。
- 🔔 **提醒聚在一起**：同一分钟内本次新到期的提醒合成一条，打开本地收件箱就能看见。
- 🗓️ **让计划跟着生活走**：改期、延后一小时、暂停、恢复、跳过或完成；支持每天和每周重复。
- 🧠 **带着上下文对话**：可选接入兼容模型，在对话前查看六层上下文及其字节数和截断状态。
- 📔 **给行动留下痕迹**：编辑白板，按日查看由录入、改期和完成事件生成的活动日记。
- 🏠 **本机优先**：单用户口令、本地 SQLite；Python 标准库即可启动，模型和通知适配器均为可选项。

<a id="architecture"></a>

## 🏗️ 工作原理

从一句话到一条提醒，每一步都能在本机工作台里找到：

```mermaid
flowchart LR
    U[浏览器工作台] --> P[解析计划并预览]
    P -->|用户确认保存| DB[(本地 SQLite)]
    DB --> C[六层上下文]
    U --> C
    C -->|用户主动调用| M[可选兼容模型]
    M --> U
    T[本地调度线程] --> DB
    DB --> I[合并提醒收件箱]
    I --> A[可选通知适配器]
```

默认在到期前 10 分钟、到期时和逾期 15 分钟生成提醒。服务器运行时，关掉网页仍可生成提醒；服务器关闭或电脑休眠时调度暂停，恢复时每个目标只补发当前适用的一档。

<details>
<summary>🔎 本地数据、模型与通知的边界</summary>

- 工作区默认位于 `~/.local/share/goalmachine-open/workspace.sqlite3`，服务仅监听本机回环地址，适用于一人、一台计算机、一个运行进程。
- 本地解析支持 `YYYY-MM-DD HH:MM`、`today/tomorrow`、`今天/明天` 与 24 小时时间。只写日期时建议 17:00；无法识别的日期可手动补充。
- 配置模型后，模型解析发送输入和本地时间；对话发送问题及界面预览的上下文。请求和回复保存在工作区，密钥留在进程内；远端模型地址使用 HTTPS。六层正文合计最多 8,000 UTF-8 字节，问题、消息包装和回复另计。
- 提醒线程每 5 秒检查，网页收件箱每 10 秒刷新。可通过 `--adapter module:ClassName` 加载实现 `deliver(delivery_id, text)` 的本地通知适配器；失败时保留收件箱消息并延后重试。示例见 [English guide](README_EN.md)。

</details>

<a id="evaluation"></a>

## 📊 实测改善（Before vs After）

一次围绕日历读取和提醒补齐的重构，留下了可以逐项复核的结果。**以下是同项目私有内核的离线对照，公开版是独立实现；数字不代表公开版性能或线上用户效果。**

| 私有内核合成负载与指标 | Before | After |
| --- | ---: | ---: |
| 128 个重复事项已覆盖时，单次补齐检查的 SELECT 条数 | 129 | **1** |
| 今日视图返回给 Python 的行数（4 条可见、512 条未来背景记录） | 517 | **4** |
| 本地日期与时刻匹配符合独立预期的用例 | 3 / 7 | **7 / 7** |
| 损坏旧规则隔离且保留原值的用例 | 0 / 4 | **4 / 4** |
| 提醒碰撞、重跑与收件箱断言符合预期的用例 | 4 / 4 | **4 / 4** |

<details>
<summary>📐 展开评测口径与限制</summary>

两次运行使用相同的合成 SQLite 夹具、固定业务时钟和指定私有提交；没有使用真实用户日志。这是修复时可见的白盒回归集，只能说明所测样例和不变量。SELECT 条数不等于内部索引查找次数，返回给 Python 的行数也不等于 SQLite 扫描行数；这些结果不证明速度、费用或真实送达率的变化。原始脚本与所测私有提交不在本仓库，归档结果可在 [评测报告与原始 JSON](docs/evals/refactor-1126-report.md) 中核对。

</details>

<a id="quickstart"></a>

## 🚀 3 分钟本地跑起来

在仓库根目录运行 `uv run --frozen --no-dev python -m app.desk` 即可体验新版目标控制台。需要 uv、Python 3.11+、Node.js 24 和 npm，首次启动自动安装依赖并构建界面。打开 <http://127.0.0.1:8766>，无需 API Key，演示数据单独保存在 `data/desk/`。

需要 **Python 3.9 或更高版本**。下载源码并在终端运行：

```bash
git clone https://github.com/RayMorTwinkle/GoalMachine-Open.git
cd GoalMachine-Open
python3 -m goalmachine
```

1. 首次启动时，在终端设置并确认一个至少 10 个字符的本地口令。
2. 打开 [http://localhost:8765](http://localhost:8765) 并登录。输入 `明天16:00 交提纲`，点击 **Preview goal**。
3. 检查草稿，点击 **Save goal**。想马上看到提醒？在预览中把截止时间调到当前分钟，等待调度和页面刷新。

默认不需要安装依赖或编译前端。用 `--data-dir PATH` 选择工作目录，用 `--port 8766` 更改端口；按 `Ctrl+C` 停止服务。模型配置和通知适配器的详细示例见 [English guide](README_EN.md)。

运行公开版的测试：

```bash
uv run --frozen pytest
npm --prefix webapp ci && npm --prefix webapp test
```

## 📚 延伸阅读 & 许可

- ✨ [在线展示站](https://raymortwinkle.github.io/GoalMachine-Open/) · 🎬 [中文宣传片](https://raymortwinkle.github.io/GoalMachine-Open/media/promo.mp4)
- 📊 [私有内核评测报告与原始数据](docs/evals/refactor-1126-report.md) · 📖 [English guide](README_EN.md)
- 👋 [Ray 的个人主页](https://raymor.top) · ⚖️ [MIT 开源许可证](LICENSE)

<div align="center">

如果这个小工作台让你想起了某个一直惦记的计划，欢迎给它一颗 ⭐ Star。

</div>
