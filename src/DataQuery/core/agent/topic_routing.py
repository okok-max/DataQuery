"""Resolve explicit topic navigation within a single conversation."""

from dataclasses import dataclass
import re
from uuid import uuid4

from ..storage.models import Conversation, DEFAULT_TOPIC_ID, TOPIC_NAVIGATION


_NEW_TOPIC = re.compile(
    r"^(?:请\s*)?(?:换(?:一个|个|一下)?新?话题|切换话题|(?:开|开始)(?:一个|个)?新话题|"
    r"聊(?:一个|个)?新话题|/new_topic\b|(?:switch to a |start a )?new topic\b)"
    r"(?:吧|好吗|可以吗)?(?=$|[，,。.!！?？:：;；、\s])",
    re.IGNORECASE,
)
_RESUME_TOPIC = re.compile(
    r"^(?:请\s*)?(?P<command>回到|切回(?:到)?|接着聊|继续聊|/resume_topic\b|"
    r"(?:go |switch )?back to\s+|resume (?:the )?topic\s*)\s*(?P<target>.*)$",
    re.IGNORECASE | re.DOTALL,
)
_SEPARATOR = re.compile(r"[，,。.!！?？:：;；、\n]")
_BACK_REFERENCE = re.compile(r"^(?:刚才|之前|前面|先前|上一个|上一)(?:的那个|那个|的)?")
_TOPIC_SUFFIX = re.compile(r"(?:那个)?(?:话题|问题|对话|讨论)$")
_PREVIOUS = {"上一个", "上一个话题", "上一话题", "previous", "previous topic", "last topic"}
_EARLIER = {"之前", "刚才", "刚才的话题", "之前的话题", "那个话题"}


@dataclass(frozen=True)
class TopicRoute:
    topic_id: str | None
    message: str
    notice: str


def _topic_choices(topics: dict[str, list[str]], choices: list[str]) -> str:
    return "\n".join(
        f"切回 #{index} · {' '.join(messages[0].split())[:48]}"
        for index, (topic_id, messages) in enumerate(topics.items(), start=1)
        if topic_id in choices
    )


def route_topic(conversation: Conversation, message: str) -> TopicRoute | None:
    text = message.strip()
    new_topic = _NEW_TOPIC.match(text)
    if new_topic:
        remainder = text[new_topic.end():].lstrip(" ，,。.!！?？:：;；、\r\n\t")
        return TopicRoute(uuid4().hex, remainder, "已切换到新话题。你想聊什么？")

    resume = _RESUME_TOPIC.match(text)
    if not resume:
        return None

    parts = _SEPARATOR.split(resume["target"], maxsplit=1)
    target = parts[0].strip().removesuffix("吧").strip()
    target_key = target.casefold()
    remainder = parts[1].strip() if len(parts) > 1 else ""
    current = conversation.active_topic_id or DEFAULT_TOPIC_ID
    topics: dict[str, list[str]] = {}
    for item in conversation.messages:
        if item.role == "user" and item.metadata.get("message_type") != TOPIC_NAVIGATION:
            topics.setdefault(item.topic_id or DEFAULT_TOPIC_ID, []).append(item.content)

    if target.startswith("#") and target[1:].isdigit():
        selected = [
            topic_id for index, topic_id in enumerate(topics, start=1)
            if str(index) == target[1:]
        ]
    elif target_key in _PREVIOUS:
        previous = next(
            (item.topic_id or DEFAULT_TOPIC_ID for item in reversed(conversation.messages)
             if (item.topic_id or DEFAULT_TOPIC_ID) != current
             and (item.topic_id or DEFAULT_TOPIC_ID) in topics),
            None,
        )
        selected = [previous] if previous else []
    elif target_key in _EARLIER:
        selected = [topic_id for topic_id in topics if topic_id != current]
    else:
        name = _TOPIC_SUFFIX.sub("", _BACK_REFERENCE.sub("", target)).strip().casefold()
        exact = [
            topic_id for topic_id, messages in topics.items()
            if target and messages[0].strip().casefold() == target_key
        ]
        selected = exact or [
            topic_id for topic_id, messages in topics.items()
            if name and any(name in item.casefold() for item in messages)
        ]
        if not selected and not (
            _BACK_REFERENCE.match(target) or _TOPIC_SUFFIX.search(target)
            or resume["command"].casefold().startswith(("/resume_topic", "resume ", "back ", "go ", "switch ", "切回"))
        ):
            return None

    if len(selected) == 1:
        return TopicRoute(selected[0], remainder, "已切回该话题。你想继续问什么？")
    choices = _topic_choices(topics, selected or list(topics))
    notice = "你想切回哪个话题？请发送对应的编号。" if selected else "没有找到对应的话题。"
    if choices:
        notice = f"{notice}\n{choices}"
    return TopicRoute(None, "", notice)
