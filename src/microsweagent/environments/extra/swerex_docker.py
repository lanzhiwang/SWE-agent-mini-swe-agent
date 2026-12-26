"""通过 SWE-ReX 管理 Docker 执行环境的适配器.

SWE-ReX 提供异步的 Docker 部署和 runtime 接口. 本模块将它包装成与其他环境
类似的同步 execute() 接口, 使上层 Agent 可以复用同一套环境调用逻辑.
"""

import asyncio  # 将 SWE-ReX 的异步启动/执行方法桥接到同步接口.
from dataclasses import dataclass, field  # 定义配置类和独立的字典默认值.
from typing import Any  # 标注额外参数和返回结果中的通用类型.

from swerex.deployment.docker import DockerDeployment  # 创建和管理 Docker 部署.
from swerex.runtime.abstract import Command as RexCommand  # 描述 SWE-ReX 要执行的命令.


@dataclass
class SwerexDockerEnvironmentConfig:
    """SwerexDockerEnvironment 的配置项."""

    # SWE-ReX 要使用的 Docker 镜像, 例如 "python:3.11".
    image: str

    # 容器内的默认工作目录; execute() 未指定 cwd 时使用它.
    cwd: str = "/"
    """Working directory in which to execute commands."""

    # 每条命令的超时时间, 单位为秒.
    timeout: int = 30
    """Timeout for executing commands in the container."""

    # 传给 DockerDeployment 的额外关键字参数.
    # 示例: {"network_mode": "none"} 或 SWE-ReX 支持的其他部署选项.
    # 使用 default_factory 是为了让每个配置对象拥有自己的字典.
    deployment_extra_kwargs: dict[str, Any] = field(default_factory=dict)
    """Extra kwargs to pass to DockerDeployment."""


class SwerexDockerEnvironment:
    """使用 SWE-ReX 在 Docker 容器中执行命令的环境."""

    def __init__(self, **kwargs):
        """创建配置、部署对象并启动 SWE-ReX 环境.

        Args:
            **kwargs: 传给 SwerexDockerEnvironmentConfig 的配置, 例如:
                image="python:3.11", cwd="/testbed", timeout=60.

        SWE-ReX 的 start() 是异步方法, 而本环境对外提供同步构造函数, 因此使用
        asyncio.run() 等待部署启动完成, 确保构造函数返回时环境已经可用.
        """
        # 解析并保存用户传入的镜像、工作目录和超时配置.
        self.config = SwerexDockerEnvironmentConfig(**kwargs)

        # 创建 SWE-ReX 的 Docker 部署对象.
        # 使用 **deployment_extra_kwargs 可以保留 SWE-ReX 提供的高级配置能力,
        # 同时不必把所有第三方参数逐一复制到本项目的配置类中.
        self.deployment = DockerDeployment(
            image=self.config.image, **self.config.deployment_extra_kwargs
        )

        # 启动异步部署并等待完成; 调用者不需要自行创建事件循环.
        asyncio.run(self.deployment.start())

    def execute(self, command: str, cwd: str = "") -> dict[str, Any]:
        """在 SWE-ReX 环境中执行命令并返回统一格式的结果.

        Args:
            command: Shell 命令, 例如 "pytest -q".
            cwd: 容器内工作目录; 为空时使用 self.config.cwd.

        返回示例:
            {
                "output": "<stdout>测试输出</stdout>\\n<stderr></stderr>",
                "returncode": 0
            }.
        """
        # runtime.execute() 是异步调用, 使用 asyncio.run() 将它同步化.
        output = asyncio.run(
            self.deployment.runtime.execute(
                # RexCommand 集中描述命令和执行选项:
                #   shell=True 允许使用 Shell 语法;
                #   check=False 让失败结果通过 exit_code 返回, 而不是由底层立即抛出;
                #   cwd 使用调用级目录, 否则回退到环境默认目录;
                #   timeout 限制单条命令的最大执行时间.
                RexCommand(
                    command=command,
                    shell=True,
                    check=False,
                    cwd=cwd or self.config.cwd,
                    timeout=self.config.timeout,
                )
            )
        )

        # SWE-ReX 分别返回 stdout、stderr 和 exit_code.
        # 将两类输出用明确的 XML 风格标签包裹, 可以让上层或模型区分标准输出
        # 与错误输出, 即使其中一段为空也不会丢失边界信息.
        return {
            "output": f"<stdout>\n{output.stdout}</stdout>\n<stderr>\n{output.stderr}</stderr>",
            "returncode": output.exit_code,
        }
