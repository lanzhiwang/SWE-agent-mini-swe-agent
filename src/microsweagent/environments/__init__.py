"""micro-SWE-agent 的命令执行环境实现集合.

本包提供多种执行环境, 统一通过 execute(command, cwd=...) 执行命令并返回
包含输出和退出码的结果:

- LocalEnvironment: 直接在当前宿主机执行命令;

- DockerEnvironment: 在 Docker 或兼容容器中执行命令;

- SingularityEnvironment: 在 Singularity/Apptainer 容器中执行命令;

- SwerexDockerEnvironment: 通过 SWE-ReX 创建 Docker 执行环境.

将执行环境拆分成独立实现的目的, 是让 Agent 可以在不改变上层逻辑的情况下,
根据安全性、依赖和部署条件选择本地执行或容器隔离执行.
"""
