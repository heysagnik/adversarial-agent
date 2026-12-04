from typing import Protocol

from mm.core.actions import Action
from mm.core.events import Event


class Agent(Protocol):
    def on_event(self, event: Event) -> list[Action]: ...
