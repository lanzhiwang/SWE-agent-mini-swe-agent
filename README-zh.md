# The 100 line AI agent that solves GitHub issues & more
一个仅用 100 行代码编写的 AI 代理, 可以解决 GitHub 问题等等.

In 2024, [SWE-bench](https://swebench.com/) & [SWE-agent](https://swe-agent.com/) helped kickstart the agentic AI for software revolution.
2024 年, [SWE-bench]() 和 [SWE-agent]() 助力启动了软件领域的智能 AI 革命.

We now ask: What if SWE-agent was 100x smaller, and still worked nearly as well?
我们现在要问: 如果 SWE-agent 的体积缩小 100 倍, 但仍然能发挥几乎同样好的作用, 那会怎么样?

`micro` is for
`micro` 是用于

- Researchers who want to benchmark, fine-tune or RL without assumptions, bloat, or surprises
  研究人员希望在不引入假设、避免臃肿和意外情况的情况下进行基准测试、微调或强化学习

- Hackers & power users who like their tools like their scripts: short, sharp, and readable
  喜欢工具如同脚本一样简洁、高效、易读的黑客和高级用户.

- Engineers who want something trivial to sandbox & to deploy anywhere
  工程师们想要一些简单的沙盒测试和部署, 可以放在任何地方.

Here's some details:
以下是一些细节:

- Minimal: Just [100 lines of python]() (+100 total for [env](), [model](), [script]()) — no fancy dependencies!
  极简: 仅需 [100 行 Python 代码]() -- 无需复杂的依赖项!

- Powerful: Resolves XX% of GitHub issues in the [SWE-bench verified benchmark]().
  功能强大: 在 [SWE-bench 验证基准测试]()中, 解决了 XX% 的 GitHub 问题.

- Friendly: Comes with two convenient UIs that will turn this into your daily dev swiss army knife!
  友好: 配备两种便捷的用户界面, 使其成为您日常开发的瑞士军刀!

- Environments: In addition to local envs, you can use docker, podman, singularity, apptainer, and more
  环境: 除了本地环境, 您还可以使用 Docker、Podman、Singularity、Apptainer 等.

- Tested: []()
  已测试:

- Cutting edge: Built by the Princeton & Stanford team behind [SWE-bench]() and [SWE-agent]().
  尖端技术: 由 [SWE-bench]() 和 [SWE-agent]() 背后的普林斯顿大学和斯坦福大学团队打造.

More motivation (for research)
更多研究动力

[SWE-agent](https://swe-agent.com/latest/) jump-started the development of AI agents in 2024. Back then, we placed a lot of emphasis on tools and special interfaces for the agent. However, one year later, as LMs have become more capable, a lot of this is not needed at all to build a useful agent! In fact, micro-SWE-agent
[SWE-agent]() 在 2024 年启动了 AI 智能体的发展. 当时, 我们非常重视智能体的工具和专用接口. 然而, 一年后, 随着语言模型 (LM) 功能的日益强大, 构建一个有用的智能体已经不再需要这些工具和接口了! 事实上, 微型 SWE-agent 已经足够强大.

- Does not have any tools other than bash — it doesn't even use the tool-calling interface of the LMs. This means that you can run it with literally any model. When running in sandboxed environments you also don't need to to take care of installing a single package — all it needs is bash.
  除了 bash 之外, 它没有任何其他工具 -- 甚至不使用语言模型的工具调用接口. 这意味着你可以用几乎任何模型运行它. 在沙盒环境中运行时, 你也无需安装任何软件包 -- 它只需要 bash.

- Has a completely linear history — every step of the agent just appends to the messages and that's it. So there's no difference between the trajectory and the messages that you pass on to the LM.
  它的历史记录完全是线性的 -- 智能体的每一步都只是简单地添加到消息中, 仅此而已. 因此, 轨迹和传递给 LM 的消息之间没有任何区别.

- Executes actions with `subprocess.run` — every action is completely independent (as opposed to keeping a stateful shell session running). This makes it trivial to execute the actions in sandboxes (literally just switch out `subprocess.run` with `docker exec`) and to scale up effortlessly.
  使用 `subprocess.run` 执行操作 -- 每个操作都是完全独立的(而不是像传统方式那样保持有状态的 shell 会话运行). 这使得在沙箱环境中执行操作变得非常简单(只需将 `subprocess.run` 替换为 `docker exec` ), 并且可以轻松扩展.

This makes it perfect as a baseline system and for a system that puts the language model (rather than the agent scaffold) in the middle of our attention.
这使得它非常适合作为基准系统, 并且对于将语言模型(而不是代理支架)置于我们关注中心的系统而言, 它也是完美的.

More motivation (as a tool)
更多动力(作为一种工具)

Some agents are overfitted research artifacts. Others are UI-heavy tools, highly optimized for a specific user experience. Both variants are hard to understand.
有些智能体是过度拟合的研究产物. 另一些则是用户界面繁重的工具, 针对特定的用户体验进行了高度优化. 这两种类型都难以理解.

`micro` strives to be
`micro` 力求成为

- Simple enough to understand at a glance
  简单易懂, 一目了然

- Convenient enough to use in daily workflows
  方便实用, 可用于日常工作流程

- Flexible to extend
  可灵活扩展

A hackable tool, not a black box.
这是一个可以被破解的工具, 而不是一个黑匣子.

Unlike other agents (including our own [swe-agent](https://swe-agent.com/latest/)), it is radically simpler, because it
与其他代理(包括我们自己的 [swe-agent]())不同, 它要简单得多, 因为

- Does not have any tools other than bash — it doesn't even use the tool-calling interface of the LMs.
  除了 bash 之外没有任何其他工具 -- 它甚至不使用 LM 的工具调用接口.

- Has a completely linear history — every step of the agent just appends to the messages and that's it.
  具有完全线性的历史 -- 代理的每一步都只是在消息后添加内容, 仅此而已.

- Executes actions with `subprocess.run` — every action is completely independent (as opposed to keeping a stateful shell session running).
  使用 `subprocess.run` 执行操作 -- 每个操作都是完全独立的(而不是保持有状态的 shell 会话运行).

## 🔥 Let's get started!

Install + run in virtual environment
在虚拟环境中安装并运行

```bash
pip install pipx && pipx ensurepath && pipx run micro-swe-agent [-v]
```

Alternative: Install in current environment
另一种方法: 在当前环境中安装

```bash
pip install micro-swe-agent && micro [-v]
```

Alternative: Install from source
另一种方法: 从源代码安装

```bash
git clone https://github.com/SWE-agent/micro-swe-agent.git
cd micro-swe-agent
pip install -e .
micro [-v]
```

## 项目功能总结

micro-SWE-agent 是一个面向软件工程任务的轻量级 AI Agent. 它可以把自然语言任务交给语言模型,
让模型通过 Bash 命令查看代码、运行测试、修改文件, 并根据命令结果继续迭代, 直到任务完成或达到限制.

项目的主要功能包括:

- 模型驱动的代码修复: 接收用户任务、GitHub Issue 或 SWE-bench 问题描述, 调用语言模型生成操作命令.

- 命令执行: 支持本地环境、Docker/Podman、Singularity/Apptainer, 以及基于 SWE-ReX 的 Docker 环境.

- 多种交互方式: 提供简单的 REPL 交互界面和基于 Textual 的终端 UI.

- 人工确认机制: 支持 human、confirm 和 yolo 模式, 可以让用户手动输入命令、确认模型动作或直接自动执行.

- GitHub Issue 自动处理: 获取 Issue 标题和正文, 克隆目标仓库到 Docker 容器, 并运行 Agent 尝试修复问题.

- SWE-bench 评测: 支持批量运行、单实例运行、任务筛选、切片、随机排序、并发 worker 和进度统计.

- 轨迹保存和查看: 把消息历史、最终结果、退出状态、模型费用和调用次数保存为 JSON, 并通过 inspector 界面浏览.

- 配置管理: 通过 YAML 配置提示词、模型参数、执行环境和 Agent 限制, 也可以通过全局 `.env` 文件保存模型名称和 API key.

- 费用与次数统计: 记录单个模型和全局模型调用的费用、调用次数, 并支持设置限制.

## 核心架构

项目的核心组件位于 `src/microsweagent/`:

- `agents/`: 定义 Agent 的任务循环和交互逻辑;

- `models/`: 封装语言模型调用、重试、费用统计和缓存控制;

- `environments/`: 封装本地或容器中的命令执行;

- `config/`: 保存 YAML 配置和 Textual CSS 样式;

- `run/`: 提供本地运行、GitHub Issue、SWE-bench 和轨迹检查命令.

这些组件通过 Protocol 或约定的接口连接, 而不是相互依赖具体实现. 例如 Agent 只需要调用模型的
`query()` 方法和环境的 `execute()` 方法, 因此可以在不修改 Agent 主循环的情况下替换模型或执行环境.

## Agent 的执行原理

一次任务的基本执行流程如下:

```bash
用户任务
  ↓
加载 Agent 配置
  ↓
创建 Model 和 Environment
  ↓
初始化 system 消息和 task 消息
  ↓
请求语言模型生成一个 Bash 动作
  ↓
解析模型返回的 Bash 代码块
  ↓
执行命令并获取输出、错误信息和退出码
  ↓
把执行结果作为新的 user observation 加入历史
  ↓
继续请求模型
  ↓
提交最终结果或达到限制后结束
```

### 1. 初始化消息历史

`DefaultAgent.run(task)` 首先清空旧的消息历史, 然后加入两条消息:

- `system` 消息: 规定模型的角色、动作格式和结束方式;

- `user` 消息: 通过 Jinja2 模板插入具体任务内容.

例如, `instance_template` 中的 `{{task}}` 会被替换为用户输入的任务或 GitHub Issue 正文.
消息历史使用列表保存, 每轮模型回答和命令观察结果都会追加到列表末尾, 因此整个轨迹是线性的.

### 2. 生成模型动作

模型通过 `Model.query(messages)` 或 LiteLLM 封装类接收完整历史, 并返回类似下面的文本:

```bash
我需要先运行测试.
\```bash
pytest -q
\```
```

Agent 当前要求每次回答只包含一个 Bash 代码块. 这样可以明确一轮中到底要执行哪个动作, 避免模型一次返回多个无法区分的命令.

### 3. 解析并执行动作

`DefaultAgent.parse_action()` 使用正则表达式提取 `bash` 代码块中的命令. 如果没有动作或出现多个动作,
Agent 会生成格式错误消息并反馈给模型, 而不是直接执行不确定的内容.

提取出的命令会交给 `Environment.execute()`:

- `LocalEnvironment` 使用 `subprocess.run()` 在宿主机执行;
- `DockerEnvironment` 使用 `docker exec` 或配置的容器执行程序;
- `SingularityEnvironment` 使用 `singularity exec` 或 `apptainer exec`;
- `SwerexDockerEnvironment` 使用 SWE-ReX 的异步 Docker runtime.

每种环境都返回类似的字典:

```python
{
    "output": "标准输出和错误输出",
    "returncode": 0,
}
```

Agent 将这个结果渲染成 observation 消息, 再放回消息历史. 模型可以根据测试失败、编译错误或文件内容决定下一步命令.

### 4. 任务结束判断

模型或命令执行结果需要包含约定的最终标记:

```bash
echo MICRO_SWE_AGENT_FINAL_OUTPUT
```

当命令输出的第一行是 `MICRO_SWE_AGENT_FINAL_OUTPUT` 时, Agent 会把后续内容作为最终结果,
抛出 `Submitted` 状态并结束循环. 达到 `step_limit` 或 `cost_limit` 时, 则以 `LimitsExceeded` 状态结束.

## 模型调用原理

`models/litellm_model.py` 对 LiteLLM 进行了统一封装. 模型配置主要包括:

- `model_name`: 模型名称;
- `model_kwargs`: 传给 LiteLLM 的额外参数, 例如 `temperature`、`api_key` 或 provider 参数;
- `cost`: 当前模型对象累计的费用;
- `n_calls`: 当前模型对象成功调用模型的次数.

调用成功后, 程序使用 LiteLLM 的费用计算器更新当前费用, 并同步更新 `GLOBAL_MODEL_STATS`.
模型请求使用 Tenacity 进行重试; 参数不支持、模型不存在、权限不足、上下文超限和认证失败等明确错误不会盲目重试.

对于 Anthropic 模型, `AnthropicModel` 会额外处理提示词缓存控制, 并且可以通过 `ANTHROPIC_API_KEYS`
配置多个 API key, 根据线程选择 key, 以减少多个并行 Agent 之间的缓存和配额冲突.

测试时可以使用 `DeterministicModel`. 它按照预先提供的文本列表依次返回结果, 不访问真实模型服务,
因此适合稳定测试 Agent 的循环、格式错误和交互流程.

## 执行环境原理

### 本地环境

本地环境直接调用 `subprocess.run()`, 使用以下信息执行命令:

- `cwd`: 命令的工作目录;
- `env`: 宿主机环境变量与配置变量的合并结果;
- `timeout`: 单条命令允许执行的最长时间;
- `stdout` 和 `stderr`: 合并为统一的输出文本;
- `returncode`: 命令退出码, 通常 0 表示成功.

本地环境适合开发和调试, 但命令会直接修改宿主机文件, 因此应谨慎执行不可信模型生成的命令.

### Docker 环境

Docker 环境初始化时启动一个后台容器, 并使用 `sleep infinity` 保持容器存活. 之后每次动作通过 `exec`
在同一个容器中运行. 这样可以保留同一任务中的文件修改、依赖安装和工作目录状态.

容器名称由随机片段生成, 避免多个任务同时执行时发生名称冲突. 容器命令还支持工作目录、环境变量、超时和额外运行参数.

### Singularity/Apptainer 环境

Singularity 环境不维护长期运行的容器, 而是在每次 `execute()` 调用时使用 `exec` 启动命令.
这适合 HPC 或共享服务器等通常没有 Docker daemon 的环境. 工作目录和环境变量通过命令参数传入镜像.

## 交互模式

`InteractiveAgent` 在基础 Agent 上增加了人工参与能力:

- human: 用户直接输入要执行的命令, 不请求模型生成动作;
- confirm: 模型动作如果没有匹配白名单正则, 就请求用户确认;
- yolo: 模型动作直接执行, 不请求确认.

用户可以使用 `/u`、`/c`、`/y` 切换模式, 也可以在命令确认时输入拒绝原因. 拒绝、格式错误和命令超时会作为可继续的反馈消息加入历史,
让模型有机会调整下一步操作.

Textual UI 将 Agent 放在后台线程运行, 主线程负责更新界面. 消息会按步骤分组, 用户可以使用快捷键浏览历史、滚动输出、切换确认模式和查看当前费用.
确认窗口通过 `threading.Event` 让 Agent 线程等待用户决定, 避免阻塞 Textual 的 UI 线程.

## GitHub Issue 处理流程

执行 GitHub Issue 命令时, 程序按以下步骤运行:

1. 将 GitHub 网页 URL 转换为 GitHub API URL;
2. 获取 Issue 标题和正文;
3. 读取 GitHub Issue Agent 配置;
4. 创建模型和 Docker 环境;
5. 从 Issue URL 提取仓库地址;
6. 将仓库克隆到容器中的 `/testbed`;
7. 把 Issue 文本作为 Agent 任务运行;
8. 将消息、费用、调用次数和最终结果保存到 `traj.json`.

如果设置了 `GITHUB_TOKEN`, 程序可以使用认证请求 GitHub API 和克隆私有仓库. 使用 token 时应注意不要让它出现在公开日志、命令历史或进程列表中.

## SWE-bench 评测流程

批量评测命令会加载指定数据集和 split, 然后可以按 instance ID 进行正则过滤、Python 切片和随机排序.
每个实例会单独创建 Docker 环境和 Agent, 防止一个任务的修改污染另一个任务.

批量执行支持:

- `--workers`: 使用线程池并行处理多个实例;
- `--redo-existing`: 控制是否重新运行已经存在于 `preds.json` 的实例;
- `--output`: 指定结果目录;
- `--filter`: 按 instance ID 正则过滤;
- `--slice`: 例如 `0:5` 只运行前 5 个实例;
- `--shuffle`: 使用固定随机种子打乱任务顺序.

每个实例都会生成轨迹文件和预测结果. `RunBatchProgressManager` 使用 Rich 显示总体进度、当前实例状态、耗时、预计剩余时间和累计费用,
并将退出状态写入 YAML 报告.

## 配置和结果文件

配置文件使用 YAML 保存, 主要分为三部分:

```yaml
agent:
  step_limit: 20
  cost_limit: 3.0

environment:
  cwd: "/testbed"
  timeout: 60

model:
  model_name: "模型名称"
  model_kwargs: {}
```

提示词模板可以使用 `{{task}}`、`{{output}}` 等 Jinja2 变量. 配置与代码分离的好处是用户可以调整模型行为、命令超时和费用限制,
而不需要修改 Python 实现.

Agent 轨迹通常保存为 JSON, 包含:

- `info.exit_status`: 例如 `Submitted` 或 `LimitsExceeded`;
- `info.submission`: 最终结果或错误信息;
- `info.model_stats.instance_cost`: 当前任务费用;
- `info.model_stats.api_calls`: 模型调用次数;
- `messages`: 完整的 system、user 和 assistant 消息历史.

这些轨迹既可以用于调试, 也可以被 inspector UI 加载并按步骤浏览.

## 设计特点和适用场景

这个项目的核心设计是保持 Agent 框架简单: 模型只需要返回 Bash 命令, 环境只需要执行命令并返回结果,
其余能力通过配置、提示词和少量状态管理实现.

它适合:

- 研究 Agent 基线、模型对比和提示词实验;
- 在沙箱中自动处理代码问题;
- 调试模型执行轨迹和命令行为;
- 运行 SWE-bench 等软件工程评测;
- 需要可读、可修改、可扩展代码的开发者.

需要注意的是, yolo 模式和本地执行环境会直接执行模型生成的命令. 对于不可信任务, 建议优先使用 Docker、确认模式和明确的资源限制.

## 面向初学者的使用指南

本节不要求你了解 Agent 的内部代码. 可以先把 micro-SWE-agent 理解成一个会操作代码仓库的助手:

1. 你用自然语言告诉它要做什么;
2. 它调用语言模型制定下一步命令;
3. 它执行命令并查看结果;
4. 它根据结果继续工作;
5. 最后返回修改结果或停止原因.

### 一、开始前需要准备什么

最少需要准备以下内容:

- Python 3.11 或更高版本;
- 一个可用的模型服务和对应 API key;
- 当前项目的运行依赖;
- 如果使用 GitHub Issue 或 SWE-bench, 还需要 Docker;
- 如果使用本地模式, 需要允许程序在当前目录执行命令和修改文件.

安装项目的常见方式如下:

```bash
# 从 Python 包安装
python -m pip install micro-swe-agent

# 或从源码安装
python -m pip install -e .
```

如果要运行 SWE-bench 或完整开发功能, 可以安装完整可选依赖:

```bash
python -m pip install -e ".[full]"
```

如果系统中 `python` 指向的不是 Python 3.11, 可以将命令中的 `python` 换成 `python3`.

### 二、第一次配置模型

最简单的方式是设置环境变量. 下面以使用某个 LiteLLM 支持的模型为例:

```bash
export MSWEA_MODEL_NAME="你的模型名称"
export MSWEA_MODEL_API_KEY="你的 API key"
```

不要把真实 API key 直接提交到 Git 仓库. 更安全的做法是只在当前终端会话中设置,
或者使用项目提供的全局配置命令:

```bash
micro-extra config setup
```

程序会依次询问:

1. 默认模型名称;
2. API key 的环境变量名称, 例如 `ANTHROPIC_API_KEY`;
3. API key 的值.

也可以单独设置配置项:

```bash
micro-extra config set --key MSWEA_MODEL_NAME --value "你的模型名称"
micro-extra config set --key MSWEA_MODEL_API_KEY --value "你的 API key"
```

查看或编辑配置文件时, 可以使用:

```bash
# 删除某个配置项
micro-extra config unset --key MSWEA_MODEL_NAME

# 使用 EDITOR 环境变量指定的编辑器打开配置文件
micro-extra config edit
```

配置文件通常位于操作系统的用户配置目录中. 程序启动时会显示实际使用的配置文件路径.

### 三、最简单的本地任务

进入你希望 Agent 操作的项目目录, 然后执行:

```bash
micro -t "查看这个项目的测试结构, 并运行最相关的测试"
```

如果没有使用 `-t` 提供任务, 程序会进入交互输入模式:

```bash
micro
```

然后在提示符中输入:

```bash
请检查当前项目中失败的测试, 找到原因并修复代码. 修复后重新运行相关测试.
```

程序会读取当前目录作为工作目录. Agent 通常会依次执行类似下面的动作:

```bash
查看目录结构 → 阅读相关文件 → 运行测试 → 修改代码 → 再次运行测试 → 返回结果
```

一个更具体的例子:

```bash
micro -t "请找到所有 TODO 注释, 先列出它们所在的文件, 再告诉我最适合优先处理的一个问题"
```

这个任务主要让 Agent 读取和分析代码, 适合第一次确认模型、配置和环境是否正常.

### 四、让 Agent 修复一个明确的问题

可以把问题、约束和验证方式一起写进任务中:

```bash
micro -t "修复用户登录超时问题. 先运行相关测试, 阅读认证模块代码, 修改源代码而不是测试文件, 最后运行相关测试确认修复有效. "
```

建议任务尽量包含以下信息:

- 问题是什么;
- 可能涉及哪些模块;
- 哪些文件允许修改;
- 希望运行哪些测试;
- 完成后如何验证.

例如:

```bash
micro -t "请修复 src/parser.py 中解析空输入时的异常. 添加必要的边界处理, 不要修改测试文件, 运行 pytest tests/test_parser.py 验证. "
```

### 五、选择交互模式

默认情况下, `micro` 使用 confirm 模式. 模型准备执行没有被白名单允许的动作时, 程序会询问你.
你可以确认、拒绝, 或者输入拒绝原因.

#### 1. confirm 模式: 推荐初次使用

```bash
micro -t "检查并修复当前项目的测试失败"
```

当程序显示类似提示时:

```bash
Execute? Enter to confirm
```

- 按 Enter: 执行命令;
- 输入拒绝原因: 不执行该命令, 并把原因反馈给模型;
- 输入 `/y`: 切换到 yolo 模式;
- 输入 `/u`: 切换到 human 模式;
- 输入 `/h`: 显示模式帮助.

#### 2. yolo 模式: 自动执行

```bash
micro -y -t "运行测试并修复失败的代码"
```

`-y` 等价于 yolo 模式, 模型动作不会逐条询问. 它适合你已经信任任务和执行环境的情况,
不建议对未知仓库直接使用.

#### 3. human 模式: 手动输入命令

在交互过程中输入 `/u` 后, 程序会让你直接输入 Shell 命令. 输入的命令会交给执行环境运行,
不会先请求模型生成命令. 这个模式适合把 micro 当成带 Agent 历史记录的交互式命令工具.

### 六、使用可视化终端界面

执行下面的命令可以使用 Textual UI:

```bash
micro -v -t "运行测试并修复失败"
```

也可以直接进入可视化交互模式:

```bash
micro --visual
```

界面会显示:

- 当前 Agent 状态;
- 当前步骤和总步骤数;
- 模型消息和命令输出;
- 累计模型费用;
- 动作确认窗口.

常用快捷键包括:

- `右方向键` 或 `l`: 下一步;
- `左方向键` 或 `h`: 上一步;
- `0`: 第一步;
- `$`: 最后一步;
- `j` 或 `↓`: 向下滚动;
- `k` 或 `↑`: 向上滚动;
- `y`: 切换到 yolo 模式;
- `c`: 切换到 confirm 模式;
- `q`: 退出.

### 七、限制执行时间和费用

可以使用 `--cost-limit` 限制一次 Agent 任务的费用:

```bash
micro --cost-limit 1.5 -t "检查并修复这个小问题"
```

传入 `0` 表示按 Agent 配置约定不启用单个 Agent 的费用限制:

```bash
micro --cost-limit 0 -t "运行一个较长的调试任务"
```

步骤数和费用也可以写在自定义 YAML 配置中:

```yaml
agent:
  step_limit: 20
  cost_limit: 2.0
```

`step_limit` 控制模型最多进行多少轮; `cost_limit` 控制单个 Agent 的模型费用. 限制的目的是避免模型陷入循环或意外消耗过多预算.

### 八、保存和查看运行轨迹

交互模式可以使用 `-o` 保存轨迹:

```bash
micro -o runs/login-fix.traj.json -t "修复登录模块中的测试失败"
```

轨迹中包含:

- Agent 的消息历史;
- 模型费用和调用次数;
- 退出状态;
- 最终提交内容或错误信息.

保存后可以使用 inspector 浏览:

```bash
micro-extra inspect runs/login-fix.traj.json
```

如果一个目录中有多个 `.traj.json` 文件, 也可以直接打开目录:

```bash
micro-extra inspect runs/
```

Inspector 中可以按步骤查看模型消息、命令和命令输出, 适合回答“模型刚才为什么这么做”这类问题.

### 九、自动处理 GitHub Issue

如果你有一个公开 GitHub Issue, 可以使用:

```bash
micro-extra github-issue \
  --issue-url "https://github.com/组织名/仓库名/issues/123"
```

也可以使用短别名:

```bash
micro-extra gh \
  --issue-url "https://github.com/组织名/仓库名/issues/123"
```

程序会:

1. 调用 GitHub API 获取 Issue 标题和正文;
2. 提取仓库地址;
3. 启动 Docker 容器;
4. 将仓库克隆到容器的 `/testbed`;
5. 让 Agent 分析 Issue、修改代码和运行测试;
6. 将轨迹保存为当前目录的 `traj.json`.

对于需要认证的 GitHub API 或私有仓库, 可以设置:

```bash
export GITHUB_TOKEN="你的 GitHub token"
micro-extra github-issue \
  --issue-url "https://github.com/组织名/仓库名/issues/123" \
  --yolo
```

使用 token 时不要把它写进公开脚本、日志或提交记录中. 首次使用 GitHub Issue 命令前, 还要确认本机 Docker 服务正在运行.

### 十、使用自定义 GitHub Issue 配置

默认使用内置的 `github_issue.yaml`. 如果需要调整模型、Docker 工作目录、环境变量或 Agent 提示词,
可以复制一份配置并通过 `-c` 指定:

```bash
cp src/microsweagent/config/github_issue.yaml ./my-github.yaml
micro-extra github-issue \
  --config ./my-github.yaml \
  --issue-url "https://github.com/组织名/仓库名/issues/123"
```

常见配置结构如下:

```yaml
agent:
  cost_limit: 3.0
  step_limit: 0
  mode: confirm

environment:
  image: "python:3.11"
  cwd: "/testbed"
  timeout: 60

model:
  model_kwargs:
    temperature: 0.0
```

通常只需要修改 `model`、`environment` 和 `agent` 三个区域, 不建议初学者直接修改复杂的系统提示词模板.

### 十一、运行单个 SWE-bench 实例

SWE-bench 是一个软件工程评测数据集. 运行它通常需要:

- 安装项目的完整依赖;
- 可以访问数据集;
- Docker 服务正常运行;
- 可用的模型配置.

先运行指定的实例 ID:

```bash
micro-extra swebench-single \
  --subset lite \
  --split dev \
  --instance "django__django-12345"
```

也可以传入数字索引, 选择排序后的第 N 个实例:

```bash
micro-extra swebench-single \
  --subset lite \
  --split dev \
  --instance 0
```

单实例模式适合第一次尝试 SWE-bench, 因为它只运行一个任务, 日志更容易阅读, 也更容易定位配置或 Docker 问题.

### 十二、批量运行 SWE-bench

例如只运行 Lite 数据集的前 5 个任务:

```bash
micro-extra swebench \
  --subset lite \
  --split dev \
  --slice 0:5 \
  --output ./swebench-results
```

使用两个 worker 并行运行:

```bash
micro-extra swebench \
  --subset lite \
  --split dev \
  --slice 0:10 \
  --workers 2 \
  --output ./swebench-results
```

只运行 instance ID 以 `django__` 开头的任务:

```bash
micro-extra swebench \
  --subset lite \
  --split dev \
  --filter '^django__' \
  --output ./django-results
```

重新运行已经存在于 `preds.json` 中的实例:

```bash
micro-extra swebench \
  --subset lite \
  --split dev \
  --output ./swebench-results \
  --redo-existing
```

批量结果目录通常包含:

- `preds.json`: 每个实例的模型结果或补丁;
- `<instance_id>/<instance_id>.traj.json`: 单个实例的详细轨迹;
- `exit_statuses_<timestamp>.yaml`: 实例退出状态汇总.

### 十三、如何选择合适的使用方式

可以按照下面的顺序选择:

| 目标                    | 推荐命令                                            |
| ----------------------- | --------------------------------------------------- |
| 只想测试配置是否可用    | `micro -t "列出当前目录文件"`                       |
| 希望安全地修复本地项目  | `micro -t "修复测试失败"`, 使用默认 confirm 模式    |
| 已经确认环境和任务安全  | `micro -y -t "运行测试并修复问题"`                  |
| 想查看每一步模型行为    | `micro -v -o trajectory.traj.json`                  |
| 处理 GitHub Issue       | `micro-extra github-issue --issue-url URL`          |
| 调试一个 SWE-bench 任务 | `micro-extra swebench-single --instance ID`         |
| 运行一批评测任务        | `micro-extra swebench --slice 0:5 --output results` |
| 复盘之前的 Agent 行为   | `micro-extra inspect trajectory.traj.json`          |

### 十四、常见问题排查

#### 找不到模型或 API key

检查环境变量:

```bash
printf '%s\n' "$MSWEA_MODEL_NAME"
printf '%s\n' "${MSWEA_MODEL_API_KEY:+API key is set}"
```

如果没有配置, 可以重新运行:

```bash
micro-extra config setup
```

#### Docker 命令失败

先确认 Docker 可以正常运行:

```bash
docker version
docker run --rm python:3.11 python --version
```

如果只使用本地模式, 不需要 Docker; 如果使用 GitHub Issue 或 SWE-bench, 则必须解决 Docker 环境问题.

#### Agent 一直重复或没有结束

可以采取以下措施:

- 在任务中明确说明完成条件和测试命令;
- 设置 `--cost-limit`;
- 在 YAML 中设置 `step_limit`;
- 先使用 confirm 模式观察它执行的命令;
- 将任务拆成更小的步骤.

#### 模型返回格式错误

Agent 要求模型返回一个 Bash 代码块. 如果模型经常返回其他格式, 可以检查配置中的
`system_template` 和 `format_error_template`, 确保模型知道动作格式要求.

#### 如何停止正在运行的任务

通常可以按 `Ctrl+C`. 交互模式会捕获中断并保存轨迹; 批量评测会尝试取消尚未开始的任务.
如果使用本地环境, 已经执行的命令或已经修改的文件不会因为按下 `Ctrl+C` 自动回滚.

### 十五、安全建议

对于不熟悉的仓库或不可信任务, 建议遵循以下原则:

1. 优先使用 Docker, 而不是直接使用本地环境;
2. 初次运行使用 confirm 模式, 不要直接使用 `-y`;
3. 设置合理的费用和步骤限制;
4. 在独立的 Git 工作树或临时目录中运行;
5. 不要把 API key、GitHub token 或其他密钥写入提示词、配置提交或日志;
6. 检查 Agent 生成的命令, 特别是删除文件、安装软件和修改系统配置的命令;
7. 运行结束后通过轨迹文件复盘模型做过的操作.

如果你完全不了解 Agent, 建议先执行“列出文件”和“运行测试”这类只读任务, 确认模型和配置正常后, 再让它修改代码.
