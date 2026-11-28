"""Parser results shared by the Tree-sitter parser and the pure-Python fallback."""

from dataclasses import dataclass, field


@dataclass
class Symbol:
    name: str
    kind: str
    path: str
    start_line: int
    end_line: int
    signature: str
    parent: str = ""
    calls: list[str] = field(default_factory=list)
    complexity: int = 1
    loop_depth: int = 0
    recursive: bool = False
    doc: str = ""

    def as_dict(self) -> dict:
        return self.__dict__.copy()


@dataclass
class ParsedFile:
    symbols: list[Symbol] = field(default_factory=list)
    imports: list[dict] = field(default_factory=list)
    syntax_errors: list[dict] = field(default_factory=list)
    parsed: bool = False
    engine: str = "tree-sitter"  # or "fallback"
