"""Structured shapes the model must return.

Free and smaller models often get details of a schema wrong (a string where an object was asked for,
null instead of an empty list). Those slips are repaired here instead of failing the whole answer.
"""

from typing import Literal

from pydantic import BaseModel, Field, field_validator, model_validator


def _text(value) -> str:
    if value is None:
        return ""
    if isinstance(value, str):
        return value
    if isinstance(value, dict):
        return "; ".join(f"{k}: {_text(v)}" for k, v in value.items())
    if isinstance(value, list):
        return " ".join(_text(v) for v in value)
    return str(value)


def _texts(value) -> list[str]:
    if value in (None, ""):
        return []
    return [t for t in (_text(v) for v in (value if isinstance(value, list) else [value])) if t]


class Component(BaseModel):
    name: str
    description: str
    files: list[str] = Field(default_factory=list)


class ProjectSummary(BaseModel):
    summary: str
    purpose: str
    what_it_does: list[str]
    how_it_works: str
    components: list[Component] = Field(default_factory=list)
    learning_notes: list[str] = Field(default_factory=list)
    caveats: list[str] = Field(default_factory=list)


class Suggestion(BaseModel):
    kind: Literal["quality", "security"]
    category: str
    severity: Literal["high", "medium", "low", "info"]
    path: str
    line: int
    title: str
    description: str
    why: str
    fix: str


class Review(BaseModel):
    suggestions: list[Suggestion] = Field(default_factory=list)
    improvements: list[str] = Field(default_factory=list)


class Step(BaseModel):
    title: str = ""
    detail: str = ""

    @model_validator(mode="before")
    @classmethod
    def from_text(cls, value):
        if isinstance(value, str):
            return {"title": "", "detail": value}
        if isinstance(value, dict):
            return {"title": _text(value.get("title") or value.get("step")),
                    "detail": _text(value.get("detail") or value.get("description") or value.get("explanation"))}
        return value


class Related(BaseModel):
    name: str
    path: str = ""
    relation: str = ""

    @model_validator(mode="before")
    @classmethod
    def from_text(cls, value):
        if isinstance(value, str):
            return {"name": value}
        if isinstance(value, dict):
            return {k: _text(value.get(k)) for k in ("name", "path", "relation")}
        return value


class Problem(BaseModel):
    """Something in the shown code that looks wrong. Never treated as confirmed."""

    line: int
    severity: Literal["error", "warning"] = "warning"
    title: str
    detail: str = ""
    fix: str = ""

    @model_validator(mode="before")
    @classmethod
    def tidy(cls, value):
        if isinstance(value, dict):
            level = _text(value.get("severity")).lower()
            return {
                "line": value.get("line"), "title": _text(value.get("title") or value.get("detail"))[:160],
                "detail": _text(value.get("detail") or value.get("description")), "fix": _text(value.get("fix")),
                "severity": "error" if level in ("error", "critical", "high") else "warning",
            }
        return value


class Explanation(BaseModel):
    what: str
    why: str = ""
    steps: list[Step] = Field(default_factory=list)
    inputs: list[str] = Field(default_factory=list)
    outputs: list[str] = Field(default_factory=list)
    related: list[Related] = Field(default_factory=list)
    concepts: list[str] = Field(default_factory=list)
    improvements: list[str] = Field(default_factory=list)
    time_complexity: str = ""
    space_complexity: str = ""
    caveats: list[str] = Field(default_factory=list)
    problems: list[Problem] = Field(default_factory=list)

    @field_validator("what", "why", "time_complexity", "space_complexity", mode="before")
    @classmethod
    def as_text(cls, value):
        return _text(value)

    @field_validator("inputs", "outputs", "concepts", "improvements", "caveats", mode="before")
    @classmethod
    def as_text_list(cls, value):
        return _texts(value)

    @field_validator("steps", "related", mode="before")
    @classmethod
    def as_list(cls, value):
        if value in (None, ""):
            return []
        return value if isinstance(value, list) else [value]

    @field_validator("problems", mode="before")
    @classmethod
    def usable_problems(cls, value):
        """Drop entries without a line number or title rather than rejecting the explanation."""
        good = []
        for item in value if isinstance(value, list) else []:
            if isinstance(item, Problem):
                good.append(item)
            elif isinstance(item, dict) and str(item.get("line", "")).strip().isdigit() and (item.get("title") or item.get("detail")):
                good.append(item)
        return good


class Improvement(BaseModel):
    suggested_code: str
    changes: list[str]
    advantages: list[str]
    disadvantages: list[str]
    caveats: list[str] = Field(default_factory=list)


class Readme(BaseModel):
    markdown: str
