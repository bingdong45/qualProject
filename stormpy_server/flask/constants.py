from pathlib import Path

from zoneinfo import ZoneInfo 

HEADER_PATH = "prism_header.txt"
FOOTER_PATH = "prism_footer.txt"

EXPLAIN_PROMPT_PATH = Path.cwd() / "llm-explaining-test" / "prompts" / "v3-system-prompt.txt"
EXPLAIN_SYSTEM_PROMPT = EXPLAIN_PROMPT_PATH.read_text()

CLASSIFY_PROMPT_PATH = Path.cwd() / "llm-classifying-speech" / "prompts" / "v2-final.txt"
CLASSIFY_SYSTEM_PROMPT = CLASSIFY_PROMPT_PATH.read_text()

#ID to real name mapping (only for actions because parameters will be called verbatim using sourceName)
ID2NAME = {
    # "locationType": "Go From",
    "toLocationType": "Go",
    "stopStretchType": "Stop Stretch Action",
    "saveLogStretchType": "Save Stretch Log",
    "putAsideType": "Put Aside",
    "grabType": "Grab",
    "sayType": "Say",
    "moveForwardType": "Move Forward",
    "rotateType": "Rotate Stretch",
    "slowerStretchType": "Move Slower",
    "fasterStretchType": "Move Faster",
    "skillType": "Action Cluster",
    "handObjToType": "Hand To",
    "lookForType": "Look",
    "resetCameraType": "Reset Camera",
    "adjustGripHeavierType": "Adjust Heavier",
    "adjustGripLighterType": "Adjust Lighter",

}
VERBS = set(name.split()[0].lower() for name in ID2NAME.values())

PARAM_ACCEPTING_TYPES = {
    "grabType",
    "putAsideType",
    "handObjToType", # this takes in two params
    "sayType",
    "moveForwardType",
    "rotateType",
    "toLocationType",
    "lookForType",
}

OBJECT_CONST = {                     
    "target_parcel": "OBJ",
    "other_parcel":         "OBS",
    "cart": "CART",
    "fence" : "FENCE",
    "battery_charging_station": "BATTERY_CHARGING_STATION",
    "package_room": "PACKAGE_ROOM",
    "activity_area": "ACTIVITY_AREA",
    "elderly_room": "ELDERLY_ROOM",
    "broadcast_charger": "BROADCAST_CHARGER",
    "ask_for_charger": "ASK_FOR_CHARGER",
    "ask_for_sensor_help": "ASK_FOR_SENSOR_HELP",
    "excuse_me": "SAY_EXCUSE_ME",
    "ask_heavy_help": "ASK_FOR_HEAVY_HELP",
    #"ask_grab_for_me": "ASK_FOR_GRAB_BEHALF",
    "ask_for_grab_help": "ASK_FOR_GRAB_BEHALF",
    "ask_for_pick_remove_help": "ASK_FOR_GRAB_BEHALF"
}

PARAM_PREFIXES = {          # first word of every parameter you support
    "target", "other", "cart", "fence", "elderly", "facility", "person"
}


CHI = ZoneInfo("America/Chicago")


ACTIONS = {
    "toLocationType", "moveForwardType", "rotateType", "grabType", "putAsideType",
    "handObjToType", "sayType", "stopStretchType", "saveLogStretchType", "lookForType", "resetCameraType",
    "adjustGripHeavierType", "adjustGripLighterType", 
}