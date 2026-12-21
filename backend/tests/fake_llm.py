"""Deterministic fake LangChain chat model — zero network calls."""

from __future__ import annotations

from typing import Any

from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.messages import AIMessage, HumanMessage, ToolMessage
from langchain_core.outputs import ChatGeneration, ChatResult
from pydantic import Field


class FakeChatModel(BaseChatModel):
    structured_result: Any = None
    # keyword (lowercase substring of the last human message) -> list of tool call specs
    tool_plan: dict[str, list[dict]] = Field(default_factory=dict)
    final_reply: str = "Here is what I found for you."
    plain_reply: str = "Welcome to Delos International."
    calls: int = 0
    bind_tools_calls: int = 0

    @property
    def _llm_type(self) -> str:
        return "fake-delos-chat"

    def bind_tools(self, tools, **kwargs):  # noqa: ANN001
        self.bind_tools_calls += 1
        return self

    def _generate(self, messages, stop=None, run_manager=None, **kwargs):  # noqa: ANN001
        self.calls += 1
        has_tool_message = any(isinstance(message, ToolMessage) for message in messages)
        last_human = ""
        for message in reversed(messages):
            if isinstance(message, HumanMessage):
                last_human = (
                    message.content if isinstance(message.content, str) else str(message.content)
                )
                break

        if not has_tool_message:
            lowered = last_human.lower()
            for keyword, specs in self.tool_plan.items():
                if keyword.lower() in lowered:
                    tool_calls = [
                        {
                            "name": spec["name"],
                            "args": spec.get("args", {}),
                            "id": f"call_{self.calls}_{index}",
                            "type": "tool_call",
                        }
                        for index, spec in enumerate(specs)
                    ]
                    message = AIMessage(content="", tool_calls=tool_calls)
                    break
            else:
                message = AIMessage(content=self.plain_reply)
        else:
            message = AIMessage(content=self.final_reply)

        return ChatResult(generations=[ChatGeneration(message=message)])

    def with_structured_output(self, schema, **kwargs):  # noqa: ANN001
        outer = self

        class _Structured:
            async def ainvoke(self, messages, config=None, **kw):  # noqa: ANN001
                result = outer.structured_result
                if callable(result):
                    return result(schema)
                if result is not None:
                    return result
                return schema()

        return _Structured()
