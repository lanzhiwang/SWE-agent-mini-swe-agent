"""消息提示词缓存控制标记的处理工具.

Anthropic 等模型的提示词缓存需要在消息或内容块上设置 cache_control. 这个模块
负责把不同形式的 content 统一转换为可添加缓存标记的结构, 并为最近的用户消息
设置缓存断点.
"""


def _get_content_text(entry: dict) -> str:
    """从消息中提取纯文本内容.

    Args:
        entry: 消息字典, 例如 {"role": "user", "content": "请运行测试"},
            或 content 为单元素文本块列表的消息.

    Returns:
        消息中的文本字符串.

    当前实现要求列表形式的 content 只包含一个文本块, 这是因为缓存处理逻辑
    只针对单个文本内容设计; 多内容块消息应在调用前转换或单独处理.
    """
    # 最常见的消息形式是 content 直接保存字符串.
    if isinstance(entry["content"], str):
        return entry["content"]

    # 列表形式必须只有一个块, 并且该块包含 text 字段.
    # 使用 assert 尽早暴露不符合当前消息协议的数据.
    assert len(entry["content"]) == 1, "Expected single message in content"
    return entry["content"][0]["text"]


def _clear_cache_control(entry: dict) -> None:
    """移除消息级和内容块级已有的 cache_control 标记.

    先清理旧标记再重新设置, 可以避免重复调用 set_cache_control() 时保留过期的
    缓存断点, 使最终缓存位置完全由当前调用的参数决定.
    """
    # content 为列表时, 清理唯一内容块上的标记.
    if isinstance(entry["content"], list):
        assert len(entry["content"]) == 1, "Expected single message in content"
        entry["content"][0].pop("cache_control", None)

    # 无论 content 是字符串还是列表, 都清理消息本身可能存在的标记.
    entry.pop("cache_control", None)


def _set_cache_control(entry: dict) -> None:
    """为一条消息设置 ephemeral 缓存控制标记.

    字符串 content 会被转换为一个文本内容块, 因为内容块才可以保存标准的
    cache_control 字段. 列表 content 则直接在第一个块上添加标记.
    """
    # 字符串消息需要转换成内容块列表, 才能添加内容块级缓存控制.
    # 例如 {"role": "user", "content": "hello"} 会变成:
    # {"role": "user", "content": [{"type": "text", "text": "hello", ...}]}.
    if not isinstance(entry["content"], list):
        entry["content"] = [  # type: ignore
            {
                "type": "text",
                "text": _get_content_text(entry),
                "cache_control": {"type": "ephemeral"},
            }
        ]
    else:
        # 对已有列表形式的消息, 直接给第一个内容块增加 ephemeral 标记.
        entry["content"][0]["cache_control"] = {"type": "ephemeral"}

    if entry["role"] == "tool":
        # 某些工具消息对内容块级 cache_control 的处理存在兼容性问题.
        # 因此工具消息使用消息级标记作为 workaround, 避免缓存请求被服务端拒绝.
        entry["content"][0].pop("cache_control", None)
        entry["cache_control"] = {"type": "ephemeral"}


def set_cache_control(
    messages: list[dict], last_n_messages_offset: int = 0
) -> list[dict]:
    """给最近符合条件的用户消息添加手动缓存控制标记.

    Args:
        messages: 按对话顺序排列的消息列表, 例如 system、user、assistant、user.
        last_n_messages_offset: 从列表末尾反向遍历时跳过的消息数量; 默认 0,
            表示从最后一条消息开始检查.

    Returns:
        添加缓存标记后的消息列表, 顺序与输入相同.

    Processing rules:
        - 先清除所有消息已有的 cache_control;
        - 从最后一条消息向前遍历;
        - 最多给两条符合条件的 user 消息添加缓存标记;
        - 不改变消息原有顺序.

    Note:
        函数内部会直接修改 messages 中的消息字典, 而不是复制每条消息. 调用者
        如果需要保留未修改的原始消息, 应在调用前自行复制.
    """
    # 保存处理后的消息; n_tagged 统计已经设置缓存标记的消息数量.
    new_messages = []
    n_tagged = 0

    # 反向遍历可以优先处理最近的消息, 适合把缓存断点放在对话后部.
    for i_entry, entry in enumerate(reversed(messages)):
        # 重新计算前先清除旧标记, 确保结果不受上一次调用影响.
        _clear_cache_control(entry)

        # 当前只给 user 消息设置标记, 最多设置两处.
        # i_entry >= offset 允许调用者跳过列表末尾的一些消息.
        if (
            n_tagged < 2
            and entry["role"] in ["user"]
            and i_entry >= last_n_messages_offset
        ):
            _set_cache_control(entry)
            n_tagged += 1

        # 由于遍历方向是反向的, 先将消息加入临时列表, 最后再反转回来.
        new_messages.append(entry)

    # 恢复输入消息的原始顺序, 保证对话角色顺序不被破坏.
    return list(reversed(new_messages))
