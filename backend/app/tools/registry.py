from app.tools.read_file import read_file

# -------------------------
# AVAILABLE TOOLS
# -------------------------

TOOLS = [
    read_file
]


# -------------------------
# TOOL SCHEMAS
# -------------------------

# FORMATO QUE ESPERA EL MODELO

TOOL_SCHEMAS = [
    {
        "type": "function",
        "function": {
            "name": tool.name,
            "description": tool.description,
            "parameters": tool.tool_call_schema.model_json_schema()
        }
    }
    for tool in TOOLS
]