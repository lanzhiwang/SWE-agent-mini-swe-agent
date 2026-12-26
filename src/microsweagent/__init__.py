"""micro-SWE-agent 的包级初始化、路径配置和核心接口定义.

本文件提供三类公共内容:

1. 包版本号和源码目录路径;
2. 全局配置目录、配置文件和环境变量加载逻辑;
3. Model、Environment、Agent 三个核心 Protocol, 用于静态类型检查和接口约定.

把这些内容放在包入口中, 其他模块可以统一从 microsweagent 导入, 不需要重复计算
配置路径或重新声明核心组件的接口.
"""

# 版本号作为包的单一来源, 打包配置可以从 microsweagent.__version__ 读取它.
# 示例: __version__ == "1.0.0".
__version__ = "1.0.0"

import os  # 读取全局配置目录和静默启动等环境变量.
from pathlib import Path  # 以跨平台方式处理目录和文件路径.
from typing import Any, Protocol  # 定义结构化接口并表示任意配置类型.

import dotenv  # 从 .env 文件加载环境变量.
from platformdirs import user_config_dir  # 获取不同操作系统的用户配置目录.
from rich.console import Console  # 输出带格式的启动信息.

# 当前 microsweagent 包所在的目录.
# 示例: /project/src/microsweagent.
# 使用 __file__ 而不是当前工作目录, 是为了从任意目录启动程序时都能找到包资源.
package_dir = Path(__file__).resolve().parent

# 计算全局配置目录.
# 优先级为:
#   1. MICRO_SWE_AGENT_GLOBAL_CONFIG_DIR 环境变量;
#   2. platformdirs 根据操作系统返回的用户配置目录.
# 示例:
#   MICRO_SWE_AGENT_GLOBAL_CONFIG_DIR=/tmp/micro-config
#   global_config_dir == Path("/tmp/micro-config")
# 使用 platformdirs 的原因是 Windows、macOS 和 Linux 的用户配置目录位置不同,
# 由专用库处理可以避免在代码中硬编码操作系统路径.
global_config_dir = Path(
    os.getenv("MICRO_SWE_AGENT_GLOBAL_CONFIG_DIR") or user_config_dir("micro-swe-agent")
)

# 确保全局配置目录存在.
# parents=True 允许同时创建不存在的父目录; exist_ok=True 让已存在时不抛异常.
# 这样后面的 .env 文件读写不需要每个调用方重复创建目录.
global_config_dir.mkdir(parents=True, exist_ok=True)

# 全局环境变量配置文件路径.
# 示例: global_config_dir=/home/user/.config/micro-swe-agent 时,
# global_config_file=/home/user/.config/micro-swe-agent/.env.
global_config_file = Path(global_config_dir) / ".env"

# 默认显示版本和配置文件位置, 帮助用户确认当前运行的版本以及配置保存位置.
# MICRO_SWE_AGENT_SILENT_STARTUP 非空时关闭这段输出, 适合测试、脚本和 CI 环境,
# 避免启动提示混入程序的标准输出.
if not os.getenv("MICRO_SWE_AGENT_SILENT_STARTUP"):
    Console().print(
        f"👋 This is [bold green]micro-swe-agent[/bold green] version [bold green]{__version__}[/bold green].\n"
        f"Your config is stored in [bold green]'{global_config_file}'[/bold green]"
    )

# 将已经定位到的全局 .env 文件中的键值加载到当前进程环境中.
# 例如 .env 中有 MSWEA_MODEL_NAME=..., 后续模块可以通过 os.getenv() 读取它.
# 注意: global_config_dir 和 global_config_file 在这里之前已经计算完成, 因此
# .env 中的 MICRO_SWE_AGENT_GLOBAL_CONFIG_DIR 不会影响本次配置文件定位.
dotenv.load_dotenv(dotenv_path=global_config_file)


# === 核心 Protocol 接口 ===
# Protocol 只描述对象必须提供的属性和方法, 不要求实现类显式继承它们.
# 这利用了结构化类型和鸭子类型: 只要对象符合接口, 静态类型检查器就可以接受它.


class Model(Protocol):
    """语言模型的最小接口约定."""

    # 模型配置对象, 例如包含 model_name 和 model_kwargs 的配置类实例.
    config: Any

    # 当前模型对象累计的费用, 例如 0.1234.
    cost: float

    # 当前模型对象成功调用模型的次数, 例如 5.
    n_calls: int

    def query(self, messages: list[dict[str, str]], **kwargs) -> dict:
        """根据消息历史请求模型并返回结果字典.

        示例输入:
            [{"role": "user", "content": "请运行测试"}]

        示例结果:
            {"content": "模型生成的回答"}
        """
        ...


class Environment(Protocol):
    """命令执行环境的最小接口约定."""

    # 环境配置对象, 例如包含 cwd、timeout 或 image 的配置类实例.
    config: Any

    def execute(self, command: str, cwd: str = "") -> dict[str, str | int]:
        """执行命令并返回包含输出和退出码的字典.

        调用示例: execute("pytest -q", cwd="/testbed"), 结果可能是:
            {"output": "2 passed", "returncode": 0}

        统一接口的目的是让 Agent 可以在本地、Docker 或其他容器环境之间切换,
        而不需要修改 Agent 的模型循环代码.
        """
        ...


class Agent(Protocol):
    """代码代理的最小接口约定."""

    # Agent 使用的模型和执行环境.
    model: Model
    env: Environment

    # 按时间顺序保存 system、user 和 assistant 消息的历史列表.
    messages: list[dict[str, str]]

    def run(self, task: str) -> tuple[str, str]:
        """运行一个任务并返回退出状态和最终消息.

        调用示例: run("修复测试失败"), 结果可能是:
            ("Submitted", "最终补丁内容")
        """
        ...


# __all__ 控制 from microsweagent import * 时公开的名称.
# 明确列出公共接口, 可以避免内部实现细节被意外暴露, 也方便阅读者了解包的主要 API.
__all__ = [
    "Agent",
    "Model",
    "Environment",
    "package_dir",
    "__version__",
    "global_config_file",
    "global_config_dir",
]
