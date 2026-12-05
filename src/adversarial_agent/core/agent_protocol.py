from typing import Protocol

from adversarial_agent.core.actions import Action
from adversarial_agent.core.events import Event


class Agent(Protocol):
    def on_event(self, event: Event) -> list[Action]: ...
