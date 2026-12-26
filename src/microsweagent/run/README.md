# 运行脚本

`run` 目录提供 micro-SWE-agent 的命令行入口和任务运行脚本. 它们负责解析参数、加载配置、创建模型与执行环境, 然后启动对应的 Agent.

## 本地运行

* `hello_world.py` - 最简单的基础 Agent 示例.

  它使用本地执行环境和默认配置, 适合了解最小运行流程.

* `micro.py` - 带人工参与功能的主命令.

  支持简单 REPL 界面和 Textual 可视化界面.

## 沙箱运行

* `github_issue.py` - 获取 GitHub Issue 内容, 在 Docker 环境中克隆仓库并运行 InteractiveAgent.

## 轨迹检查

* `inspector.py` - 使用 Textual 浏览 `.traj.json` 轨迹文件, 支持按步骤和文件切换.

## 扩展命令

* `micro_extra.py` - `micro-extra` 的统一分发入口.

* `extra/config.py` - 管理全局 `.env` 配置文件.

* `extra/swebench.py` - 以批量模式运行 SWE-bench, 可以并行处理多个实例并显示进度.

* `extra/swebench_single.py` - 运行一个指定的 SWE-bench 实例, 适合调试单个任务.

* `extra/utils/batch_progress.py` - 为批量 SWE-bench 运行提供进度条、状态表和 YAML 报告.

## 共用结果文件

`run/utils/save.py` 中的 `save_traj()` 会保存类似下面的轨迹结构:

```json
{
  "info": {
    "exit_status": "Submitted",
    "submission": "最终结果",
    "model_stats": {
      "instance_cost": 0.12,
      "api_calls": 4
    }
  },
  "messages": []
}
```

保存轨迹的目的, 是让用户可以在任务运行结束后检查模型对话、执行结果、费用和退出状态, 而不必依赖终端实时输出.
