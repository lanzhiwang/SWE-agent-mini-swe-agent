#!/usr/bin/env python3

"""micro-extra 的统一命令行入口.

micro-extra 不直接实现具体功能, 而是根据第一个子命令把请求分发给对应模块,
例如 config、inspect、github-issue 和 swebench. 这样所有扩展命令可以共享一个
入口命令, 同时各自保留独立的参数解析和业务逻辑.
"""

import sys  # 读取命令行参数列表.
from importlib import import_module  # 根据字符串路径动态导入子命令模块.

from rich.console import Console  # 输出带颜色和格式的帮助信息.

# 子命令注册表.
# 每一项包含:
#   1. 模块路径: 真正实现命令的 Python 模块;
#   2. 命令别名列表: 用户可以输入的名称;
#   3. 描述: 帮助信息中显示的功能说明.
#
# 使用列表集中注册子命令, 而不是在 main() 中写大量 if/elif, 便于添加新命令.
# 例如新增命令时, 只需要增加一项 ("module.path", ["alias"], "description").
subcommands = [
    # 管理全局配置文件; 用户可以输入 micro-extra config 或 micro-extra config setup.
    ("microsweagent.run.extra.config", ["config"], "Manage the global config file"),
    # 浏览和检查 Agent 轨迹; i 和 inspector 是 inspect 的快捷别名.
    (
        "microsweagent.run.inspector",
        ["inspect", "i", "inspector"],
        "Run inspector (browse trajectories)",
    ),
    # 在单个 GitHub Issue 上运行 Agent; gh 是 github-issue 的简短别名.
    ("microsweagent.run.github_issue", ["github-issue", "gh"], "Run on a GitHub issue"),
    # 以批量模式在 SWE-bench 数据集上评测.
    (
        "microsweagent.run.extra.swebench",
        ["swebench"],
        "Evaluate on SWE-bench (batch mode)",
    ),
    # 在单个 SWE-bench 实例上评测, 适合调试某一个任务.
    (
        "microsweagent.run.extra.swebench_single",
        ["swebench-single"],
        "Evaluate on SWE-bench (single instance)",
    ),
]


def get_docstring() -> str:
    """生成 micro-extra 的帮助文本.

    Returns:
        Rich 格式文本字符串, 列出所有可用子命令及其别名.

    为什么动态生成:
        子命令信息已经集中保存在 subcommands 中. 如果手动再维护一份帮助文本,
        添加或修改命令时容易出现注册表和帮助信息不一致; 动态生成可以保证两者同步.
    """
    # 初始化帮助信息的固定标题和说明.
    # Rich Console 会解释其中的 [yellow]、[bold green] 等标记并显示颜色.
    lines = [
        "This is the [yellow]central entry point for all extra commands[/yellow] from micro-swe-agent.",
        "",
        "Available sub-commands:",
        "",
    ]

    # 遍历注册表中的每个命令.
    # module_path 在这里不需要使用, 因此用下划线接收并明确表示忽略它.
    for _, aliases, description in subcommands:
        # 将多个别名拼接成一段 Rich 格式文本.
        # 例如 ["inspect", "i", "inspector"] 会显示为:
        # inspect or i or inspector
        # 每个别名使用粗体绿色, 帮助用户快速识别可输入的命令.
        alias_text = " or ".join(
            f"[bold green]{alias}[/bold green]" for alias in aliases
        )

        # 将当前命令的别名和描述追加到帮助文本行列表.
        lines.append(f"  {alias_text}: {description}")

    # 使用换行符组合所有行, 生成 Console.print() 可以直接显示的完整文本.
    return "\n".join(lines)


def main():
    """解析第一个子命令, 并把剩余参数转发给对应模块."""
    # sys.argv[0] 是当前脚本或命令名, 因此从索引 1 开始取用户实际输入的参数.
    # 例如执行:
    #   micro-extra inspect traj.json
    # 那么 args 大致是 ["inspect", "traj.json"].
    args = sys.argv[1:]

    # 没有参数, 或用户传入 -h/--help 时, 显示统一入口帮助信息.
    # and 的优先级高于 or, 所以该条件等价于:
    #   len(args) == 0 or (len(args) == 1 and args[0] in ["-h", "--help"])
    # 这样可以把"显示总帮助"和"执行具体子命令"清晰分开.
    if len(args) == 0 or len(args) == 1 and args[0] in ["-h", "--help"]:
        return Console().print(get_docstring())

    # 按注册表顺序查找第一个参数是否是某个子命令的别名.
    for module_path, aliases, _ in subcommands:
        if args[0] in aliases:
            # 根据字符串模块路径动态导入真正的命令模块.
            # 例如 module_path="microsweagent.run.inspector" 时, 加载 inspector 模块.
            # 动态导入避免在启动 micro-extra 时一次性加载所有子命令及其依赖,
            # 也允许某个可选命令只在真正使用时才检查其依赖是否安装.
            module = import_module(module_path)

            # 每个子命令模块约定提供 Typer 应用对象 app.
            # args[1:] 只把子命令之后的参数转发过去, 例如把
            # ["inspect", "traj.json"] 转换为 ["traj.json"].
            # prog_name 让子命令的帮助信息显示为 micro-extra inspect, 而不是底层
            # Python 模块路径, 用户更容易理解如何重新执行该命令.
            return module.app(args[1:], prog_name=f"micro-extra {aliases[0]}")

    # 第一个参数不是已注册的命令时, 显示可用命令列表.
    # 这样比直接抛出 Python 导入错误更友好, 也能提示用户正确的命令名称.
    return Console().print(get_docstring())


# 只有直接执行本文件时才启动分发逻辑.
# 如果其他模块导入 micro_extra, 只会获得 get_docstring() 和 main() 定义, 不会
# 立即读取 sys.argv 或输出帮助信息.
if __name__ == "__main__":
    main()
