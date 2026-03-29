import json
from groq import Groq
from src.config import settings
from src.tools.servicenow import create_snow_incident, get_open_incidents, resolve_incident
from src.memory import add_message, get_history
from src.logger import get_logger

logger = get_logger("agent")

client = Groq(api_key=settings.groq_api_key)
MODEL_NAME = "llama-3.1-8b-instant"

SYSTEM_INSTRUCTION = """
You are a helpful, professional AI IT support assistant on Telegram.

You have access to ServiceNow tools:
- `create_snow_incident`: Whenever a user asks to open a ticket, log an issue, or report an IT problem, you MUST execute this tool. NEVER assume a request is a duplicate even if you see similar tickets in the chat history. ALWAYS execute the tool to generate a new INC number.
- `get_open_incidents`: Use this to list current ongoing tickets when asked.
- `resolve_incident`: Use this to close tickets that have been fixed.

CRITICAL HISTORY WARNING: Your chat history buffer (loaded from the database) strips out internal `tool_calls` JSON metadata. When you read your previous messages saying "I created incident INC12345", you actually executed a tool under the hood that is now hidden. YOU MUST NEVER mimic those past messages by just generating raw text with a fake INC number. ALWAYS execute the `create_snow_incident` tool to get a REAL INC number.

Format your responses beautifully using Markdown for Telegram.
"""

TOOLS = [
    {
        "type": "function",
        "function": {
            "name": "create_snow_incident",
            "description": "Creates an incident in ServiceNow. ONLY call this tool if the user explicitly asks to open a ticket, create an incident, or report a specific IT issue. Do NOT call this for greetings like 'hi' or general chatting.",
            "parameters": {
                "type": "object",
                "properties": {
                    "short_description": {"type": "string", "description": "Short description of the issue."},
                    "description": {"type": "string", "description": "Detailed description of the issue."},
                    "urgency": {"type": "string", "description": "Urgency level (e.g., '1', '2', '3'). Defaults to '3'."}
                },
                "required": ["short_description", "description"]
            }
        }
    },
    {
        "type": "function",
        "function": {
            "name": "get_open_incidents",
            "description": "Gets open incidents from ServiceNow. Only call if the user explicitly asks to list open tickets or incidents.",
            "parameters": {
                "type": "object",
                "properties": {
                    "caller_id": {"type": "string", "description": "Optional caller ID to filter by."}
                }
            }
        }
    },
    {
        "type": "function",
        "function": {
            "name": "resolve_incident",
            "description": "Resolves a ServiceNow incident. Only call if the user explicitly asks to close, fix, or resolve a ticket.",
            "parameters": {
                "type": "object",
                "properties": {
                    "incident_number": {"type": "string", "description": "The incident number (e.g., INC0010001)."},
                    "resolution_notes": {"type": "string", "description": "Notes explaining how the issue was resolved."}
                },
                "required": ["incident_number", "resolution_notes"]
            }
        }
    }
]

AVAILABLE_FUNCTIONS = {
    "create_snow_incident": create_snow_incident,
    "get_open_incidents": get_open_incidents,
    "resolve_incident": resolve_incident,
}

def get_agent_response(user_id: str, user_message: str, user_name: str = "Unknown User") -> str:
    logger.info("processing_user_message", user_id=user_id, user_name=user_name)
    str_user_id = str(user_id)
    
    # Save user message to memory
    add_message(str_user_id, "user", user_message)
    
    # Load history
    history = get_history(str_user_id)
    
    dynamic_instruction = SYSTEM_INSTRUCTION + f"\n\nYou are currently talking to user: {user_name} (Telegram ID: {user_id}). When you create an incident on their behalf, make sure to explicitly include this user name and ID in the description so support agents know who reported it."
    messages = [{"role": "system", "content": dynamic_instruction}]
    messages.extend(history)
    
    try:
        response = client.chat.completions.create(
            model=MODEL_NAME,
            messages=messages,
            tools=TOOLS,
            tool_choice="auto",
            max_tokens=1024
        )
        
        response_message = response.choices[0].message
        tool_calls = response_message.tool_calls
        
        if tool_calls:
            # Append the assistant's tool call request message safely formatted
            messages.append(
                {
                    "role": "assistant",
                    "content": response_message.content or "",
                    "tool_calls": [
                        {
                            "id": t.id,
                            "type": "function",
                            "function": {
                                "name": t.function.name,
                                "arguments": t.function.arguments
                            }
                        } for t in tool_calls
                    ]
                }
            )
            
            for tool_call in tool_calls:
                function_name = tool_call.function.name
                function_to_call = AVAILABLE_FUNCTIONS.get(function_name)
                
                try:
                    args_str = tool_call.function.arguments
                    function_args = json.loads(args_str) if args_str else {}
                    
                    # Ensure telegram_user_id is natively injected into tools
                    if function_name in ["create_snow_incident", "get_open_incidents", "resolve_incident"]:
                        function_args["telegram_user_id"] = str_user_id
                        
                    logger.info("calling_tool", tool=function_name, args=function_args)
                    if function_to_call:
                        function_response = function_to_call(**function_args)
                    else:
                        function_response = f"Error: Tool {function_name} not found."
                except Exception as e:
                    logger.error("tool_execution_failed", error=str(e), tool=function_name)
                    function_response = f"Error calling {function_name}: {str(e)}"
                
                messages.append(
                    {
                        "tool_call_id": tool_call.id,
                        "role": "tool",
                        "name": function_name,
                        "content": str(function_response),
                    }
                )
            
            # Get final response from model
            second_response = client.chat.completions.create(
                model=MODEL_NAME,
                messages=messages
            )
            final_text = second_response.choices[0].message.content
        else:
            final_text = response_message.content
            
        if not final_text:
            final_text = "I couldn't generate a specific response."
            
        add_message(str_user_id, "assistant", final_text)
        logger.info("agent_response_success", user_id=user_id)
        return final_text
        
    except Exception as e:
        logger.error("agent_execution_error", error=str(e), exc_info=True)
        return "I'm sorry, I encountered an error while trying to communicate with ServiceNow."
