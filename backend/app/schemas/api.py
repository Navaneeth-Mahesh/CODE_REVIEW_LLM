from typing import Literal

from pydantic import BaseModel, Field


class ExplainRequest(BaseModel):
    kind: Literal["selection", "file", "function", "class", "algorithm", "dsa", "flow", "complexity", "dependencies"]
    path: str = Field(max_length=600)
    start_line: int | None = Field(default=None, ge=1)
    end_line: int | None = Field(default=None, ge=1)
    symbol: str = Field(default="", max_length=120)
    selected_text: str = Field(default="", max_length=200_000)
    beginner: bool = False


class ImproveRequest(BaseModel):
    path: str = Field(max_length=600)
    start_line: int = Field(ge=1)
    end_line: int = Field(ge=1)
    goal: str = Field(default="", max_length=600)


class ChatRequest(BaseModel):
    message: str = Field(min_length=1, max_length=4000)
    focus_path: str = Field(default="", max_length=600)
