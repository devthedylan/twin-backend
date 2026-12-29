import os
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints


def _read_positive_int(name: str, default: int) -> int:
    try:
        value = int(os.getenv(name, default))
    except ValueError as error:
        raise RuntimeError(f"{name} must be an integer") from error
    if value < 1:
        raise RuntimeError(f"{name} must be greater than 0")
    return value


MAX_HISTORY_TURNS = _read_positive_int("MAX_HISTORY_TURNS", 8)
MAX_MESSAGE_CHARACTERS = _read_positive_int("MAX_MESSAGE_CHARACTERS", 750)

MessageContent = Annotated[
    str,
    StringConstraints(
        strip_whitespace=True, min_length=1, max_length=MAX_MESSAGE_CHARACTERS
    ),
]
ConversationId = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)
]


class ChatMessage(BaseModel):
    model_config = ConfigDict(extra="forbid")

    role: Literal["user", "assistant"]
    content: MessageContent


class ChatRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    conversation_id: ConversationId
    message: MessageContent
    history: list[ChatMessage] = Field(
        default_factory=list, max_length=MAX_HISTORY_TURNS * 2
    )


Bubble = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]


class TwinResponse(BaseModel):
    bubbles: Annotated[list[Bubble], Field(min_length=1, max_length=3)]
