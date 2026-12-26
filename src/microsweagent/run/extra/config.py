"""管理 micro-SWE-agent 的全局 .env 配置文件.

用户可以直接编辑配置目录中的 .env, 也可以通过 micro-extra config setup、set、
unset 和 edit 命令管理配置. 配置文件位置由 microsweagent.global_config_file 决定.
"""

import os  # 读取已有环境变量和 EDITOR 配置.
import subprocess  # 启动用户选择的文本编辑器.

from dotenv import set_key, unset_key  # 修改 .env 文件中的键值.
from prompt_toolkit import prompt  # 在终端读取模型名和 API key.
from rich.console import Console  # 输出格式化提示.
from rich.rule import Rule  # 绘制设置流程分隔线.
from typer import Option, Typer  # 定义子命令和命令行选项.

from microsweagent import global_config_file  # 全局 .env 文件路径.

# help 使用模块 docstring, 并把配置文件路径填入提示文本.
app = Typer(
    help=__doc__.format(global_config_file=global_config_file),  # type: ignore
    no_args_is_help=True,
    rich_markup_mode="rich",
    add_completion=False,
)
console = Console(highlight=False)


# 首次配置时显示的说明文本.
# 其中列出模型名称和对应 API key 环境变量的示例, 帮助用户完成最小配置.
_SETUP_HELP = """Welcome to Micro!

To get started, we need to set up your global config file.

You can edit it manually or use the [bold green]micro-extra config set[/bold green] or [bold green]micro-extra config edit[/bold green] commands.

This setup will ask you for your model and an API key.

Here's a few popular models and the required API keys:

[bold green]claude-sonnet-4-20250514[/bold green] ([bold green]ANTHROPIC_API_KEY[/bold green])
[bold green]o3[/bold green] ([bold green]OPENAI_API_KEY[/bold green])

[bold yellow]You can leave any setting blank to skip it.[/bold yellow]
"""


def configure_if_first_time():
    """如果还没有配置标记, 则启动一次交互式配置流程."""
    # MSWEA_CONFIGURED 不存在时认为用户还没有完成设置.
    # 使用环境变量标记而不是检查某一个 key, 是因为用户可能只使用外部环境变量认证.
    if not os.getenv("MSWEA_CONFIGURED"):
        console.print(Rule())
        setup()
        console.print(Rule())


@app.command()
def setup():
    """交互式设置全局模型名称和 API key."""
    console.print(_SETUP_HELP.format(global_config_file=global_config_file))

    # 读取默认模型名称; 如果环境变量已有值, 作为交互提示的默认值.
    # 示例: 用户直接回车时继续使用 MSWEA_MODEL_NAME 的值.
    default_model = prompt(
        "Enter your default model (e.g., claude-sonnet-4-20250514): ",
        default=os.getenv("MSWEA_MODEL_NAME", ""),
    ).strip()
    if default_model:
        set_key(global_config_file, "MSWEA_MODEL_NAME", default_model)

    # 先询问 key 的环境变量名称, 例如 ANTHROPIC_API_KEY.
    key_name = prompt("Enter your API key name (e.g., ANTHROPIC_API_KEY): ").strip()
    key_value = None
    if key_name:
        # 读取现有同名环境变量作为默认值, 但不强制要求用户提供 key.
        key_value = prompt(
            "Enter your API key value (e.g., sk-1234567890): ",
            default=os.getenv(key_name, ""),
        ).strip()
        if key_value:
            set_key(global_config_file, key_name, key_value)

    # 空 key 不一定是错误, 因为用户可能通过 Shell、CI secret 或其他机制提供认证.
    if not key_value:
        console.print(
            "[bold red]API key setup not completed.[/bold red] Totally fine if you have your keys as environment variables."
        )

    # 设置完成标记, 避免每次启动都重复询问; 用户仍可手动运行 setup 重新配置.
    set_key(global_config_file, "MSWEA_CONFIGURED", "true")
    console.print(
        "\n[bold yellow]Config finished.[/bold yellow] If you want to revisit it, run [bold green]micro-extra config setup[/bold green]."
    )


@app.command()
def set(
    key: str = Option(..., help="The key to set", prompt=True),
    value: str = Option(..., help="The value to set", prompt=True),
):
    """设置全局 .env 文件中的一个键值.

    示例: micro-extra config set --key MSWEA_MODEL_NAME --value claude-...
    如果省略选项值, Typer 会根据 prompt=True 交互式询问.
    """
    set_key(global_config_file, key, value)


@app.command()
def unset(key: str = Option(..., help="The key to unset")):
    """从全局 .env 文件中删除指定键."""
    unset_key(global_config_file, key)


@app.command()
def edit():
    """使用 EDITOR 环境变量指定的编辑器打开全局配置文件."""
    # 默认使用 nano; 例如 EDITOR=vim 时会执行 vim <global_config_file>.
    editor = os.getenv("EDITOR", "nano")
    subprocess.run([editor, global_config_file])


# 直接执行模块时启动配置命令应用; 安装后的 micro-extra 会通过入口调用 main 分发到这里.
if __name__ == "__main__":
    app()
