#!/usr/bin/env python3

"""在 Docker 环境中运行 micro-SWE-agent 解决 GitHub Issue.

脚本会获取 Issue 标题和正文, 读取模型与 Agent 配置, 克隆对应仓库到容器中的
/testbed, 然后运行 InteractiveAgent. 最终轨迹会保存为 traj.json.
"""

import os  # 读取 GitHub token 和配置文件路径环境变量.
from pathlib import Path  # 处理配置文件路径和轨迹文件路径.

import requests  # 调用 GitHub Issue API.
import typer  # 生成命令行参数.
import yaml  # 读取 YAML 配置.
from rich.console import Console  # 输出带颜色的终端信息.

from microsweagent.agents.interactive import InteractiveAgent
from microsweagent.config import builtin_config_dir, get_config_path
from microsweagent.environments.docker import DockerEnvironment
from microsweagent.models import get_model
from microsweagent.run.extra.config import configure_if_first_time
from microsweagent.run.utils.save import save_traj

# 默认 GitHub Issue 配置文件路径.
# MSWEA_GITHUB_CONFIG_PATH 可以覆盖内置 github_issue.yaml, 例如:
#   MSWEA_GITHUB_CONFIG_PATH=/tmp/github.yaml micro-extra github-issue
DEFAULT_CONFIG = Path(
    os.getenv("MSWEA_GITHUB_CONFIG_PATH", builtin_config_dir / "github_issue.yaml")
)

# 禁止 Rich 自动高亮模型或 API 返回的文本, 避免特殊字符被误解释为标记.
console = Console(highlight=False)

# Typer 命令应用; main() 上的 Option 会自动生成命令行帮助和参数解析.
app = typer.Typer(rich_markup_mode="rich", add_completion=False)


def fetch_github_issue(issue_url: str) -> str:
    """从 GitHub Issue URL 获取标题和正文, 并组合成 Agent 任务文本.

    Args:
        issue_url: Issue 网页地址, 例如
            https://github.com/SWE-agent/test-repo/issues/1.

    Returns:
        形如 "GitHub Issue: 标题\\n\\n正文" 的任务字符串.

    为什么单独封装:
        网络获取和 Agent 执行属于不同职责. 独立函数便于替换 API、测试 URL 转换,
        也让 main() 只负责组织整个运行流程.
    """
    # 将网页 URL 转换为 GitHub REST API URL.
    # 示例:
    #   https://github.com/SWE-agent/test-repo/issues/1
    #   -> https://api.github.com/repos/SWE-agent/test-repo/issues/1
    # 第二个 replace 前后相同, 保留它是为了明确 API 仍然使用 /issues/ 路径.
    api_url = issue_url.replace("github.com", "api.github.com/repos").replace(
        "/issues/", "/issues/"
    )

    # 默认不带认证请求; 如果设置 GITHUB_TOKEN, 则通过 Authorization header 提高
    # API 配额并访问需要认证的资源.
    headers = {}
    if github_token := os.getenv("GITHUB_TOKEN"):
        headers["Authorization"] = f"token {github_token}"

    # response 是 requests.Response, json() 将 GitHub 返回的 JSON 转为字典.
    response = requests.get(api_url, headers=headers)
    issue_data = response.json()

    # GitHub Issue API 的核心字段是 title 和 body; 没有正文时 body 可能是 None.
    title = issue_data["title"]
    body = issue_data["body"] or ""

    # 标题和正文之间保留空行, 便于模型区分 Issue 标题与详细描述.
    return f"GitHub Issue: {title}\n\n{body}"


@app.command()
def main(
    issue_url: str = typer.Option(
        prompt="Enter GitHub issue URL", help="GitHub issue URL"
    ),
    config: Path = typer.Option(
        DEFAULT_CONFIG, "-c", "--config", help="Path to config file"
    ),
    model: str | None = typer.Option(None, "-m", "--model", help="Model to use"),
    yolo: bool = typer.Option(False, "-y", "--yolo", help="Run without confirmation"),
) -> InteractiveAgent:
    """读取 Issue、创建 Docker Agent 并执行修复任务.

    Args:
        issue_url: GitHub Issue URL, 例如 https://github.com/org/repo/issues/1.
        config: Agent 配置文件路径; 默认使用 github_issue.yaml.
        model: 可选模型名称; 为空时使用配置或环境变量中的模型.
        yolo: 是否跳过动作确认; 默认 False 使用 confirm 模式.

    Returns:
        已运行完成的 InteractiveAgent, 方便调用者读取消息历史和统计信息.
    """
    # 首次运行时引导用户配置模型和认证信息.
    configure_if_first_time()

    # 读取配置文件, 并分别取出 Agent 配置.
    _config = yaml.safe_load(get_config_path(config).read_text())
    _agent_config = _config.get("agent", {})
    if yolo:
        _agent_config["mode"] = "yolo"

    # 获取 Issue 文本, 作为 Agent 的任务描述.
    task = fetch_github_issue(issue_url)

    # 创建模型、Docker 环境和交互 Agent.
    # Docker 镜像、工作目录和超时等环境参数来自 configuration 的 environment 节.
    agent = InteractiveAgent(
        get_model(model, _config.get("model", {})),
        DockerEnvironment(**_config.get("environment", {})),
        **_agent_config,
    )

    # 从 Issue URL 提取仓库地址, 用于在容器中克隆代码.
    repo_url = issue_url.split("/issues/")[0]

    # 如果使用 GITHUB_TOKEN, 则将 token 嵌入 HTTPS URL 以便 git clone 认证.
    # 这种方式兼容非交互式 clone, 但 token 可能出现在进程日志或命令记录中,
    # 生产环境应注意日志保护, 或使用更安全的 Git credential 机制.
    if github_token := os.getenv("GITHUB_TOKEN"):
        repo_url = (
            repo_url.replace(
                "https://github.com/", f"https://{github_token}@github.com/"
            )
            + ".git"
        )

    # 在容器根目录执行 clone, 确保仓库固定出现在 /testbed, 便于 Agent 使用稳定路径.
    agent.env.execute(f"git clone {repo_url} /testbed", cwd="/")

    # 保存运行状态, 即使用户按 Ctrl+C, finally 也会写出轨迹文件.
    exit_status, result = None, None
    try:
        exit_status, result = agent.run(task)
    except KeyboardInterrupt:
        console.print("\n[bold red]KeyboardInterrupt -- goodbye[/bold red]")
    finally:
        # 轨迹默认保存在当前工作目录的 traj.json, 记录对话、费用、调用次数和结果.
        save_traj(agent, Path("traj.json"), exit_status=exit_status, result=result)
    return agent


# 直接执行模块时启动 Typer; 被导入时不自动运行命令.
if __name__ == "__main__":
    app()
