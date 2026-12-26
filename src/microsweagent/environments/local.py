"""直接在当前宿主机执行 Shell 命令的环境实现."""

import os  # 获取当前工作目录和宿主机环境变量.
import subprocess  # 启动本地 Shell 子进程.
from dataclasses import dataclass, field  # 定义配置类和独立的字典默认值.


@dataclass
class LocalEnvironmentConfig:
    """LocalEnvironment 的配置项."""

    # 命令默认执行目录.
    # 空字符串表示不固定目录, 由 LocalEnvironment.execute() 使用 os.getcwd().
    # 示例: cwd="/home/user/project".
    cwd: str = ""

    # 额外传给子进程的环境变量.
    # 例如 {"PYTHONUNBUFFERED": "1", "MODE": "test"}.
    # 使用 default_factory 避免不同配置对象共享同一个可变字典.
    env: dict[str, str] = field(default_factory=dict)

    # 单条命令的最长执行时间, 单位为秒.
    # 超时后 subprocess.run() 会抛出 TimeoutExpired 异常.
    timeout: int = 30


class LocalEnvironment:
    """在当前机器上执行 Shell 命令的环境.

    这个实现不创建容器, 命令会直接作用于运行 Python 进程的宿主机.
    它适合本地开发和调试, 但由于没有 Docker/Singularity 隔离, 调用者需要确认
    Agent 生成的命令是可信的, 并注意文件修改和系统权限影响.
    """

    def __init__(self, *, config_class: type = LocalEnvironmentConfig, **kwargs):
        """创建本地执行环境配置.

        Args:
            config_class: 配置类, 默认是 LocalEnvironmentConfig.
            **kwargs: 配置项, 例如 cwd="/testbed", timeout=60.

        本地环境不需要启动服务或容器, 所以构造函数只保存配置; 真正的命令执行
        发生在 execute() 中.
        """
        # 将关键字参数转换为配置对象, 统一保存工作目录、环境变量和超时设置.
        # 示例: kwargs={"timeout": 60} 时, self.config.timeout == 60.
        self.config = config_class(**kwargs)

    def execute(self, command: str, cwd: str = ""):
        """在本机执行 Shell 命令并返回输出和退出码.

        Args:
            command: Shell 命令, 例如 "pytest -q" 或
                "git status --short".
            cwd: 本次调用的工作目录, 例如 "/testbed"; 传空字符串时按以下
                优先级选择目录: 配置中的 cwd, 最后是当前进程目录.

        Returns:
            字典, 例如:
            {"output": "...\\n", "returncode": 0}.

        为什么统一返回 output 和 returncode:
            Agent 需要阅读命令输出, 同时也需要根据退出码判断测试或命令是否成功.
            返回字典使这两个结果可以被上层统一处理.
        """
        # 选择命令执行目录, 优先级为: 本次调用的 cwd、配置 cwd、进程当前目录.
        # 例如 execute("pwd", cwd="/tmp") 会使用 /tmp; execute("pwd") 则使用配置值,
        # 如果配置仍为空, 最终使用 os.getcwd().
        cwd = cwd or self.config.cwd or os.getcwd()

        # 使用 subprocess.run() 同步执行命令并等待完成.
        #   shell=True: 让命令通过 Shell 运行, 支持 "&&"、管道和重定向;
        #   text=True: 让 stdout/stderr 直接是 str, 而不是 bytes;
        #   cwd: 设置子进程的当前工作目录;
        #   env: 将宿主机环境与显式配置合并;
        #   timeout: 防止命令无限等待;
        #   encoding/errors: 稳定地把输出解码为文本;
        #   stderr=STDOUT: 把错误输出合并到 output, 调用方只需要读取一个字段.
        result = subprocess.run(
            command,
            shell=True,
            text=True,
            cwd=cwd,
            # 字典合并时 self.config.env 位于右侧, 因此显式配置会覆盖同名的
            # 宿主机变量. 例如宿主机 MODE=dev、config.env={"MODE": "test"},
            # 子进程最终看到 MODE=test.
            env=os.environ | self.config.env,
            timeout=self.config.timeout,
            encoding="utf-8",
            errors="replace",  # 遇到无法解码的字节时替换, 而不是抛出 UnicodeDecodeError.
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
        )

        # result.stdout 包含标准输出和标准错误, result.returncode 表示命令退出码.
        # 例如 pytest 成功时通常 returncode == 0, 测试失败时通常是非 0.
        return {"output": result.stdout, "returncode": result.returncode}
