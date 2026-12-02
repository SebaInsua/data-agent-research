
from transformers import AutoTokenizer
from app.services.message_adapter import to_ollama_messages


MODEL_NAME = "Qwen/Qwen2.5-7B-Instruct"

tokenizer = AutoTokenizer.from_pretrained(MODEL_NAME)


def count_tokens(text: str) -> int:
    tokens = tokenizer.encode(text)
    return len(tokens)


def inspect_chat_template(messages: list):

    formatted_messages = to_ollama_messages(messages)

    formatted_prompt = tokenizer.apply_chat_template(
        formatted_messages,
        tokenize=False,
        add_generation_prompt=True
    )

    print(formatted_prompt)


def count_message_tokens(
    messages: list,
    add_generation_prompt: bool = True
) -> int:

    formatted_messages = to_ollama_messages(messages)

    token_ids = tokenizer.apply_chat_template(
        formatted_messages,
        tokenize=True,
        add_generation_prompt=add_generation_prompt,
        return_dict=True
    )

    return len(token_ids["input_ids"])
