"""Base agent abstraction for the test case generation pipeline."""

from abc import ABC, abstractmethod
from typing import TypeVar

from app.agents.state import TestCaseGenerationState

State = TypeVar("State", bound=TestCaseGenerationState)


class BaseAgent(ABC):
    """所有测试用例生成 Agent 的基类。

    Agent 之间不直接调用，只能通过 ``TestCaseGenerationState`` 传递信息。
    """

    name: str = "base"

    @abstractmethod
    def run(self, state: State) -> State:
        """执行本 Agent 的职责并返回更新后的状态对象。"""
        raise NotImplementedError
