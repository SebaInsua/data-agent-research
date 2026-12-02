from app.services.tokenizer_service import count_message_tokens


# -------------------------
# CONFIGURATION
# -------------------------

MAX_CONTEXT_TOKENS = 12000


# -------------------------
# CONTEXT MANAGEMENT
# -------------------------


def group_messages(messages: list) -> list:

    groups = []
    current_group = []

    for message in messages:

        if message.type == "human":

            if current_group:
                groups.append(current_group)

            current_group = [message]

        elif current_group:
            current_group.append(message)

    if current_group:
        groups.append(current_group)

    return groups



def build_context(messages: list) -> list:

    groups = group_messages(messages)

    selected_groups = []
    candidate_messages = []

    for group in reversed(groups):

        candidate_messages = group + candidate_messages

        tokens = count_message_tokens(
            candidate_messages,
            add_generation_prompt=True
        )

        if tokens <= MAX_CONTEXT_TOKENS:
            selected_groups.append(group)
        else:
            break

    selected_groups.reverse()

    context_messages = []

    for group in selected_groups:
        context_messages.extend(group)

    return context_messages
