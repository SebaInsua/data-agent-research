
from uuid import uuid4

from langchain_core.messages import (
    HumanMessage,
    AIMessage,
    ToolMessage
)


def to_ollama_messages(messages: list) -> list:

    ollama_messages = []

    for message in messages:

        if isinstance(message, HumanMessage):

            ollama_messages.append({
                "role": "user",
                "content": message.content
            })

        elif isinstance(message, AIMessage):

            ollama_message = {
                "role": "assistant",
                "content": message.content
            }

            if message.tool_calls:

                ollama_message["tool_calls"] = [
                    {
                        "function": {
                            "name": tool_call["name"],
                            "arguments": tool_call["args"]
                        }
                    }
                    for tool_call in message.tool_calls
                ]

            ollama_messages.append(ollama_message)

        elif isinstance(message, ToolMessage):

            ollama_messages.append({
                "role": "tool",
                "tool_name": message.name,
                "content": message.content
            })

    return ollama_messages


def from_ollama_message(message: dict) -> AIMessage:

    tool_calls = []

    for tool_call in message.get("tool_calls", []):

        function = tool_call.get("function", {})

        tool_calls.append({
            "name": function.get("name"),
            "args": function.get("arguments", {}),
            "id": str(uuid4()),
            "type": "tool_call"
        })

    return AIMessage(
        content=message.get("content", ""),
        tool_calls=tool_calls
    )
