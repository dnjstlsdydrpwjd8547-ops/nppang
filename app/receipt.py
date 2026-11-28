"""LLM이 뽑은 품목 검증과 규칙 기반 대체 파서. (순수 로직)"""
from dataclasses import dataclass, field


@dataclass(frozen=True)
class ParsedItem:
    name: str
    price: int


@dataclass
class ParseResult:
    items: list[ParsedItem] = field(default_factory=list)
    discarded: list[tuple[str, str]] = field(default_factory=list)
    stated_total: int | None = None

    @property
    def mismatch(self) -> int:
        raise NotImplementedError


def validate_llm_items(data, source: str) -> ParseResult:
    raise NotImplementedError


def parse_with_rules(source: str) -> ParseResult:
    raise NotImplementedError
