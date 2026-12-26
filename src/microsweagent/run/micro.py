#!/usr/bin/env python3

"""在本地环境中运行 micro-SWE-agent 的命令行入口.

本文件提供两种用户界面:

- micro: 简单的 REPL 风格交互界面;
- micro -v: 基于 Textual 的分页/可视化界面.

更多使用说明:
https://micro-swe-agent.com/latest/usage/micro/
"""

import os  # 读取本地配置路径等环境变量.
from pathlib import Path  # 处理配置文件和输出文件路径.
from typing import Any  # 标注交互函数返回的通用类型.

import typer  # 根据函数签名生成命令行参数和帮助信息.
import yaml  # 读取 YAML 格式的 Agent 配置文件.
from prompt_toolkit.formatted_text import HTML  # 为终端提示栏提供带样式的文本.
from prompt_toolkit.history import FileHistory  # 将历史输入保存到文件, 便于下次检索.
from prompt_toolkit.shortcuts import PromptSession  # 创建支持多行输入和历史记录的会话.
from rich.console import Console  # 输出颜色、粗体等终端富文本.

from microsweagent import Environment, Model, global_config_dir
from microsweagent.agents.interactive import InteractiveAgent
from microsweagent.agents.interactive_textual import AgentApp
from microsweagent.config import builtin_config_dir, get_config_path
from microsweagent.environments.local import LocalEnvironment
from microsweagent.models import get_model
from microsweagent.run.extra.config import configure_if_first_time
from microsweagent.run.utils.save import save_traj

# 默认配置文件路径.
# MSWEA_LOCAL_CONFIG_PATH 允许用户通过环境变量覆盖内置配置, 例如:
#   MSWEA_LOCAL_CONFIG_PATH=/home/user/my-local.yaml micro
# 如果没有设置环境变量, 则使用项目内置配置目录中的 local.yaml.
DEFAULT_CONFIG = Path(
    os.getenv("MSWEA_LOCAL_CONFIG_PATH", builtin_config_dir / "local.yaml")
)

# highlight=False 表示不要让 Rich 自动突出显示终端文本中的特定内容,
# 由本程序在需要的地方显式使用 [bold]、[yellow] 等 Rich 标记.
console = Console(highlight=False)

# 创建 Typer 应用对象.
# 后面的 @app.command 会把 main() 注册成命令行入口, 安装后可以通过 micro 命令调用.
app = typer.Typer(rich_markup_mode="rich")

# 创建交互式输入会话, 并将历史保存到全局配置目录.
# 例如用户之前输入过"修复测试失败", 下次可以用方向键或 Ctrl+R 找回这条任务.
# 使用全局配置目录而不是当前目录, 可以让不同项目共享命令历史, 且不会污染代码仓库.
prompt_session = PromptSession(
    history=FileHistory(global_config_dir / "micro_task_history.txt")
)


def run_interactive(
    model: Model,
    env: Environment,
    agent_config: dict,
    task: str,
    output: Path | None = None,
) -> Any:
    """使用简单的 REPL 界面运行交互式 Agent.

    Args:
        model: 已初始化的模型对象, 例如 LitellmModel 或 AnthropicModel.
        env: 命令执行环境; 这里通常是 LocalEnvironment.
        agent_config: Agent 配置字典, 例如 mode、cost_limit、system_template 等.
        task: 用户要求 Agent 解决的问题, 例如"修复当前项目中的测试失败".
        output: 可选的轨迹保存路径, 例如 Path("trajectory.json").

    为什么单独封装:
        CLI 参数解析和 Agent 执行属于不同职责. 把执行逻辑放在函数中, 既能让
        main() 保持简洁, 也便于未来从其他入口复用 REPL 运行流程.
    """
    # 创建交互式 Agent. **agent_config 将 YAML 中的配置字段展开成关键字参数,
    # 例如 {"mode": "confirm", "cost_limit": 3.0}.
    agent = InteractiveAgent(
        model,
        env,
        **agent_config,
    )

    # 先使用 None 表示任务尚未返回退出状态和最终结果.
    # 如果用户按 Ctrl+C, finally 仍然可以把这两个状态保存到轨迹文件.
    exit_status, result = None, None
    try:
        # 运行 Agent, 返回任务退出状态和最终结果.
        # 例如 exit_status 可能是 "Submitted", result 可能是模型生成的补丁摘要.
        exit_status, result = agent.run(task)
    except KeyboardInterrupt:
        # 用户主动按 Ctrl+C 时给出友好提示, 而不是显示完整异常堆栈.
        console.print("\n[bold red]KeyboardInterrupt -- goodbye[/bold red]")
    finally:
        # 只在调用者指定 output 时保存轨迹.
        # 这样普通交互仍然可以只在终端运行, 批处理或调试时再显式保存记录.
        if output:
            save_traj(agent, output, exit_status=exit_status, result=result)

    # 返回 Agent 对象, 便于调用方继续读取历史、统计数据或其他运行状态.
    return agent


def run_textual(
    model: Model,
    env: Environment,
    agent_config: dict,
    task: str,
    output: Path | None = None,
) -> Any:
    """使用 Textual 可视化界面运行 Agent.

    参数与 run_interactive() 基本一致. output 参数保留在接口中, 是为了让两种
    UI 的调用方式保持一致; 当前实现始终将 Textual 轨迹写入当前目录的 traj.json.
    """
    # AgentApp 负责创建 Textual 界面, 并在界面中管理 Agent 的运行状态.
    agent_app = AgentApp(
        model,
        env,
        task,
        **agent_config,
    )
    try:
        # 启动 Textual 应用. 该调用通常会接管终端并显示交互式界面.
        agent_app.run()
    except KeyboardInterrupt:
        # Textual 模式下使用 Typer 输出退出信息, 避免显示无关的异常堆栈.
        typer.echo("\nKeyboardInterrupt -- goodbye")
    finally:
        # 保存 Textual Agent 的轨迹和最终状态.
        # 当前代码没有使用传入的 output 参数, 而是固定写入 traj.json;
        # 保持这一行为不变, 并在注释中明确说明, 避免调用者误以为 output 生效.
        save_traj(
            agent_app.agent,
            Path("traj.json"),
            exit_status=agent_app.exit_status,
            result=agent_app.result,
        )


# 将 main() 注册为 Typer 命令.
# help=__doc__ 使用本文件顶部的模块说明作为命令帮助文本,
# 因此执行 micro --help 时可以直接看到两种界面和文档地址.
@app.command(help=__doc__)
def main(
    visual: bool = typer.Option(
        False, "-v", "--visual", help="Use visual (pager-style) UI (Textual)"
    ),
    model_name: str | None = typer.Option(
        None,
        "-m",
        "--model",
        help="Model to use",
    ),
    task: str | None = typer.Option(
        None, "-t", "--task", help="Task/problem statement", show_default=False
    ),
    yolo: bool = typer.Option(False, "-y", "--yolo", help="Run without confirmation"),
    cost_limit: float | None = typer.Option(
        None, "-l", "--cost-limit", help="Cost limit. Set to 0 to disable."
    ),
    config_spec: Path = typer.Option(
        DEFAULT_CONFIG, "-c", "--config", help="Path to config file"
    ),
    output: Path | None = typer.Option(None, "-o", "--output", help="Output file"),
) -> Any:
    """解析 CLI 选项, 加载配置并启动对应的用户界面.

    Args:
        visual: 是否使用 Textual 可视化界面.
            默认 False, 执行 `micro` 时使用简单 REPL; 指定 -v 或 --visual 后使用
            Textual 界面.
        model_name: 临时指定模型名称.
            例如 `-m anthropic/claude-...`; 不提供时由模型配置和环境变量解析.
        task: 直接从命令行传入任务文本.
            例如 `-t "修复 pytest 失败"`; 不提供时程序会交互式询问任务.
        yolo: 是否跳过 Agent 的操作确认.
            默认 False 使用 confirm 模式; 指定 -y 后使用 yolo 模式.
        cost_limit: 本次 Agent 的费用限制.
            例如 `-l 1.5` 设置上限, `-l 0` 按 Agent 配置约定禁用费用限制.
        config_spec: 配置文件路径.
            默认使用 DEFAULT_CONFIG, 也可以通过 `-c custom.yaml` 指定其他文件.
        output: 交互模式下可选的轨迹输出路径.
            run_interactive() 会使用该路径; 当前 run_textual() 实现固定保存为 traj.json.
    """
    # 首次运行时引导用户完成必要配置, 例如模型名称或 API key 设置.
    # 这样后续 get_config_path() 读取配置时可以得到可用的配置文件.
    configure_if_first_time()

    # 解析配置路径并读取 YAML 文件.
    # read_text() 得到文本, yaml.safe_load() 将其转换为 Python 字典, 例如:
    # {
    #     "model": {"model_name": "...", "model_kwargs": {...}},
    #     "env": {"cwd": "/testbed"},
    #     "agent": {"cost_limit": 3.0}
    # }
    config = yaml.safe_load(get_config_path(config_spec).read_text())

    # 如果命令行没有提供 --task, 就进入交互式多行输入流程.
    if not task:
        # 使用 Rich 显示黄色提示, 提醒用户输入任务内容.
        console.print("[bold yellow]What do you want to do?")

        # multiline=True 允许任务包含多行描述, 例如 Issue 正文、测试日志或详细要求.
        # bottom_toolbar 显示快捷键提示:
        #   Esc+Enter   提交任务;
        #   Arrow Up/Down 浏览历史;
        #   Ctrl+R      搜索历史.
        task = prompt_session.prompt(
            "",
            multiline=True,
            bottom_toolbar=HTML(
                "Submit task: <b fg='yellow' bg='black'>Esc+Enter</b> | "
                "Navigate history: <b fg='yellow' bg='black'>Arrow Up/Down</b> | "
                "Search history: <b fg='yellow' bg='black'>Ctrl+R</b>"
            ),
        )

        # 输入完成后给出确认提示, 改善交互反馈.
        console.print("[bold green]Got that, thanks![/bold green]")

    # 根据 --yolo 设置 Agent 操作模式:
    #   yolo=False -> confirm, 对未被白名单允许的模型动作请求用户确认;
    #   yolo=True  -> yolo, 不请求确认, 适合用户明确授权的自动化运行.
    config["agent"]["mode"] = "confirm" if not yolo else "yolo"

    # 只要命令行显式传入 cost_limit(包括 0), 就覆盖配置文件中的值.
    # 例如 -l 2.0 设置上限, -l 0 则按 Agent 配置约定禁用费用限制.
    if cost_limit is not None:
        config["agent"]["cost_limit"] = cost_limit

    # 根据命令行模型名和配置中的 model 部分创建模型对象.
    # model_name 显式参数优先, config.get("model", {}) 提供模型参数和默认配置.
    model = get_model(model_name, config.get("model", {}))

    # 根据 environment 配置创建本地执行环境.
    # 例如 config["environment"] 可能是 {"cwd": "/testbed", "timeout": 30}.
    # micro 命令默认在本机执行, 而不是自动创建 Docker 容器.
    env = LocalEnvironment(**config.get("environment", {}))

    # 根据 --visual 选择 UI:
    #   True  -> Textual 可视化界面;
    #   False -> 简单的 REPL 交互界面.
    if visual:
        return run_textual(model, env, config["agent"], task, output)  # type: ignore[arg-type]
    else:
        return run_interactive(model, env, config["agent"], task, output)  # type: ignore[arg-type]


# 只有直接执行本文件时才启动 Typer 应用.
# 如果其他模块 import 本文件, 只会加载 app 和函数定义, 不会立即启动交互界面.
if __name__ == "__main__":
    app()
