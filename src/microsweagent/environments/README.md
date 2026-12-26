# 执行环境

`environments` 目录提供 Agent 执行 Shell 命令的不同后端. 它们通常都提供类似的
`execute(command, cwd=...)` 方法, 因此上层 Agent 可以在不关心底层实现的情况下执行
测试、查看文件或修改代码.

## 环境实现

* `local.py` - 通过 `subprocess.run` 直接在当前机器执行命令.

  适合本地开发和调试; 例如 `command="pytest -q"`、`cwd="/testbed"`.
  由于命令直接作用于宿主机, 使用时需要注意权限和文件安全.

* `docker.py` - 通过 Docker 或 Podman 命令行在容器中执行代码.

  初始化时会启动一个持续运行的容器, 之后使用配置的容器可执行文件调用 `exec` 执行每条命令.
  例如 `image="python:3.11"`、`cwd="/workspace"`.
  使用容器的目的, 是隔离依赖、文件修改和测试过程, 减少对宿主机的影响.

* `singularity.py` - 通过 Singularity 或 Apptainer 在容器中执行命令.

  它适合 HPC、共享服务器等通常提供 Singularity/Apptainer 而不提供 Docker
  daemon 的环境. 每次 `execute()` 都通过 `singularity exec` 启动一次命令.

## 可选环境

* `extra/swerex_docker.py` - 通过 [SWE-ReX](https://github.com/swe-agent/swe-rex) 的 `DockerDeployment` 管理Docker 环境.

  这种方式可以复用 SWE-ReX 的异步 runtime 和部署能力, 但需要额外安装
  `swe-rex` 依赖, 因此放在 `extra` 子目录中.

## 统一返回结果

各实现返回一个字典, 结构通常如下:

```python
{
    "output": "命令的标准输出和错误输出",
    "returncode": 0,
}
```

其中:

- `output` 是命令产生的文本;

- `returncode` 是进程退出码, 通常 `0` 表示成功, 非 `0` 表示失败.

统一返回格式的目的, 是让上层 Agent 可以根据退出码和输出处理结果, 而不必为 Docker、Singularity 和本地环境分别编写解析逻辑.
