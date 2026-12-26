"""为并行线程分配 API key 的工具.

多个 Agent 线程同时访问模型时, 可以把不同线程分配到不同 API key. 这样做有助于
分散每个 key 的缓存断点、速率限制或配额压力. 分配结果基于线程名称, 在同一进程
中同一线程会稳定地使用同一个 key.
"""

import threading  # 获取当前执行线程的名称.
from typing import Any  # API key 可以是不同字符串类型或兼容对象, 因此使用 Any.

# 记录已经见过的线程名称, 并用列表下标作为线程编号.
# 例如先后出现 worker-1、worker-2, 则列表可能是 ["worker-1", "worker-2"].
# 这里使用模块级状态, 是为了让同一进程不同调用之间保持稳定的线程到 key 映射.
_THREADS_THAT_USED_API_KEYS: list[Any] = []


def get_key_per_thread(api_keys: list[Any]) -> Any:
    """根据当前线程为其选择一个 API key.

    Args:
        api_keys: 可用 key 列表, 例如 ["key-a", "key-b", "key-c"].
            调用者应保证列表非空, 否则取模操作没有合法除数.

    Returns:
        分配给当前线程的 key. 如果选中的元素为空值, 则返回 None.

    Assignment:
        线程在首次调用时按出现顺序获得一个编号; 通过编号对 key 数量取模,
        因此线程数量超过 key 数量时会循环复用 key. 例如 5 个线程和 2 个 key
        会按 key-0、key-1、key-0、key-1、key-0 的方式分配.
    """
    # 获取当前线程名称, 例如主线程通常是 "MainThread", 线程池线程可能是
    # "ThreadPoolExecutor-0_0".
    thread_name = threading.current_thread().name

    # 第一次看到该线程时记录名称; 后续调用保持原列表位置不变.
    if thread_name not in _THREADS_THAT_USED_API_KEYS:
        _THREADS_THAT_USED_API_KEYS.append(thread_name)

    # 列表中的位置就是当前线程的稳定编号.
    thread_idx = _THREADS_THAT_USED_API_KEYS.index(thread_name)

    # 对 key 数量取模, 使 API key 可以在多个线程之间循环复用.
    # 例如 thread_idx=3、len(api_keys)=2 时, key_idx=1.
    key_idx = thread_idx % len(api_keys)

    # 空字符串或其他假值不作为有效 key 返回, 统一转换成 None.
    return api_keys[key_idx] or None
