from src.agent import get_agent_response

if __name__ == "__main__":
    import asyncio
    # It's an async environment if we used telegram, but get_agent_response is synchronous!
    response = get_agent_response("test_user_999", "Can you list my open tickets?")
    print("RESPONSE:", response)
