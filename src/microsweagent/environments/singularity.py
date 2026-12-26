#!/usr/bin/env python3
"""基于 Singularity/Apptainer 的容器执行环境.

Singularity(现在也常称为 Apptainer)常用于 HPC 和共享服务器. 与 Docker
不同, 这里不启动一个长期运行的容器, 而是每次调用 execute() 时通过
singularity exec 在镜像中运行一条命令.
"""

import os  # 读取宿主机环境变量, 用于转发指定变量.
import subprocess  # 启动 singularity/apptainer 子进程.
from dataclasses import dataclass, field  # 定义配置对象和可变字段默认值.
from typing import Any  # 标注 execute() 的返回字典类型.


@dataclass
class SingularityEnvironmentConfig:
    """SingularityEnvironment 的配置项."""

    # Singularity/Apptainer 镜像路径或镜像 URI.
    # 示例: "/images/python.sif" 或 "docker://python:3.11".
    image: str

    # 容器内默认工作目录; execute() 未传 cwd 时使用它.
    # 默认 / 表示不额外切换到某个项目目录.
    cwd: str = "/"

    # 要显式注入容器的环境变量, 例如 {"MODE": "test"}.
    env: dict[str, str] = field(default_factory=dict)
    """Environment variables to set in the container."""

    # 需要从宿主机转发的变量名, 例如 ["HOME", "CUDA_VISIBLE_DEVICES"].
    # 只有变量在宿主机中存在时才会追加到 exec 命令.
    forward_env: list[str] = field(default_factory=list)
    """Environment variables to forward to the container."""

    # 单条命令的超时时间, 单位为秒.
    timeout: int = 30
    """Timeout for executing commands in the container."""

    # Singularity/Apptainer 可执行文件名或路径.
    # 默认使用 singularity; 在只安装 Apptainer 的机器上可以设置为 "apptainer".
    executable: str = "singularity"
    """Path to the singularity executable."""


class SingularityEnvironment:
    """在 Singularity/Apptainer 容器中执行命令的环境实现."""

    def __init__(self, **kwargs):
        """初始化 Singularity 配置.

        Args:
            **kwargs: 传给 SingularityEnvironmentConfig 的配置, 例如:
                image="/images/python.sif", cwd="/workspace", timeout=60.

        与 DockerEnvironment 不同, 这里初始化时不启动持久容器; Singularity 的
        命令在 execute() 调用时按需启动, 因此构造函数只负责保存配置.
        """
        # 解析并保存 image、cwd、环境变量和超时等配置.
        # dataclass 会检查构造参数名称, 但不会执行完整的运行时类型校验.
        self.config = SingularityEnvironmentConfig(**kwargs)

    def execute(self, command: str, cwd: str = "") -> dict[str, Any]:
        """在 Singularity/Apptainer 镜像中执行命令并返回结果.

        Args:
            command: 要执行的 Shell 命令, 例如 "pytest -q".
            cwd: 容器内工作目录; 为空时使用 config.cwd.

        Returns:
            {"output": "命令输出", "returncode": 0}.
            output 合并了标准输出和错误输出, returncode 表示执行结果.
        """
        # 先构造基础命令. 最终形式类似:
        #   singularity exec [--pwd /workspace] image.sif bash -c "pytest -q"
        cmd = [self.config.executable, "exec"]

        # 本次调用提供的 cwd 优先于配置中的默认 cwd.
        work_dir = cwd or self.config.cwd

        # 工作目录为 / 时不显式传递 --pwd; 实际工作目录由
        # Singularity/Apptainer 的默认行为决定, 不保证一定是容器根目录.
        # 其他目录则显式设置, 避免命令在错误目录中运行.
        if work_dir and work_dir != "/":
            cmd.extend(["--pwd", work_dir])

        # 将宿主机中存在的变量转发给容器.
        # walrus 运算符 := 同时完成读取和判断: value 为 None 时表示变量不存在.
        for key in self.config.forward_env:
            if (value := os.getenv(key)) is not None:
                cmd.extend(["--env", f"{key}={value}"])

        # 添加显式配置的环境变量.
        # 这些变量与 forward_env 分开处理, 调用者可以明确指定容器内应使用的值.
        for key, value in self.config.env.items():
            cmd.extend(["--env", f"{key}={value}"])

        # 指定镜像, 并通过 bash -c 把 command 作为完整 Shell 命令执行.
        # 使用 bash -c 可以支持管道、&&、变量展开等常见 Shell 语法.
        cmd.extend([self.config.image, "bash", "-c", command])

        # 执行命令并捕获合并后的输出.
        # encoding/errors 让异常字节不会因为解码失败而中断整个 Agent 任务.
        result = subprocess.run(
            cmd,
            text=True,
            timeout=self.config.timeout,
            encoding="utf-8",
            errors="replace",
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
        )

        # 返回与 LocalEnvironment、DockerEnvironment 一致的字典结构,
        # 让上层 Agent 不需要根据容器技术类型分支处理结果.
        return {"output": result.stdout, "returncode": result.returncode}
