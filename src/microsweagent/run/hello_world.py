#!/usr/bin/env python3

"""最简单的 micro-SWE-agent 运行示例.

这个脚本展示最小启动流程: 读取任务和模型名称, 加载默认 Agent 配置, 创建本地执行
环境, 运行 DefaultAgent. 它适合初次理解 Agent 组件如何组合, 而不是用于复杂评测.
"""

import os  # 读取默认模型名称环境变量.
from pathlib import Path  # 查找包内置的默认配置文件.

import typer  # 根据函数参数生成命令行选项.
import yaml  # 读取 YAML Agent 配置.

from microsweagent import package_dir
from microsweagent.agents.default import DefaultAgent
from microsweagent.environments.local import LocalEnvironment
from microsweagent.models.litellm_model import LitellmModel

# 创建 Typer 应用, main() 上的 Option 会自动生成 --task 和 --model 参数.
app = typer.Typer()


@app.command()
def main(
    task: str = typer.Option(
        ...,
        "-t",
        "--task",
        help="Task/problem statement",
        show_default=False,
        prompt=True,
    ),
    model_name: str = typer.Option(
        os.getenv("MSWEA_MODEL_NAME"),
        "-m",
        "--model",
        help="Model name (defaults to MSWEA_MODEL_NAME env var)",
        prompt="What model do you want to use?",
    ),
) -> DefaultAgent:
    """读取任务和模型配置并运行一个基础 Agent.

    Args:
        task: 用户任务, 例如 "运行测试并修复失败".
        model_name: 模型名称, 例如 "anthropic/claude-..."; 缺省时读取
            MSWEA_MODEL_NAME 环境变量, 若仍为空则由 Typer 提示输入.

    Returns:
        已运行完成的 DefaultAgent 对象, 方便调用者继续读取 messages 或统计信息.
    """
    # 使用 LitellmModel 将模型名称转换为统一模型接口.
    # 示例: model_name="claude-..." 时, 模型对象会把消息转给 LiteLLM.
    model = LitellmModel(model_name=model_name)

    # 读取包内置的 default.yaml, 并提取 agent 配置部分.
    # 使用 package_dir 而不是当前工作目录, 可以保证从任意目录启动都能找到配置文件.
    config = yaml.safe_load(Path(package_dir / "config" / "default.yaml").read_text())
    agent = DefaultAgent(
        model,
        LocalEnvironment(),
        **config["agent"],
    )

    # 启动 Agent 的模型请求、动作执行和观察循环.
    agent.run(task)
    return agent


# 直接执行文件时启动 Typer; 被导入时只提供 app 和 main, 不自动运行任务.
if __name__ == "__main__":
    app()
