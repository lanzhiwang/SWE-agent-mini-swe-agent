#!/usr/bin/env python3

"""micro-SWE-agent 的模块执行入口.

执行 python -m microsweagent 时, Python 会加载本文件; 本文件再启动与 micro
命令相同的 Typer 应用. 这样项目既可以通过已安装的命令运行, 也可以通过 Python
模块方式运行.
"""

# 从 micro 模块导入已经配置好的 Typer 应用对象.
# 复用同一个 app 可以保证 python -m microsweagent 和 micro 命令拥有一致的参数、
# 帮助信息和业务行为, 避免维护两套启动逻辑.
from microsweagent.run.micro import app

# 只有通过 python -m microsweagent 直接运行本文件时才启动 CLI.
# 如果本文件被其他模块导入, 则只加载 app, 不会立即接管终端或解析调用者参数.
if __name__ == "__main__":
    app()
