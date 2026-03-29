import requests
from src.config import settings
from src.logger import get_logger
from src.memory import add_tracked_ticket

logger = get_logger("servicenow_tools")

def _get_auth():
    return (settings.servicenow_user, settings.servicenow_password)

def _get_headers():
    return {
        "Content-Type": "application/json",
        "Accept": "application/json"
    }

def create_snow_incident(short_description: str, description: str, telegram_user_id: str, urgency: str = "3") -> str:
    """
    Creates an incident in ServiceNow.
    """
    if not settings.servicenow_instance:
        return "ServiceNow is not configured."
    
    # Append the Telegram User ID to the description so we can query it later
    full_description = f"{description}\n\n[TelegramUser:{telegram_user_id}]"
    
    url = f"{settings.servicenow_instance}/api/now/table/incident"
    payload = {
        "short_description": short_description,
        "description": full_description,
        "urgency": urgency,
        "caller_id": "api.user" # default caller
    }
    
    try:
        response = requests.post(url, auth=_get_auth(), headers=_get_headers(), json=payload)
        response.raise_for_status()
        data = response.json()
        incident_number = data.get("result", {}).get("number")
        
        # Save to DB so we can poll for updates
        add_tracked_ticket(telegram_user_id, incident_number, "")
        
        return f"Incident created successfully: {incident_number}"
    except Exception as e:
        logger.error("create_snow_incident_failed", error=str(e))
        return f"CRITICAL ERROR: Failed to create incident. Do NOT say the ticket was created. Tell the user it failed: {str(e)}"

def get_incident_update(incident_number: str):
    """Fetches key fields of an incident for polling updates."""
    if not settings.servicenow_instance:
        return None
    url = f"{settings.servicenow_instance}/api/now/table/incident"
    params = {"sysparm_query": f"number={incident_number}"}
    try:
        response = requests.get(url, auth=_get_auth(), headers=_get_headers(), params=params)
        response.raise_for_status()
        results = response.json().get("result", [])
        if results:
            inc = results[0]
            return {
                "sys_updated_on": inc.get("sys_updated_on", ""),
                "state": inc.get("state", ""),
                "short_description": inc.get("short_description", "")
            }
    except Exception as e:
        logger.error("get_incident_update_failed", error=str(e), incident=incident_number)
    return None

def get_open_incidents(telegram_user_id: str, caller_id: str = "") -> str:
    """
    Gets open incidents from ServiceNow.
    """
    if not settings.servicenow_instance:
        return "ServiceNow is not configured."
        
    url = f"{settings.servicenow_instance}/api/now/table/incident"
    # Filter by active and ensure it has our Telegram ID tag in the description!
    params = {
        "sysparm_query": f"active=true^descriptionLIKE[TelegramUser:{telegram_user_id}]"
    }
    if caller_id:
        params["sysparm_query"] += f"^caller_id={caller_id}"
        
    try:
        response = requests.get(url, auth=_get_auth(), headers=_get_headers(), params=params)
        response.raise_for_status()
        data = response.json()
        results = data.get("result", [])
        
        if not results:
            return "No open incidents found for you."
            
        formatted = []
        for inc in results[:5]: # Return top 5
            formatted.append(f"- {inc.get('number')}: {inc.get('short_description')} (State: {inc.get('state')})")
            
        return "\n".join(formatted)
    except Exception as e:
        logger.error("get_open_incidents_failed", error=str(e))
        return f"Failed to fetch incidents: {str(e)}"

def resolve_incident(telegram_user_id: str, incident_number: str, resolution_notes: str) -> str:
    """
    Resolves a ServiceNow incident.
    """
    if not settings.servicenow_instance:
        return "ServiceNow is not configured."
        
    # First get the sys_id of the incident
    url = f"{settings.servicenow_instance}/api/now/table/incident"
    params = {"sysparm_query": f"number={incident_number}"}
    
    try:
        response = requests.get(url, auth=_get_auth(), headers=_get_headers(), params=params)
        response.raise_for_status()
        results = response.json().get("result", [])
        
        if not results:
            return f"Incident {incident_number} not found."
            
        sys_id = results[0].get("sys_id")
        
        # Now update it
        update_url = f"{settings.servicenow_instance}/api/now/table/incident/{sys_id}"
        payload = {
            "state": "6", # Resolved state
            "close_notes": resolution_notes,
            "close_code": "Solved (Permanently)"
        }
        
        update_response = requests.put(update_url, auth=_get_auth(), headers=_get_headers(), json=payload)
        update_response.raise_for_status()
        return f"Incident {incident_number} resolved successfully."
        
    except Exception as e:
        logger.error("resolve_incident_failed", error=str(e), incident_number=incident_number)
        return f"Failed to resolve incident: {str(e)}"
