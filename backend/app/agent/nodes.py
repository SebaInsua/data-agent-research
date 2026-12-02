# -------------------------
# IMPORTS
# -------------------------

from app.agent.state import AgentState
from app.agent.context import build_context

from app.services.llm_service import call_model as ollama_chat
from app.services.tokenizer_service import count_message_tokens
from app.services.message_adapter import from_ollama_message

from app.tools.registry import TOOL_SCHEMAS

# -------------------------
# LOGGING
# -------------------------

def log_debug(section: str, message: str):
    print(f"\n[{section}]")
    print(message)


# -------------------------
# AGENT NODES
# -------------------------

def call_model(state: AgentState):
    # Se agrupan los mensajes y se agregan en bloques
    # mientras que el contexto no supere el limite de tokens.
    context_messages = build_context(state["messages"])

    # DEBUG: INPUT DEL MODELO
    messages_debug = []

    for index, message in enumerate(context_messages, start=1):
        messages_debug.append(
            f"Mensaje #{index}\n"
            f"Type: {message.type}\n"
            f"Content: {str(message.content)[:150]}\n"
            f"Tool Calls: {getattr(message, 'tool_calls', '-')}"
        )

    log_debug(
        "OLLAMA INPUT",
        "\n\n".join(messages_debug)
    )

    # Información de los tokens totales del contexto.
    context_tokens = count_message_tokens(context_messages)

    log_debug(
        "CONTEXT",
        f"Mensajes en historial: {len(state['messages'])}\n"
        f"Mensajes enviados al modelo: {len(context_messages)}\n"
        f"Tokens del contexto: {context_tokens}"
    )

    # Llamada al modelo
    # context_messages = Historial de mensajes en ejecucion.
    # TOOL_SCHEMAS = Definicion de las herramientas disponibles.
    response_data = ollama_chat(
        context_messages,
        TOOL_SCHEMAS
    )

    ollama_response = response_data["message"]

    # Conversión a mensaje LangChain
    model_response = from_ollama_message(ollama_response)

    # Consumo de tokens luego de la respuesta
    prompt_tokens = response_data.get("prompt_eval_count", 0)
    completion_tokens = response_data.get("eval_count", 0)

    log_debug(
        "TOKEN USAGE",
        f"Entrada: {prompt_tokens}\n"
        f"Salida: {completion_tokens}\n"
        f"Total: {prompt_tokens + completion_tokens}"
    )

    log_debug(
        "MODEL TOOL CALLS",
        str(model_response.tool_calls)
    )

    # Actualización del estado
    updates = {
        "response": model_response.content,
        "messages": [model_response],
        "iteration": state["iteration"] + 1,
        "history": [
            "El modelo solicitó ejecutar una herramienta"
            if model_response.tool_calls
            else "El modelo generó una respuesta final"
        ]
    }

    return updates


def limit_reached(state: AgentState):

    return {
        "response": (
            "El agente alcanzó el límite máximo de llamadas al modelo "
            "sin completar la tarea."
        ),
        "history": [
            "La ejecución se detuvo por alcanzar el límite de llamadas"
        ]
    }