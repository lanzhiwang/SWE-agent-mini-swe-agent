"""基于 Docker/Podman 命令行的容器执行环境.

这个模块不直接使用 Docker Python SDK, 而是通过容器可执行文件(默认是
docker)启动和操作容器. 这样可以同时兼容 Docker, 也可以通过
executable="podman" 使用 Podman.
"""

import os  # 读取宿主机环境变量, 用于按配置转发到容器.
import shlex  # 安全地把命令列表格式化成可复制的 Shell 命令文本.
import subprocess  # 启动 docker/podman 进程并执行容器内命令.
import uuid  # 为每个容器生成近似唯一的名称.
from dataclasses import dataclass, field  # 定义配置数据类和可变字段默认值.
from typing import Any  # 标注 execute() 返回的通用字典类型.


@dataclass
class DockerEnvironmentConfig:
    """DockerEnvironment 的配置项.

    使用 dataclass 的目的, 是把环境的所有可配置参数集中到一个结构化对象中,
    同时自动生成初始化函数, 避免在 DockerEnvironment 中手动处理大量参数.
    """

    # 要启动的 Docker 镜像, 例如 "python:3.11" 或 "ubuntu:22.04".
    # 该字段没有默认值, 表示创建 Docker 环境时必须明确指定运行环境.
    image: str

    # 容器内默认工作目录; 如果 execute() 没有传 cwd, 就使用这个目录.
    # 示例: cwd="/workspace", 则命令默认在容器的 /workspace 中执行.
    cwd: str = "/"
    """Working directory in which to execute commands."""

    # 需要写入容器的环境变量, 例如 {"PYTHONUNBUFFERED": "1"}.
    # 使用 default_factory=dict 是为了让每个配置实例拥有独立字典, 避免多个实例
    # 共享同一个可变默认对象而互相污染配置.
    env: dict[str, str] = field(default_factory=dict)
    """Environment variables to set in the container."""

    # 需要从宿主机转发的环境变量名称, 例如 ["API_TOKEN", "HOME"].
    # 只有宿主机实际存在的变量才会被传入容器, 避免把不存在的变量传成空值.
    forward_env: list[str] = field(default_factory=list)
    """Environment variables to forward to the container.
    Variables are only forwarded if they are set in the host environment.
    In case of conflict with `env`, the `env` variables take precedence.
    """

    # 单条容器命令允许执行的最长时间, 单位为秒.
    # 例如 timeout=30 表示命令超过 30 秒仍未结束时, subprocess.run 会超时.
    timeout: int = 30
    """Timeout for executing commands in the container."""

    # Docker/Podman 可执行文件路径或命令名.
    # 默认使用 docker; 设置 executable="podman" 可以复用同一套实现.
    executable: str = "docker"
    """Path to the docker/container executable."""

    # 传给 docker run 的额外参数, 例如 ["--network", "none"] 或
    # ["--memory", "4g"]. 使用列表而不是拼接字符串, 便于 subprocess 正确处理参数.
    run_args: list[str] = field(default_factory=list)
    """Additional arguments to pass to the docker/container executable."""


class DockerEnvironment:
    """使用 Docker/Podman 直接执行容器命令的环境.

    创建对象时启动一个后台容器, 容器内部执行 sleep infinity 保持存活;
    每次调用 execute() 时通过 docker exec 在这个已有容器中运行命令.
    这种"一个环境对应一个持久容器"的设计可以保留同一任务中的文件修改、依赖
    安装和工作目录状态, 让多轮 Agent 操作使用同一个代码环境.
    """

    def __init__(self, *, config_class: type = DockerEnvironmentConfig, **kwargs):
        """根据关键字配置创建并启动 Docker 容器.

        Args:
            config_class: 配置类, 默认为 DockerEnvironmentConfig.
                允许调用者传入兼容的自定义配置类.
            **kwargs: 传给 config_class 的配置项, 例如:
                image="python:3.11", cwd="/testbed", timeout=60.

        为什么使用 *:
            它强制调用者使用关键字传参, 避免把 image、cwd、timeout 等位置参数
            写错顺序, 提高创建环境时的可读性.
        """
        # 容器 ID 在启动前不存在; 使用 None 表示"尚未启动".
        # cleanup() 会利用这个状态判断是否需要停止容器.
        self.container_id: str | None = None

        # 根据传入的配置类和关键字创建配置对象.
        # 示例: kwargs={"image": "python:3.11"} 时,
        # self.config.image == "python:3.11".
        self.config = config_class(**kwargs)

        # 构造环境对象时立即启动容器, 保证后续 execute() 可以直接使用容器.
        self._start_container()

    def _start_container(self):
        """启动后台容器并记录容器 ID.

        容器使用 sleep infinity 作为主进程保持运行; 如果主进程退出, Docker
        容器也会退出, 后续的 docker exec 就无法执行, 所以不能只启动一次性命令.
        """
        # 生成一个短的随机容器名, 避免多个任务同时运行时发生名称冲突.
        # 示例: microsweagent-a1b2c3d4.
        container_name = f"microsweagent-{uuid.uuid4().hex[:8]}"

        # 使用参数列表构造 docker run 命令, 而不是拼接一个 Shell 字符串.
        # 这样 subprocess 不需要经过 Shell 解析, 镜像名和参数中的空格不会被错误拆分.
        # 最终命令类似:
        #   docker run -d --name microsweagent-a1b2c3d4 -w / python:3.11 sleep infinity
        cmd = [
            self.config.executable,
            "run",
            "-d",  # 后台运行容器, 并立即返回容器 ID.
            "--name",
            container_name,
            "-w",  # 设置容器启动后的默认工作目录.
            self.config.cwd,
            # 允许调用者加入 --network、--memory 等额外 Docker 参数.
            *self.config.run_args,
            self.config.image,
            "sleep",
            "infinity",  # 保持容器主进程运行, 供后续 docker exec 使用.
        ]

        # shlex.join() 只用于打印, 能正确给带空格的参数加引号, 方便复制调试.
        # 实际执行仍然使用 cmd 列表, 而不是执行这段打印出来的字符串.
        print(f"Starting container with command: {shlex.join(cmd)}")

        # 启动容器并等待命令完成.
        #   capture_output=True - 捕获 stdout/stderr, 便于读取返回的容器 ID;
        #   text=True - 直接以字符串处理输出;
        #   timeout=120 - 镜像可能需要下载, 启动阶段允许更长时间;
        #   check=True - docker run 失败时立即抛出异常, 而不是继续使用无效容器.
        result = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            timeout=120,  # docker pull might take a while
            check=True,
        )

        # docker run -d 的标准输出通常是容器 ID.
        # strip() 删除结尾换行, 得到适合传给 docker exec/stop/rm 的纯 ID.
        print(f"Started container {container_name} with ID {result.stdout.strip()}")
        self.container_id = result.stdout.strip()

    def execute(self, command: str, cwd: str = "") -> dict[str, Any]:
        """在持久 Docker 容器中执行一条 Shell 命令并返回统一结果.

        Args:
            command: 要执行的命令, 例如 "pytest -q" 或
                "git diff --stat".
            cwd: 容器内工作目录, 例如 "/testbed"; 传空字符串时使用配置中的
               默认目录 self.config.cwd.

        Returns:
            字典, 例如:
            {"output": "...测试输出...", "returncode": 0}.

        为什么返回字典:
            上层 Agent 既需要读取命令输出, 也需要判断退出码是否成功; 将两者放在
            同一个结果对象中, 比只返回文本更容易统一处理成功和失败情况.
        """
        # 调用者没有显式指定 cwd 时, 回退到容器配置的默认工作目录.
        cwd = cwd or self.config.cwd

        # 容器未成功启动时无法执行命令; assert 可以尽早暴露生命周期错误.
        assert self.container_id, "Container not started"

        # docker exec -w <cwd> 会在已启动容器的指定目录中执行命令.
        # 后续参数先加入执行文件、子命令和工作目录, 再添加环境变量及真正命令.
        cmd = [self.config.executable, "exec", "-w", cwd]

        # forward_env 只转发宿主机中确实存在的变量.
        # 例如 forward_env=["HOME", "API_TOKEN"], 只有 os.getenv(key) 不为 None
        # 时才会追加 -e KEY=value, 避免传入不存在的配置.
        for key in self.config.forward_env:
            if (value := os.getenv(key)) is not None:
                cmd.extend(["-e", f"{key}={value}"])

        # 显式 env 在 forward_env 之后追加, 因此同名变量通常以显式配置为准.
        # 例如宿主机 API_TOKEN 与 config.env["API_TOKEN"] 同时存在时,
        # config.env 的值位于命令后面, 体现"显式配置优先"的意图.
        for key, value in self.config.env.items():
            cmd.extend(["-e", f"{key}={value}"])

        # 使用 bash -lc 执行命令:
        #   -l 让 Shell 以 login shell 方式加载环境;
        #   -c 把 command 当作一整段 Shell 命令执行, 支持管道和 && 等语法.
        # 示例最终参数可能是: container_id, "bash", "-lc", "pytest -q && git status".
        cmd.extend([self.container_id, "bash", "-lc", command])

        # 执行 docker exec, 并把标准输出和标准错误合并到 output 中.
        # 统一输出可以让调用者只处理一个文本字段; returncode 仍然独立保留,
        # 用于判断命令是否成功.
        result = subprocess.run(
            cmd,
            text=True,
            timeout=self.config.timeout,
            encoding="utf-8",
            errors="replace",  # 遇到非法字节时替换, 避免输出解码导致整个任务失败.
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
        )

        # result.stdout 是合并后的命令输出, result.returncode 是 docker exec 返回码.
        return {"output": result.stdout, "returncode": result.returncode}

    def cleanup(self):
        """停止并删除已启动的 Docker 容器.

        清理操作放在独立方法中, 既可以由 __del__ 自动调用, 也可以由调用方在
        任务完成后显式调用. 停止失败时使用 rm -f 作为兜底, 避免留下残余容器.
        """
        # 如果初始化阶段在容器启动前失败, container_id 属性可能是 None,
        # 这时不能执行 stop/rm; getattr 也兼容对象初始化未完成的情况.
        if (
            getattr(self, "container_id", None) is not None
        ):  # if init fails early, container_id might not be set
            print(f"Stopping container {self.container_id}")

            # 先尝试最多等待 60 秒停止容器, 失败则强制删除.
            # 放到后台执行是为了避免对象销毁时清理阻塞主流程太久; 输出重定向到
            # /dev/null 是为了避免解释器退出阶段产生无关的清理日志.
            cmd = f"(timeout 60 {self.config.executable} stop {self.container_id} || {self.config.executable} rm -f {self.container_id}) >/dev/null 2>&1 &"
            subprocess.Popen(cmd, shell=True)

    def __del__(self):
        """对象被垃圾回收时尝试清理容器.

        这是最后一道资源清理保障; 实际代码如果能确定生命周期, 最好仍显式调用
        cleanup(), 因为 Python 的析构时机受引用关系和解释器退出过程影响, 并不绝对可靠.
        """
        self.cleanup()
