from flask import Flask, request, jsonify
from flask_cors import CORS, cross_origin

import os, itertools
import re
from pathlib import Path
from pprint import pprint
from datetime import datetime
from zoneinfo import ZoneInfo 
from collections import defaultdict
from copy import deepcopy

import stormpy

from openai import OpenAI

app = Flask(__name__)

CORS(
    app,
    resources={r"/receive_*": {"origins": "http://localhost:5173"}},
    supports_credentials=True,           # if you ever send cookies/Authorization
    allow_headers=["Content-Type"], 
)

last_program_data = None; childrenIdList = None

        
actions_list      = []          

program2actions = defaultdict(list)
seq2actions = defaultdict(list)
fallback2components = defaultdict(list)
concurrent2actions = defaultdict(list)
action2param = defaultdict(list)



cluster2children = defaultdict(list); program2cluster = defaultdict(list); namified_cluster2children = defaultdict(list)
battery20Warning = False; battery5Warning = False; chargePending = False

CHI = ZoneInfo("America/Chicago")

full_template_file_path = os.path.join(os.getcwd(), "programIdTemplates.txt")
with open(full_template_file_path, "r") as file:
    # Read each line, strip newline characters, and add to a set
    programDataIdList = {line.strip() for line in file}


HEADER_PATH = "prism_header.txt"
FOOTER_PATH = "prism_footer.txt"

EXPLAIN_PROMPT_PATH = Path.cwd() / "llm-explaining-test" / "prompts" / "v3-system-prompt.txt"
EXPLAIN_SYSTEM_PROMPT = EXPLAIN_PROMPT_PATH.read_text()

CLASSIFY_PROMPT_PATH = Path.cwd() / "llm-classifying-speech" / "prompts" / "v2-final.txt"
CLASSIFY_SYSTEM_PROMPT = CLASSIFY_PROMPT_PATH.read_text()

#ID to real name mapping (only for actions because parameters will be called verbatim using sourceName)
ID2NAME = {
    "locationType": "Go From",
    "toLocationType": "Go To",
    "stopStretchType": "Stop Stretch Action",
    "saveLogStretchType": "Save Stretch Log",
    "putAsideType": "Put Aside Object",
    "grabType": "Grab Object",
    "sayType": "Stretch Say",
    "moveForwardType": "Move Forward",
    "rotateType": "Rotate Stretch",
    "slowerStretchType": "Move Slower",
    "fasterStretchType": "Move Faster",
    "skillType": "Action Cluster",
    "handObjToType": "Hand To",

}

PARAM_ACCEPTING_TYPES = {
    "grabType",
    "putAsideType",
    "handObjToType", # this takes in two params
    "sayType",
    "moveForwardType",
    "rotateType",
    "toLocationType"
}

OBJECT_CONST = {                     
    "target_parcel": "OBJ",
    "other_residents_parcel":         "OBS",
    "battery_charging_station": "CHARGER",
    "broadcast_charger": "BROADCAST_CHARGER",
    "ask_for_charger": "ASK_FOR_CHARGER",
}

PARAM_PREFIXES = {          # first word of every parameter you support
    "target", "other", "elderly", "facility", "person"
}

##########
# Prism file writing-related functions
def timestamp_name(folder: Path, stem: str = "gripper") -> Path:
    """Return a Path with timestamp; add _### suffix if needed."""
    ts = datetime.now().strftime("%Y%m%d_%H%M%S")
    candidate = folder / f"{ts}_{stem}.prism"
    for n in itertools.count(1):
        if not candidate.exists():
            return candidate
        candidate = folder / f"{ts}_{stem}_{n:03}.prism"
    return candidate


# def _const_for(action: str) -> str:
#     parts = action.split("_")
#     if len(parts) < 3 : 
#         return "NONE"
#     param_key = "_".join(parts[2:]).lower() 

#     return OBJECT_CONST.get(param_key, "NONE")

def _const_for(sub_action: str) -> str:
    """
    Returns the OBJECT_CONST code (e.g. "CHARGER", "BROADCAST_CHARGER")
    for one *sub-action* such as

        "say_broadcast_charger"
        "go_to_battery_charging_station"
        "grab_target_parcel"

    ─ The leading verb ("go", "say", …) is skipped.
    ─ If the next token is the preposition "to", that is also skipped.
    ─ We then look for the *longest* suffix of the remaining tokens that
      matches a key in OBJECT_CONST.  (That lets you map two-word and
      three-word objects with the same code table.)
    """
    tok = sub_action.split("_")

    # 1) drop the verb
    if tok and tok[0] in {"grab", "hand", "put", "go", "move", "say"}:
        tok = tok[1:]

    # 2) drop the optional "to"
    if tok and tok[0] == "to":
        tok = tok[1:]

    if not tok:
        return "NONE"

    # 3) try longest-to-shortest suffix against the dictionary
    for start in range(len(tok)):
        key = "_".join(tok[start:]).lower()         # longest first
        if key in OBJECT_CONST:
            return OBJECT_CONST[key]

    return "NONE"        # nothing matched

def transition_concur(actions, pc_idx):
    guard   = f"pc={pc_idx}"
    updates = [f"(pc'={pc_idx+1})"]
    # … build updates exactly as before …
    name = "_".join(actions)
    return f"[{name}] {guard} -> {' & '.join(updates)};"


# def transition_concur(actions_list):
#     guard   = f"pc=0" # TODO: this would change when concurrentType reads skillType before or even with several batches of concurrent actions
#     updates = [f"(pc'=1)"] #TODO: same case as well or even with several batches of concurrent actions

#     for action in actions_list:

#         if "grab" in action:
#             const = _const_for(action) # write a different _const_for for concurrent actions
#             guard   += " & held = NONE"
#             updates += [f"(held'={const})"]
#             if const == "OBJ":                  # target object
#                 updates += [
#                     f"(lastAction'=ACT_GRAB_{const})",
#                     "(everHeld_OBJ'=true)"      # remember we’ve held the target
#                 ]
#             elif const == "NONE":
#                 updates += ["(lastAction'=ACT_NONE)"]
#             else:
#                 updates += [f"(lastAction'=ACT_GRAB_{const})"]
                        

#         if "put" in action:        
#             const = _const_for(action)
#             #guard   += f" & held = {const}"
#             updates += ["(held'=NONE)"]
#             if const == "NONE":
#                 updates += ["(lastAction'=ACT_NONE)"]
#             else:
#                 updates += [f"(lastAction'=ACT_MOVE_{const})"]

#         if "hand" in action:
#             const = _const_for(action)
#             #guard   += f" & held = {const}"
#             updates += ["(held'=NONE)"] 
#             if const == "NONE":
#                 updates += ["(lastAction'=ACT_NONE)"]
#             else:
#                 updates += [f"(lastAction'=ACT_HAND_{const})"]
        
#         if "move" in action:
#             const = _const_for(action)
        
#         if "go" in action:
#             const = _const_for(action)
#             if const == "NONE":
#                 updates += ["(lastAction'=ACT_NONE)"]
#             else:
#                 updates += [f"(lastAction'=ACT_GO_{const})"]

#         if "say" in action:
#             const = _const_for(action)
#             if const == "NONE":
#                 updates += ["(lastSay'=SAY_NONE)"]
#             else:
#                 updates += [f"(lastSay'=SAY_{const})"]

#         # else:
#         #     raise ValueError(f"Unknown verb in action '{action}'")
#     concurrent_action = "_".join(actions_list)
#     return f"[{concurrent_action}] {guard} -> {' & '.join(updates)};"

def transition_seq(idx: int, action: str) -> str:
    """
    Builds a PRISM transition line, even if the action has no parameter
    (e.g. 'grab_object').  Missing constants are mapped to 'GEN'.
    """
    guard   = f"pc={idx}"
    updates = [f"(pc'={idx+1})"]

    verb = action.split("_")[0]

    if verb == "grab":
        const = _const_for(action) # what to check - if const gives the right parameter
        guard   += " & held = NONE"
        updates += [f"(held'={const})"]
        if const == "OBJ":                  # target object
            updates += [
                f"(lastAction'=ACT_GRAB_{const})",
                "(everHeld_OBJ'=true)"      # remember we’ve held the target
            ]
        elif const == "NONE":
            updates += ["(lastAction'=ACT_NONE)"]
        else:
            updates += [f"(lastAction'=ACT_GRAB_{const})"]
                    

    elif verb == "put":        
        const = _const_for(action)
        #guard   += f" & held = {const}"
        updates += ["(held'=NONE)"]
        if const == "NONE":
            updates += ["(lastAction'=ACT_NONE)"]
        else:
            updates += [f"(lastAction'=ACT_MOVE_{const})"]

    elif verb == "hand":
        const = _const_for(action)
        #guard   += f" & held = {const}"
        updates += ["(held'=NONE)"] 
        if const == "NONE":
            updates += ["(lastAction'=ACT_NONE)"]
        else:
            updates += [f"(lastAction'=ACT_HAND_{const})"]
    
    elif verb == "move":
        const = _const_for(action)
    
    elif verb == "go":
        const = _const_for(action)
        if const == "NONE":
            updates += ["(lastAction'=ACT_NONE)"]
        else:
            updates += [f"(lastAction'=ACT_GO_{const})"]

    elif "say" in action:
        const = _const_for(action)
        if const == "NONE":
            updates += ["(lastSay'=SAY_NONE)"]
        else:
            updates += [f"(lastSay'=SAY_{const})"]

    else:
        raise ValueError(f"Unknown verb in action '{action}'")

    return f"[{action}] {guard} -> {' & '.join(updates)};"


def write_prism(skill_id, actions_list, out_folder, file_ts, warn20 = False, warn5 = False):
    global HEADER_PATH
    global FOOTER_PATH

    hd_ft_folder = os.path.join(os.getcwd(), "grab-model-checking")
    full_header_path = os.path.join(hd_ft_folder, HEADER_PATH)
    full_footer_path = os.path.join(hd_ft_folder, FOOTER_PATH)

    n = len(actions_list)

    header = Path(full_header_path).read_text()

    battery_globals = [
        f"global battery20Warning: bool init {'true' if warn20 else 'false'};",
        f"global battery5Warning : bool init {'true' if warn5  else 'false'};",
        ""
    ]

    footer = Path(full_footer_path).read_text()

    lines = [
        "module action_sequence",
        f"\tpc : [0..{n}] init 0;",
        "\theld : [0..2] init NONE;",
        "\tlastAction: [0..8] init ACT_NONE;",
        "\tlastSay: [0..2] init SAY_NONE;"
    ]

    # either call transition_seq depending on the prefix of skill_id
    # if skill_id.startswith("skill") then call transition_seq
    # elif skill_id.startswith("concurrent") then call transition_concur
   
    # for i, act in enumerate(actions_list):
    #     if skill_id.startswith("skill"):
    #         lines.append(transition_seq(i, act))
            
    #     if skill_id.startswith("concurrent"): # instead of for loop let's just pass the whole actions_list and create action name in ransition_concur
    #         lines.append(transition_concur(i, act))

    if skill_id.startswith("skill"):
        for i, act in enumerate(actions_list):
            lines.append(transition_seq(i, act))
    elif skill_id.startswith("concurrent"):
        lines.append(transition_concur(actions_list))
    lines.append("endmodule")

    prism_text = "\n".join([header, *battery_globals, "", *lines, "", footer])

    #outfile = out_folder / f"{ts}_hold.prism" # this holds one prism for one skillType -> REMEMBER: do this in the real version
    outfile = out_folder / f"{file_ts}_hold.prism"
    
    outfile.write_text(prism_text)
    return str(outfile)

#########
# Model checking-related functions
def explain_ltl(action_sequence, ltl_props):
    global EXPLAIN_PROMPT_PATH, EXPLAIN_SYSTEM_PROMPT
    
    # LLM violation interpretation
    client = OpenAI(api_key=os.getenv("OPENAI_API_KEY"))

    messages = [
        {"role": "system", "content": EXPLAIN_SYSTEM_PROMPT},
        {
            "role": "user",
            "content": (
                f"Action sequence: {action_sequence}\n"
                f"LTL properties: {ltl_props}\n"
                "Explanation:"
            ),
        },
    ]
    #print("messages, ", messages)
    reply = client.chat.completions.create(
        model="gpt-4o-mini",
        messages=messages,
        temperature=0.2,
    )
    #print("reply, ", reply)
    return reply.choices[0].message.content.strip()

def flattened_cluster(cluster_id):
    """
    Convert one cluster into the list of *transitions* it contributes
    to the overall program timeline.

      • skill-…   →  ['grab_target_parcel', 'move_to_kitchen', …]
      • concurrent-… →  [['grab_target_parcel', 'say_broadcast_charger']]
                       (wrapped in a list; one element == one transition)
    """
    acts = namified_cluster2children[cluster_id]

    if cluster_id.startswith("concurrent"):
        return [acts]                 # ONE transition = list of sub-actions
    return acts                       # many transitions (plain strings)


def write_prism_for_program(program_id, out_folder, file_ts,
                            warn20=False, warn5=False):

    clusters = program2cluster[program_id]           # ← order from the GUI
    transitions = []                                 # lines to append
    pc = 0

    for cid in clusters:
        print("cid, ", cid)
        for unit in flattened_cluster(cid):
            print("unit, ", unit)
            if isinstance(unit, list):               # a concurrent cluster
                transitions.append(transition_concur(unit, pc))
                pc += 1
            else:                                    # plain action string
                transitions.append(transition_seq(pc, unit))
                pc += 1

    print("transitions, ", transitions)
    # header / footer identical to your old function … ------------------
    hd_ft_folder = Path.cwd() / "grab-model-checking"
    header = (hd_ft_folder / HEADER_PATH).read_text()
    footer = (hd_ft_folder / FOOTER_PATH ).read_text()

    battery_globals = [
        f"global battery20Warning: bool init {'true' if warn20 else 'false'};",
        f"global battery5Warning : bool init {'true' if warn5  else 'false'};",
        ""
    ]
    body = "\n".join(
        ["module action_sequence",
         f"\tpc : [0..{pc}] init 0;",
         "\theld : [0..2] init NONE;",
         "\tlastAction: [0..8] init ACT_NONE;",
         "\tlastSay: [0..2] init SAY_NONE;",
         *transitions,
         "endmodule"]
    )

    prism_text = "\n".join([header, *battery_globals, "", body, "", footer])

    # one PRISM file per EDIT, not per cluster
    outfile = out_folder / f"{file_ts}_{program_id}.prism"
    outfile.write_text(prism_text)
    return outfile


def model_check_program(program_id):
    global battery20Warning, battery5Warning, chargePending

    if not program2cluster.get(program_id):
        return {}
    
    ts_folder = Path.cwd() / "grab-model-checking" / "prisms"
    ts_folder.mkdir(exist_ok=True)

    file_ts = datetime.now(CHI).strftime("%m%d%H%M%S")
    prism_path = write_prism_for_program(
        program_id, ts_folder, file_ts,
        battery20Warning, battery5Warning)
    
    keyword_set = set()
    for cid in program2cluster[program_id]:
        for act in namified_cluster2children[cid]:
            keyword_set.update(act.split("_"))
    keyword_set.update(
        ["battery5Warning","battery20Warning","ask_for_charger","broadcast_charger"]
    )

    ltl_file = Path.cwd() / "grab-model-checking" / "ltls.txt"
    formulas = [
        f for f in ltl_file.read_text().splitlines()
        if sum(1 for kw in keyword_set if kw in f) >= 2
    ]

    violations = []
    prism = stormpy.parse_prism_program(str(prism_path))
    model = stormpy.build_model(prism)
    for f in formulas:
        ok = stormpy.model_checking(model,
                                    stormpy.parse_properties(f, prism)[0]).at(0)
        if not ok:
            violations.append(f)

    clean = not violations
    if clean and chargePending:
        battery20Warning = battery5Warning = chargePending = False

    return {
        "violations": ([]
                       if clean
                       else [explain_ltl("[…whole program…]", ", ".join(violations))]),
        "clean": clean,
        "charge_pending": chargePending}
    

def model_checking(namified_action_list, skill_id):
    """Write / rewrite the PRISM file for one skill cluster."""
    global battery20Warning
    global battery5Warning
    global chargePending

    violated = [] 

    base = Path.cwd() / "grab-model-checking" / "prisms" 
    candidate_folders = sorted(base.glob(f"*_{skill_id}")) 
    if candidate_folders:
        base = candidate_folders[0]                          
        ts   = base.name.split("_", 1)[0]                    # grab the saved HHMMSS
    else:
        ts   = datetime.now(CHI).strftime("%m%d%H%M%S")
        base = base / f"{ts}_{skill_id}"
        base.mkdir(parents=True, exist_ok=True)              # create only once

    if not namified_action_list:
        if base.exists():
            for f in base.glob("*.prism"):
                f.unlink(missing_ok=True)
            base.rmdir()
        return

    file_ts = datetime.now(CHI).strftime("%H%M%S")  
    write_prism(skill_id, namified_action_list, base, file_ts, battery20Warning, battery5Warning)
    out_file = base / (file_ts + '_hold.prism')          
    print(f"PRISM written to {out_file}")

    # LTL model checking
    ltl_file = Path.cwd() / "grab-model-checking" / "ltls.txt"
    ltl_lines = [line.strip() for line in ltl_file.read_text().splitlines()]

    keywords = set()
    for action in namified_action_list:
        parts = action.split("_")
        keywords.update(parts)

        if "grab" in action or "hand" in action:
            if "target_parcel" in action:
                keywords.update({"delivery", "hand"})
        if "charging" in action:
            keywords.update({"charger"})

    keywords.update(["battery5Warning", "battery20Warning", "ask_for_charger", "broadcast_charger"])


    print("keywords, ", keywords)

    relevant_formulas = []
    for formula in ltl_lines:
        match_count = sum(1 for kw in keywords if kw in formula)
        if match_count >= 2: # at least one match for the action and another match for the parameter
            relevant_formulas.append(formula)
    
    prism_program = stormpy.parse_prism_program(str(out_file))
    prism_model = stormpy.build_model(prism_program)
    for formula in relevant_formulas:
        properties = stormpy.parse_properties(formula, prism_program)
        ok = stormpy.model_checking(prism_model, properties[0]).at(0)
        print("formula/ok, ", formula, ok)
        if not ok: 
            violated.append(formula)

    clean = (len(violated) == 0)


    result = {
        "violations": (
            [] if clean else
            [explain_ltl("[" + ", ".join(namified_action_list) + "]", ", ".join(violated))]),
            "clean": clean,
            "charge_pending": chargePending,     # echo current flag
    }
    print("what is the result, ", result)
    if clean and chargePending:
        battery20Warning = False
        battery5Warning = False
        chargePending = False
    return result

    # if not violated:
    #     return ""
    
    # action_str = "[" + ", ".join(namified_action_list) + "]"
    # props_str  = ", ".join(violated)

    # return explain_ltl(action_str, props_str)
ACTIONS = {
    "toLocationType", "moveForwardType", "rotateType", "grabType", "putAsideType",
    "handObjToType", "sayType", "stopStretchType", "saveLogStretchType"
}


def starts_with_any(s, prefixes):
    return any(s.startswith(p) for p in prefixes)
def snake_case(s):
    return s.lower().replace(" ", "_")

def format_param_str(param_str):
    if not param_str:
        return ""
    parts = param_str.split("+")
    main = parts[0].replace(" ", "_").lower()
    return main  # You could add type info too if needed
       
def namify_entry(entry):
    if isinstance(entry, list):
        # Nested structure like [say, putAside]
        nested = [namify_entry(e) for e in entry]
        return "_".join(nested)
    
    if "_" in entry:
        action_part, param_part = entry.split("_", 1)
    else:
        action_part, param_part = entry, ""

    # Extract action type
    action_type_match = re.match(r"([a-zA-Z]+Type)", action_part)
    action_type = action_type_match.group(1) if action_type_match else None
    readable_name = ID2NAME.get(action_type, action_type or "Unknown")
    name_snake = snake_case(readable_name)
    
    if param_part:
        param_str = format_param_str(param_part)
        return f"{name_snake}_{param_str}"
    else:
        return name_snake

def namify(raw_list):
    result = []
    for item in raw_list:
        if isinstance(item, list):
            result.append(namify_entry(item))  # Join and flatten nested
        else:
            result.append(namify_entry(item))
    return result

def parameterize(program_id):
    """
    Given a program_id, return the full list of parameterized and readable
    actions in execution order.
    
    Returns:
        prism_list: list of strings or list-of-strings (for concurrent groups)
    """
    raw_list = []

    def resolve_action(action_id):
        """Attach param to action if any."""
        param = action2param.get(action_id, "")
        return f"{action_id}_{param}" if param else action_id

    def resolve_skill(skill_id):
        """Convert each action in a skill into its param-augmented form."""
        return [resolve_action(aid) for aid in seq2actions.get(skill_id, [])]

    def resolve_fallback(fb_id):
        """Convert fallback into a list of resolved actions or skills."""
        result = []
        for c in fallback2components.get(fb_id, []):
            if c.startswith("skill"):
                result.extend(resolve_skill(c))
            elif c.startswith("concurrent"):
                result.append(resolve_concurrent(c))
            else:  # plain action
                result.append(resolve_action(c))
        return result

    def resolve_concurrent(cid):
        """Return one list of param-augmented actions for concurrent block."""
        return [resolve_action(aid) for aid in concurrent2actions.get(cid, [])]

    for top in program2actions.get(program_id, []):
        if top.startswith("skill"):
            print("top, ", top)
            raw_list.extend(resolve_skill(top))
        elif top.startswith("fallback"):
            print("top, ", top)
            raw_list.extend(resolve_fallback(top))
        elif top.startswith("concurrent"):
            print("top, ", top)
            raw_list.append(resolve_concurrent(top))  # single transition
        else:  # direct action
            print("top, ", top)
            raw_list.append(resolve_action(top))

    return raw_list

def get_all_action_ids(program_id):
    """Recursively collects all action IDs in the program."""
    all_ids = []

    for item in program2actions[program_id]:
        if starts_with_any(item, ACTIONS):
            all_ids.append(item)

        elif item.startswith("skill"):
            all_ids.extend(seq2actions.get(item, []))

        elif item.startswith("fallback"):
            all_ids.extend(fallback2components.get(item, []))

        elif item.startswith("concurrent"):
            all_ids.extend(concurrent2actions.get(item, []))

    return all_ids

def revise_model(deleted_thing_id, deleted_from_parentId):
    global program2actions, seq2actions, fallback2components, concurrent2actions, action2param

    # 1. action from program
    if starts_with_any(deleted_thing_id, ACTIONS) and deleted_from_parentId.startswith("program"):
        program_id = deleted_from_parentId

        program2actions[program_id].remove(deleted_thing_id)

        for program_id, children in program2actions.items():

            raw_list = parameterize(program_id)
            print(f"\n[RAW_LIST for {program_id}]\n", raw_list)

            # namify
            prism_actions = namify(raw_list)
            print(f"\n[PRISM_LIST for {program_id}]\n", prism_actions)
            break


    # 2. skill from program
    elif deleted_thing_id.startswith("skill") and deleted_from_parentId.startswith("program"):
        program_id = deleted_from_parentId

        program2actions[program_id].remove(deleted_thing_id)

        for program_id, children in program2actions.items():

            raw_list = parameterize(program_id)
            print(f"\n[RAW_LIST for {program_id}]\n", raw_list)

            # namify
            prism_actions = namify(raw_list)
            print(f"\n[PRISM_LIST for {program_id}]\n", prism_actions)
            break

    # 3. action from skill
    # ["actionA", "skill"]
    # skill -> ["actionB", "actionC"]

    # if remove actionB: ["actionA", "actionC"]
    # then skill -> ["actionC"]

    # if remove skill: then just print actionA straight from program

    # THIS WORKS.  test this 3 and then 2

    elif starts_with_any(deleted_thing_id, ACTIONS) and deleted_from_parentId.startswith("skill"):
        seq2actions[deleted_from_parentId].remove(deleted_thing_id)

        for program_id, children in program2actions.items():

            raw_list = parameterize(program_id)
            print(f"\n[RAW_LIST for {program_id}]\n", raw_list)

            # namify
            prism_actions = namify(raw_list)
            print(f"\n[PRISM_LIST for {program_id}]\n", prism_actions)
            break

    #4. fallback from program
    elif deleted_thing_id.startswith("fallback") and deleted_from_parentId.startswith("program"):
        program_id = deleted_from_parentId

        program2actions[program_id].remove(deleted_thing_id)

        for program_id, children in program2actions.items():

            raw_list = parameterize(program_id)
            print(f"\n[RAW_LIST for {program_id}]\n", raw_list)

            # namify
            prism_actions = namify(raw_list)
            print(f"\n[PRISM_LIST for {program_id}]\n", prism_actions)
            break

    #5. skill from fallback
    elif deleted_thing_id.startswith("skill") and deleted_from_parentId.startswith("fallback"):
        fallback2components[deleted_from_parentId].remove(deleted_thing_id)

        for program_id, children in program2actions.items():

            raw_list = parameterize(program_id)
            print(f"\n[RAW_LIST for {program_id}]\n", raw_list)

            # namify
            prism_actions = namify(raw_list)
            print(f"\n[PRISM_LIST for {program_id}]\n", prism_actions)
            break
    
    # THIS WORKS. test #5 (skill removal) and then add skill back in, then #3 (action from skill removal). add action back in.  then test #4 (fallback removal)

    #6. concurrent from program
    elif deleted_thing_id.startswith("concurrent") and deleted_from_parentId.startswith("program"):
        program_id = deleted_from_parentId
        
        program2actions[program_id].remove(deleted_thing_id)

        for program_id, children in program2actions.items():

            raw_list = parameterize(program_id)
            print(f"\n[RAW_LIST for {program_id}]\n", raw_list)

            # namify
            prism_actions = namify(raw_list)
            print(f"\n[PRISM_LIST for {program_id}]\n", prism_actions)
            break

    #7. concurrent from fallback
    elif deleted_thing_id.startswith("concurrent") and deleted_from_parentId.startswith("fallback"):
        fallback2components[deleted_from_parentId].remove(deleted_thing_id)

        for program_id, children in program2actions.items():

            raw_list = parameterize(program_id)
            print(f"\n[RAW_LIST for {program_id}]\n", raw_list)

            # namify
            prism_actions = namify(raw_list)
            print(f"\n[PRISM_LIST for {program_id}]\n", prism_actions)
            break
    
    #8. action from concurrent
    elif starts_with_any(deleted_thing_id, ACTIONS) and deleted_from_parentId.startswith("concurrent"):
        concurrent2actions[deleted_from_parentId].remove(deleted_thing_id)

        for program_id, children in program2actions.items():

            raw_list = parameterize(program_id)
            print(f"\n[RAW_LIST for {program_id}]\n", raw_list)

            # namify
            prism_actions = namify(raw_list)
            print(f"\n[PRISM_LIST for {program_id}]\n", prism_actions)
            break

    # THIS WORKS. test #8, #6 (concurrent removal) and then trigger fallback, test #7. add concurrent again, add actions, delete actions

    #9. action from fallback
    elif starts_with_any(deleted_thing_id, ACTIONS) and deleted_from_parentId.startswith("fallback"):
        fallback2components[deleted_from_parentId].remove(deleted_thing_id)
        
        for program_id, children in program2actions.items():

            raw_list = parameterize(program_id)
            print(f"\n[RAW_LIST for {program_id}]\n", raw_list)

            # namify
            prism_actions = namify(raw_list)
            print(f"\n[PRISM_LIST for {program_id}]\n", prism_actions)
            break

    #10. param out of action
    elif any(deleted_from_parentId.startswith(t) for t in PARAM_ACCEPTING_TYPES):
        action2param[deleted_from_parentId] = ""

        for program_id, children in program2actions.items():

            raw_list = parameterize(program_id)
            print(f"\n[RAW_LIST for {program_id}]\n", raw_list)

            # namify
            prism_actions = namify(raw_list)
            print(f"\n[PRISM_LIST for {program_id}]\n", prism_actions)
            break
    
    #NOW. in sequential move forward - 1 grid + (in fallback) concurrent-say-stop, sequential-grab-object, remove object, add one more action and a parameter

def revise_model_copy(deleted_thing_id, deleted_from_parentId):
    global program2actions, seq2actions, fallback2components, concurrent2actions, action2param

    def remove_actions(actions):
        actions_copy = deepcopy(actions)
        for act in actions_copy:
            action2param.pop(act, None)

    def trigger_param_and_namify():
        for program_id, children in program2actions.items():
            flat_children = [c for c in flatten(children) if starts_with_any(c, ACTIONS)]
            if (
                deleted_thing_id in flat_children
                or deleted_from_parentId in flat_children  # useful for param deletion
            ):
                raw_list = parameterize(program_id)
                print(f"\n[RAW_LIST for {program_id}]\n", raw_list)
                prism_actions = namify(raw_list)
                print(f"\n[PRISM_LIST for {program_id}]\n", prism_actions)
                break
    def remove_shallow(mapping, key, child):
        if child in mapping.get(key, []):
            mapping[key].remove(child)

    # CASE 1: Action removed from a parent
    if starts_with_any(deleted_thing_id, ACTIONS):
        if deleted_from_parentId.startswith("program"):
            program2actions[deleted_from_parentId].remove(deleted_thing_id)
        elif deleted_from_parentId.startswith("skill"):
            remove_shallow(seq2actions, deleted_from_parentId, deleted_thing_id)
        elif deleted_from_parentId.startswith("fallback"):
            remove_shallow(fallback2components, deleted_from_parentId, deleted_thing_id)
        elif deleted_from_parentId.startswith("concurrent"):
            remove_shallow(concurrent2actions, deleted_from_parentId, deleted_thing_id)

        # Only remove param if action is being completely removed
        action2param.pop(deleted_thing_id, None)
        trigger_param_and_namify()

    # CASE 2: Skill deleted
    elif deleted_thing_id.startswith("skill"):
        # Remove skill from program or fallback
        if deleted_from_parentId.startswith("program"):
            program2actions[deleted_from_parentId].remove(deleted_thing_id)
        elif deleted_from_parentId.startswith("fallback"):
            remove_shallow(fallback2components, deleted_from_parentId, deleted_thing_id)

        # We are removing this skill node → clean children
        for a in seq2actions.get(deleted_thing_id, []):
            action2param.pop(a, None)
        seq2actions.pop(deleted_thing_id, None)
        trigger_param_and_namify()

    # CASE 3: Concurrent deleted
    elif deleted_thing_id.startswith("concurrent"):
        if deleted_from_parentId.startswith("program"):
            program2actions[deleted_from_parentId].remove(deleted_thing_id)
        elif deleted_from_parentId.startswith("fallback"):
            remove_shallow(fallback2components, deleted_from_parentId, deleted_thing_id)

        for a in concurrent2actions.get(deleted_thing_id, []):
            action2param.pop(a, None)
        concurrent2actions.pop(deleted_thing_id, None)
        trigger_param_and_namify()

    # CASE 4: Fallback deleted
    elif deleted_thing_id.startswith("fallback") and deleted_from_parentId.startswith("program"):
        program2actions[deleted_from_parentId].remove(deleted_thing_id)

        for child in fallback2components.get(deleted_thing_id, []):
            if starts_with_any(child, ACTIONS):
                action2param.pop(child, None)
            elif child.startswith("skill"):
                for a in seq2actions.get(child, []):
                    action2param.pop(a, None)
                seq2actions.pop(child, None)
            elif child.startswith("concurrent"):
                for a in concurrent2actions.get(child, []):
                    action2param.pop(a, None)
                concurrent2actions.pop(child, None)

        fallback2components.pop(deleted_thing_id, None)
        trigger_param_and_namify()

    # CASE 5: Parameter deleted from action
    elif any(deleted_from_parentId.startswith(t) for t in PARAM_ACCEPTING_TYPES):
        action2param[deleted_from_parentId] = ""  # reset param
        trigger_param_and_namify()

    # Optional: Debug print
    print("program2actions", program2actions)
    print("seq2actions", seq2actions)
    print("fallback2components", fallback2components)
    print("concurrent2actions", concurrent2actions)
    print("action2param", action2param)




    # # CASE 1: action out of program
    # if starts_with_any(deleted_thing_id, ACTIONS) and deleted_from_parentId.startswith("program"):
    #     program_id = deleted_from_parentId

    #     if deleted_thing_id in program2actions.get(program_id, []): # from program2actions
    #         program2actions[program_id].remove(deleted_thing_id)

    #     if deleted_thing_id in action2param: #from action2param
    #         action2param.pop(deleted_thing_id)

    #     for skill_id, action_list in seq2actions.items(): # from seq2actions
    #         if deleted_thing_id in action_list:
    #             action_list.remove(deleted_thing_id)

    #     for fb_id, comp_list in fallback2components.items(): #from fallback2components
    #         if deleted_thing_id in comp_list:
    #             comp_list.remove(deleted_thing_id)

    #     for conc_id, conc_list in concurrent2actions.items(): #from concurrent2actions
    #         if deleted_thing_id in conc_list:
    #             conc_list.remove(deleted_thing_id)

    #     trigger_param_and_namify()

    # # CASE 2: skill out of program
    # elif deleted_thing_id.startswith("skill") and deleted_from_parentId.startswith("program"):
    #     program_id = deleted_from_parentId
    #     cached_actions = deepcopy(seq2actions.get(deleted_thing_id, []))

    #     if deleted_thing_id in program2actions.get(program_id, []): # from program2actions
    #         program2actions[program_id].remove(deleted_thing_id)

    #     remove_actions(cached_actions)

    #     seq2actions.pop(deleted_thing_id) #from seq2sctions

    #     for fb_id, comp_list in fallback2components.items(): #from fallback2components
    #         if deleted_thing_id in comp_list:
    #             comp_list.remove(deleted_thing_id)

    #     trigger_param_and_namify()

    # # CASE 3: action out of skill
    # elif starts_with_any(deleted_thing_id, ACTIONS) and deleted_from_parentId.startswith("skill"):
    #     cached_actions = deepcopy(seq2actions.get(deleted_thing_id, []))

    #     if deleted_thing_id in seq2actions.get(deleted_from_parentId, []): #from seq2actions
    #         seq2actions[deleted_from_parentId].remove(deleted_thing_id)
        
    #     action2param.pop(deleted_thing_id) #from action2param

    #     trigger_param_and_namify()
    
    # # CASE 4: action out of fallback
    # elif starts_with_any(deleted_thing_id, ACTIONS) and deleted_from_parentId.startswith("fallback"):

    #     for fb_id, comp_list in fallback2components.items(): #from fallback2components
    #         if deleted_thing_id in comp_list:
    #             comp_list.remove(deleted_thing_id)
        
    #     action2param.pop(deleted_thing_id) #from action2param

    #     trigger_param_and_namify()

    # # CASE 5: skill out of fallback
    # elif deleted_thing_id.startswith("skill") and deleted_from_parentId.startswith("fallback"):
    #     cached_actions = deepcopy(seq2actions.get(deleted_thing_id, []))

    #     for fb_id, comp_list in fallback2components.items(): #from fallback2components
    #         if deleted_thing_id in comp_list:
    #             comp_list.remove(deleted_thing_id)
        
    #     remove_actions(cached_actions)

    #     seq2actions.pop(deleted_thing_id) #from seq2actions

    #     trigger_param_and_namify()

    # # CASE 6: fallback out of program
    # elif deleted_thing_id.startswith("fallback") and deleted_from_parentId.startswith("program"):
    #     program_id = deleted_from_parentId

    #     if deleted_thing_id in program2actions.get(program_id, []): # from program2actions
    #         program2actions[program_id].remove(deleted_thing_id)
        
    #     children_copy = deepcopy(fallback2components.get(deleted_thing_id, []))

    #     for child in children_copy:  
    #         if starts_with_any(child, ACTIONS):
    #             action2param.pop(child, None)
    #         elif child.startswith("skill"):
    #             remove_actions(seq2actions.get(child, []))
    #             seq2actions.pop(child, None)
    #         elif child.startswith("concurrent"):
    #             remove_actions(concurrent2actions.get(child, []))
    #             concurrent2actions.pop(child, None)
                
    #     fallback2components.pop(deleted_thing_id) #from fallback2components

    #     trigger_param_and_namify()
    
    # # CASE 7: concurrent out of program
    # elif deleted_thing_id.startswith("concurrent") and deleted_from_parentId.startswith("program"):
    #     program_id = deleted_from_parentId

    #     cached_actions = deepcopy(concurrent2actions.get(deleted_thing_id, []))

    #     if deleted_thing_id in program2actions.get(program_id, []): # from program2actions
    #         program2actions[program_id].remove(deleted_thing_id)

    #     remove_actions(cached_actions) 

    #     concurrent2actions.pop(deleted_thing_id) #from concurrent2actions

    #     trigger_param_and_namify()
    
    # # CASE 8: concurrent out of fallback
    # elif deleted_thing_id.startswith("concurrent") and deleted_from_parentId.startswith("fallback"):
    #     cached_actions = deepcopy(concurrent2actions.get(deleted_thing_id, []))

    #     for fb_id, comp_list in fallback2components.items(): #from fallback2components
    #         if deleted_thing_id in comp_list:
    #             comp_list.remove(deleted_thing_id)

    #     remove_actions(cached_actions)

    #     concurrent2actions.pop(deleted_thing_id) #from concurrent2actions

    #     trigger_param_and_namify()

    # # CASE 9: action out of concurrent
    # elif starts_with_any(deleted_thing_id, ACTIONS) and deleted_from_parentId.startswith("concurrent"):

    #     for conc_id, conc_list in concurrent2actions.items(): #from concurrent2actions
    #         if deleted_thing_id in conc_list:
    #             conc_list.remove(deleted_thing_id)
        
    #     action2param.pop(deleted_thing_id) # from action2param

    #     trigger_param_and_namify()

    # # CASE 10; param out of action
    # elif any(deleted_from_parentId.startswith(t) for t in PARAM_ACCEPTING_TYPES): 
    #     action2param[deleted_from_parentId] = ""

    #     program2actions_copy = deepcopy(program2actions)

    #     trigger_param_and_namify()
    

    print("program2actions", program2actions)
    print("seq2actions", seq2actions)
    print("fallback2components ", fallback2components)
    print("concurrent2actions, ", concurrent2actions)
    print("action2param, ", action2param)

    # def contains_actions(entity_id):
    #     if entity_id.startswith("skill"):
    #         return any(starts_with_any(x, ACTIONS) for x in seq2actions.get(entity_id, []))
    #     elif entity_id.startswith("concurrent"):
    #         return any(starts_with_any(x, ACTIONS) for x in concurrent2actions.get(entity_id, []))
    #     elif entity_id.startswith("fallback"):
    #         return any(
    #             starts_with_any(x, ACTIONS) or contains_actions(x)
    #             for x in fallback2components.get(entity_id, [])
    #         )
    #     return starts_with_any(entity_id, ACTIONS)
    
    # def contains_action_in_children(block_id):
    #     print("block_id, does it not hit here, ", block_id)
    #     print("seq2actions at this point, ", seq2actions)
    #     print("concurrent2actions at this point, ", concurrent2actions)
    #     return (
    #         block_id in seq2actions and any(starts_with_any(a, ACTIONS) for a in seq2actions[block_id])
    #     ) or (
    #         block_id in concurrent2actions and any(starts_with_any(a, ACTIONS) for a in concurrent2actions[block_id])
    #     )


    # #TODO: if the containers are deleted then so should this print again with the actions that were previously in the containers all gone
    # for program_id, children in program2actions.items():
    #     flat_children = [c for c in flatten(children) if starts_with_any(c, ACTIONS)]

    #     if (
    #         deleted_thing_id in flat_children
    #         or contains_actions(deleted_thing_id)
    #         or contains_action_in_children(deleted_thing_id) 
    #         or starts_with_any(deleted_from_parentId, ACTIONS)
    #     ):
    #         raw_list = parameterize(program_id)
    #         print(f"\n[RAW_LIST for {program_id}]\n", raw_list)

    #         prism_actions = namify(raw_list)
    #         print(f"\n[PRISM_LIST for {program_id}]\n", prism_actions)
    #         break

    # for program_id, children in program2actions.items():

    #     flat_children = [c for c in flatten(program2actions[program_id]) if starts_with_any(c, ACTIONS)]

    #     #print("this is flat children, ", flat_children)

    #     # fire parameterization when only action or parameter is added
    #     if deleted_thing_id in flat_children or starts_with_any(deleted_from_parentId, ACTIONS):
    #         raw_list = parameterize(program_id)
    #         print(f"\n[RAW_LIST for {program_id}]\n", raw_list)

    #         # namify
    #         prism_actions = namify(raw_list)
    #         print(f"\n[PRISM_LIST for {program_id}]\n", prism_actions)
    #         break


def build_model(true_src_id, src_name, dst_id, dst_idx_to_mother):
    global program2actions, seq2actions, fallback2components, concurrent2actions, action2param

    # CASE 1: action → program
    if starts_with_any(true_src_id, ACTIONS) and dst_id.startswith("program"):
        program_id = dst_id
        program2actions.setdefault(program_id, [])
        if true_src_id not in program2actions[program_id]:
            program2actions[program_id].insert(dst_idx_to_mother, true_src_id)

        action2param.setdefault(true_src_id, "")

    # CASE 2: skill → program
    elif true_src_id.startswith("skill") and dst_id.startswith("program"):
        program_id = dst_id
        program2actions.setdefault(program_id, [])
        if true_src_id not in program2actions[program_id]:
            program2actions[program_id].insert(dst_idx_to_mother, true_src_id)
            seq2actions[true_src_id] = []  # initialize empty skill action list

    # CASE 3: action → skill
    elif starts_with_any(true_src_id, ACTIONS) and dst_id.startswith("skill"):
        skill_id = dst_id
        seq2actions.setdefault(skill_id, [])
        if true_src_id not in seq2actions[skill_id]:
            seq2actions[skill_id].insert(dst_idx_to_mother, true_src_id)

        action2param.setdefault(true_src_id, "")

    # CASE 4: action → fallback
    elif starts_with_any(true_src_id, ACTIONS) and dst_id.startswith("fallback"):
        fallback_id = dst_id
        fallback2components.setdefault(fallback_id, [])
        if true_src_id not in fallback2components[fallback_id]:
            fallback2components[fallback_id].insert(dst_idx_to_mother, true_src_id)

        action2param.setdefault(true_src_id, "")

    # CASE 5: skill → fallback
    elif true_src_id.startswith("skill") and dst_id.startswith("fallback"):
        fallback_id = dst_id
        fallback2components.setdefault(fallback_id, [])
        if true_src_id not in fallback2components[fallback_id]:
            fallback2components[fallback_id].insert(dst_idx_to_mother, true_src_id)

    # CASE 6: fallback → program
    elif true_src_id.startswith("fallback") and dst_id.startswith("program"):
        program_id = dst_id
        program2actions.setdefault(program_id, [])
        
        if true_src_id not in program2actions[program_id]:
            program2actions[program_id].insert(dst_idx_to_mother, true_src_id)
        
        fallback2components.setdefault(true_src_id, [])  # init if not yet

    # CASE 7: concurrent → program
    elif true_src_id.startswith("concurrent") and dst_id.startswith("program"):
        program_id = dst_id
        program2actions.setdefault(program_id, [])
        if true_src_id not in program2actions[program_id]:
            program2actions[program_id].insert(dst_idx_to_mother, true_src_id)

    # CASE 8: concurrent → fallback
    elif true_src_id.startswith("concurrent") and dst_id.startswith("fallback"):
        fallback_id = dst_id
        fallback2components.setdefault(fallback_id, [])
        if true_src_id not in fallback2components[fallback_id]:
            fallback2components[fallback_id].insert(dst_idx_to_mother, true_src_id)

    # CASE 9: action → concurrent
    elif starts_with_any(true_src_id, ACTIONS) and dst_id.startswith("concurrent"):
        concurrent_id = dst_id
        concurrent2actions.setdefault(concurrent_id, [])
        if true_src_id not in concurrent2actions[concurrent_id]:
            concurrent2actions[concurrent_id].insert(dst_idx_to_mother, true_src_id)

        action2param.setdefault(true_src_id, "")
    
    # CASE 10: param -> action
    elif any(dst_id.startswith(t) for t in PARAM_ACCEPTING_TYPES):
        action_id = dst_id

        action2param[action_id] = f"{src_name}+{true_src_id}"

    print("program2actions", program2actions)
    print("seq2actions", seq2actions)
    print("fallback2components ", fallback2components)
    print("concurrent2actions, ", concurrent2actions)
    print("action2param, ", action2param)

    for program_id, children in program2actions.items():

        flat_children = [c for c in flatten(program2actions[program_id]) if starts_with_any(c, ACTIONS)]

        #print("this is flat children, ", flat_children)

        # fire parameterization when only action or parameter is added
        if true_src_id in flat_children or starts_with_any(dst_id, ACTIONS):
            raw_list = parameterize(program_id)
            print(f"\n[RAW_LIST for {program_id}]\n", raw_list)

            # namify
            prism_actions = namify(raw_list)
            print(f"\n[PRISM_LIST for {program_id}]\n", prism_actions)
            break
            
        
        

def flatten(structure):
    result = []

    def _flatten(item):
        if item.startswith("skill") and item in seq2actions:
            for child in seq2actions[item]:
                _flatten(child)
        elif item.startswith("fallback") and item in fallback2components:
            for child in fallback2components[item]:
                _flatten(child)
        elif item.startswith("concurrent") and item in concurrent2actions:
            for child in concurrent2actions[item]:
                _flatten(child)
        elif starts_with_any(item, ACTIONS):
            result.append(item)
        else:
            pass  # ignore unknown types like skills themselves

    if isinstance(structure, list):
        for entry in structure:
            _flatten(entry)
    else:
        _flatten(structure)

    return result


#ACTIONS = {"toLocationType", "moveForwardType", "rotateType", "grabType", "putAsideType", "handObjToType", "sayType", "stopStretchType", "saveLogStretchType"}
##########
# Main function - 1
# def build_model(true_src_id, src_name, dst_id, dst_idx_to_mother, lastProgramData):
#     global program2actions, seq2actions

#     # for any "action type" to anywhere
#     if any(true_src_id.startswith(t) for t in ACTIONS):
#         # 1) action -> program
#         if dst_id.startswith("program"):
#             program_id = dst_id

#             program2actions.setdefault(program_id, [])

#             if true_src_id not in program2actions[program_id]:
#                 program2actions[program_id].insert(dst_idx_to_mother, true_src_id)
            
#         # 2) action -> skill
#         elif dst_id.startswith("skill"):
#             seq2actions[dst_id].insert(dst_idx_to_mother, true_src_id)

#             print("what is program2actions, ", program2actions)

#             def flatten(lst):
#                 flat = []
#                 for item in lst:
#                     if isinstance(item, list):
#                         flat.extend(flatten(item))
#                     else:
#                         flat.append(item)
#                 return flat

#             # program_id = next(
#             #     (pid for pid, alist in program2actions.items()
#             #     if dst_id in program2actions[pid]),
#             #     None
#             # )

#             print(flatten(program2actions.values()))

#             program_id = None
#             for pid in program2actions:
#                 the_value_of_the_pid = program2actions[pid]
#                 flattened_values = flatten(the_value_of_the_pid)
#                 if true_src_id in flattened_values:
#                     program_id = pid
#                     break
#                 # print("flattened values, dst_id ", flattened_values, dst_id)
#                 # # program_id should be that pid if true_src_id is in flattened_values?
#                 # program_id = pid

#             # program_id = next(
#             #     (

#             #         pid for pid, alist in program2actions.items()
#             #         if dst_id in list(flatten(alist))
#             #     ),
#             #     None
#             # )

#             #print("what is program_id, ", program_id)
#             #seq2actions[dst_id].insert(dst_idx_to_mother, true_src_id)
            
#             #TODO: check skill's position in program
#             #print("programTypeData in this snapshot, ", programTypeData)
            
#             # for p in lastProgramData.values():
#             #     print(p["id"], program_id)
#             #print(lastProgramData.values())
#             program_dict = next(p for p in lastProgramData.values() if p["id"] == program_id)

#             children = program_dict["properties"]["children"]      # the list you showed
#             skill_idx_in_program = children.index(dst_id)  
#             # #print("this must be the children of that program", lastProgramData[program_id]["properties"]["children"])
#             # #skill_idx_in_program = id matching that to program_id across tuples in programTypeData and in that tuple 
#             #program2actions[program_id].insert(skill_idx_in_program, seq2actions[dst_id])
#             #program2actions[program_id][skill_idx_in_program] = seq2actions[dst_id]
#             print("now this is program2actions, ", program2actions)
            

#     # for skill into program
#     elif true_src_id.startswith("skill") and dst_id.startswith("program"):
#         # src is skill
#         # dst is program
#         program_id = dst_id
#         if true_src_id not in program2actions[program_id]:
#             print("what does program2actions[program_id] look like, ", program2actions[program_id])
#             program2actions[program_id].insert(dst_idx_to_mother, true_src_id) # {"programA": ["actionA", "skillC"]}
#             print("after insertion, ", program2actions)
#             seq2actions[true_src_id] = [] #{"skillC": []}

        
            

        


# Main function 3
def handle_battery(level, value):
    global battery20Warning, battery5Warning

    value = bool(value)

    if level == 20:
        battery20Warning = value
    elif level == 5:
        battery5Warning = value

 
@app.route("/receive_data", methods=["POST"])
def receive_data():
    global last_program_data # TODO: pretty sure this need not be a global variable
    global childrenIdList # TODO: pretty sure this need not be a global variable
    global programDataIdList

    data = request.get_json()
    op = data.get("op", "add")

    # Get different json elements depending on the op
    if op == "add":
        print("new thing added!")
        last_program_data = data.get("programData")
        sourceInfo  = data.get("sourceInfo")
        destInfo    = data.get("destInfo")
        print("last_program_data, sourceInfo, and destInfo read due to adding things")
        #print("printing sourceInfo for context, ", sourceInfo)

        if last_program_data:
            programTypeData = [value for (key,value) in last_program_data.items() if key.startswith("program")]
            childrenIdList = programTypeData[0]["properties"]["children"]

            #program_id   = programTypeData[0]["id"]  #TODO: fix
            # skill_ids    = programTypeData[0]["properties"]["children"]
            # lst = program2cluster[program_id]
            # for sid in skill_ids:
            #     if sid not in lst:
            #         lst.append(sid)

        #     program_id = next((k for k in last_program_data if k.startswith("program")), None)
        
        # if program_id and program_id not in program2cluster:
        #     # (first time we see the program → prime the map)
        #     clusters = last_program_data[program_id]["properties"]["children"]
        #     program2cluster[program_id] = clusters[:]

        src_id = sourceInfo["data"]["id"] 
        if src_id[:3] == "new":
            true_src_id = src_id
            programDataIdList.add(true_src_id)

        else:
            currentProgramDataIdList = {id for id in last_program_data if src_id in id}
            filteredProgramDataIdList = {x for x in programDataIdList if src_id in x}
            #print("filtered ", filteredProgramDataIdList) # this shouldn't be empty - this calls whatever it was there in the template id
            true_src_id_set = currentProgramDataIdList - filteredProgramDataIdList

            programDataIdList |= true_src_id_set

            true_src_id = true_src_id_set.pop()
            #print(true_src_id) 

        src_name = sourceInfo["data"]["name"]        # e.g.  "Kitchen"
        dst_id = destInfo["parentId"] 

        dst_idx_to_mother = destInfo.get("idx", 0) # this is important because actions can switch places

        #print("what is programTypeData, ", programTypeData)

        #ltl_results = build_model(true_src_id, src_name, dst_id, dst_idx_to_mother)
        build_model(true_src_id, src_name, dst_id, dst_idx_to_mother)



        #return jsonify({"status": "added", "ltl_results": ltl_results}), 200
        #return jsonify({"status": "added", **ltl_results}), 200
        return jsonify({"status": "added"}), 200

    
    elif op == "delete":
        print("thing deleted!")  
        deleted_thing = data.get("data")
        deleted_from_parentId = data.get("parentId")
        #print("printing data 'the thing that got deleted', ", deleted_thing)
        #print("printing deleted_from_parentId for context - rely on this? ", deleted_from_parentId)

        deleted_thing_id = deleted_thing["id"]
        print("what is deleted_thing_id, ", deleted_thing_id)
        ltl_results = revise_model(deleted_thing_id, deleted_from_parentId)
        
        #return jsonify({"status": "deleted", "ltl_results": ltl_results}), 200
        #return jsonify({"status": "deleted", **ltl_results}), 200
        return jsonify({"status": "deleted"}), 200


    elif op == "battery":
        level = data.get("level")
        value = data.get("value")
        print("level and value changed, ", level, value)
        handle_battery(level, value)

        return jsonify({"status": "battery"}), 200


if __name__ == "__main__":
    # app.run(port=5000) <-uncomment this when you are only using Flask-React
    app.run(host="0.0.0.0", port=5000, debug=True)

