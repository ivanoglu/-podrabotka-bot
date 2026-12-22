from dataclasses import dataclass
from typing import Protocol


@dataclass(frozen=True)
class Campaign:
    title: str
    price_kopecks: int
    budget_kopecks: int
    participants: int
    requirements: str
    materials: tuple[str, ...]


class Marketplace(Protocol):
    def create(self, employer: int, campaign: Campaign) -> int: ...
    def apply(self, uid: int, campaign: int) -> int: ...
    def submit(self, application: int, result: str) -> None: ...
    def review(self, application: int, decision: str) -> None: ...
    def dispute(self, application: int, reason: str) -> None: ...
    def statistics(self, campaign: int) -> dict: ...
