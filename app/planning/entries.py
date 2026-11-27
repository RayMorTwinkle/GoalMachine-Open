"""Text-only replay contracts at the gateway boundary. Network transports stay external."""
import json
from typing import Annotated, Any, Literal
from pydantic import BaseModel, ConfigDict, Field, StringConstraints

Text = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=1000)]
EventId = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=128)]


class Entry(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


class WebEntry(Entry):
    source: Literal["web"]
    request_id: EventId
    text: Text


class FeishuText(Entry):
    message_id: EventId
    text: Text


class FeishuEntry(Entry):
    source: Literal["feishu"]
    message: FeishuText


class QQEntry(Entry):
    source: Literal["qq"]
    message_id: EventId
    content: Text


Replay = Annotated[WebEntry | FeishuEntry | QQEntry, Field(discriminator="source")]


def unpack(entry: Replay) -> tuple[str, str]:
    if isinstance(entry, FeishuEntry):
        return entry.message.message_id, entry.message.text
    if isinstance(entry, QQEntry):
        return entry.message_id, entry.content
    return entry.request_id, entry.text


def extract_text(message: Any) -> str:
    """Read text from a Feishu SDK message and discard bot mentions."""
    try:
        body = json.loads(message.content)
    except (AttributeError, TypeError, ValueError):
        return ""
    text = body.get("text") if isinstance(body, dict) else None
    if not isinstance(text, str):
        return ""
    return " ".join(word for word in text.split() if not word.startswith("@_"))


def extract_c2c(event: dict) -> dict | None:
    """Decode the text fields used by the QQ private-message handler."""
    data = event.get("d") or {}
    if event.get("t") != "C2C_MESSAGE_CREATE" or not isinstance(data, dict):
        return None
    author = data.get("author") or {}
    content = data.get("content", "")
    if not isinstance(author, dict) or not isinstance(content, str):
        return None
    return {"openid": author.get("user_openid"), "content": content, "msg_id": data.get("id")}
