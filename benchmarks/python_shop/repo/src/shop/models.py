import datetime
from dataclasses import dataclass


class Base:
    created = datetime.datetime.now


@dataclass
class User(Base):
    first: str = ""
    last: str = ""

    def full_name(self) -> str:
        return f"{self.first} {self.last}"


@dataclass
class Order(Base):
    lines: tuple = ()

    def total(self) -> float:
        return sum(self.lines)
