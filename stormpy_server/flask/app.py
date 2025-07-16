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


program2actions = defaultdict(list)
seq2actions = defaultdict(list)
fallback2components = defaultdict(list)
concurrent2actions = defaultdict(list)
fallbackSet2fallback = defaultdict(list)
action2param = defaultdict(list)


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
    "toLocationType": "Go",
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
VERBS = set(name.split()[0].lower() for name in ID2NAME.values())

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
    "battery_charging_station": "BATTERY_CHARGING_STATION",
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

def split_concurrent_action(action: str) -> list[str]:
        toks = action.split("_")
        sub_actions = []
        i = 0

        while i < len(toks):
            if toks[i] in VERBS:
                start = i
                i += 1
                if i < len(toks) and toks[i] == "to":
                    i += 1
                while i < len(toks) and toks[i] not in VERBS:
                    i += 1
                sub_actions.append("_".join(toks[start:i]))
            else:
                i += 1

        return sub_actions


def transition_concur(action, pc):
    guard   = f"pc={pc}"
    updates = [f"(pc'={pc+1})"]
    
    split_actions = split_concurrent_action(action)
    print("split_actions, ", split_actions)

    # only concurrent action pair that denotes context-aware battery charging
    has_broadcast = any("broadcast" in a for a in split_actions)
    has_go_charger = any("go_to_battery_charging_station" in a for a in split_actions)

    if has_go_charger:
        if has_broadcast:
            updates += ["(battery20Warning'=false)"]
        else:
            updates += ["(battery20Warning'=true)"]

    for split_action in split_actions:
        print("action, ", action)

        # can hit multiple if conditions
        if "grab" in split_action:
            const = _const_for(split_action)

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
                        

        if "put" in split_action:        
            const = _const_for(split_action)

            #guard   += f" & held = {const}"
            updates += ["(held'=NONE)"]
            if const == "NONE":
                updates += ["(lastAction'=ACT_NONE)"]
            else:
                updates += [f"(lastAction'=ACT_MOVE_{const})"]

        if "hand" in split_action:
            const = _const_for(split_action)

            #guard   += f" & held = {const}"
            updates += ["(held'=NONE)"] 
            if const == "NONE":
                updates += ["(lastAction'=ACT_NONE)"]
            else:
                updates += [f"(lastAction'=ACT_HAND_{const})"]
        
        if "move" in split_action:
            const = _const_for(split_action)
        
        if "go" in split_action:
            const = _const_for(split_action)

            if const == "NONE":
                updates += ["(lastAction'=ACT_NONE)"]
            else:
                updates += [f"(lastAction'=ACT_GO_{const})"]
                

        if "say" in split_action:
            const = _const_for(split_action)

            if const == "NONE":
                updates += ["(lastSay'=SAY_NONE)"]
            else:
                updates += [f"(lastSay'=SAY_{const})"]
    return f"[{action}] {guard} -> {' & '.join(updates)};"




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
    elif "" in action:
        return
    else:
        raise ValueError(f"Unknown verb in action '{action}'")

    return f"[{action}] {guard} -> {' & '.join(updates)};"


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


def write_prism_for_program(prism_actions, program_id, out_folder, file_ts, battery20_flips, battery5_flips):

    transitions = []           # lines to append
    pc = 0

    hd_ft_folder = Path.cwd() / "grab-model-checking"
    header = (hd_ft_folder / HEADER_PATH).read_text()
    footer = (hd_ft_folder / FOOTER_PATH ).read_text()

    battery_globals = [
        f"global battery20Warning: bool init false;",
        f"global battery5Warning : bool init false;",
        ""
    ]

    for i, prism_action in enumerate(prism_actions):

        battery20_flip = battery20_flips[i]
        battery5_flip = battery5_flips[i]

        parts = prism_action.split("_")
        # Filter only those parts that map to PARAM_ACCEPTING_TYPES via ID2NAME
        matching_types = [
            part for part in parts 
            if any(part in ID2NAME[typ].lower().replace(" ", "_") for typ in PARAM_ACCEPTING_TYPES)
        ]

        if len(matching_types) >= 4:
            print("concurrent")
            print("prism_action, matching_types, ", prism_action, matching_types)
            #transitions.append(transition_concur(prism_action, pc)) 
            base = transition_concur(prism_action, pc)
        else:
            print("single")
            print("prism_action, matching_types, ", prism_action, matching_types)
            #transitions.append(transition_seq(pc, prism_action))
            base = transition_seq(pc, prism_action)

        if base:
            print("base, prism_action, ",base, prism_action)
            guard, updates = base.split("->")
            update_parts = updates.strip().rstrip(";").split(" & ")

            if "go_battery_charging_station" in prism_action and "broadcast" not in prism_action:
                update_parts.append("(battery20Warning'=true)")
            elif battery20_flip is True:
                update_parts.append("(battery20Warning'=true)")
            elif battery20_flip is False:
                update_parts.append("(battery20Warning'=false)")

            if battery5_flip is True:
                update_parts.append("(battery5Warning'=true)")
            elif battery5_flip is False:
                update_parts.append("(battery5Warning'=false)")


            new_transition = f"{guard}-> {' & '.join(update_parts)};"
            transitions.append(new_transition)
            pc += 1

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

    # # one PRISM file per EDIT, not per cluster
    outfile = out_folder / f"{file_ts}_{program_id}.prism"
    outfile.write_text(prism_text)
    return outfile

def model_check_program(prism_actions, program_id, battery20_flips, battery5_flips):
    global battery20Warning, battery5Warning, chargePending

    ts_folder = Path.cwd() / "grab-model-checking" / "prisms"
    ts_folder.mkdir(exist_ok=True)

    file_ts = datetime.now(CHI).strftime("%m%d%H%M%S")
    outfile = write_prism_for_program(
        prism_actions, program_id, ts_folder, file_ts,
        battery20_flips, battery5_flips)

    ltl_file = Path.cwd() / "grab-model-checking" / "ltls.txt"
    ltl_lines = [
        f for f in ltl_file.read_text().splitlines()
    ]
    print("ltl_lines, ",ltl_lines)

    violations = []
    prism = stormpy.parse_prism_program(str(outfile))
    model = stormpy.build_model(prism)

    active_labels = set()
    for state in model.states:
        active_labels.update(model.labeling.get_labels_of_state(state))

    print("active_labels, ", active_labels)
    #print("battery20Warning, ", battery20Warning)


    formulas = set()

    keyword_set = set()

    for label in prism_actions:
        if isinstance(label, list):  # for concurrent groups
            keyword_set.update(label)
        else:
            keyword_set.add(label)


    keyword_set = {kw.lower() for kw in keyword_set if kw}


    for f in ltl_lines:
        if "battery5Warning" in f:
            if "battery5Warning" in active_labels:
                formulas.add(f)
        elif "battery20Warning" in f:
            if "battery20Warning" in active_labels:
                formulas.add(f)
        # else:
        #     # Default keyword matching for non-contextual properties
        #     if sum(1 for kw in keyword_set if kw in f) >= 2:
        #         formulas.append(f)
        else:
            # for f in ltl_lines:
            #     quoted_tokens = set(re.findall(r'"([^"]+)"', f.lower()))
            #     print("FORMULA:", f)
            #     print("QUOTED TOKENS:", quoted_tokens)
            #     print("KEYWORD SET:", keyword_set)
            #     if keyword_set & quoted_tokens:
            #         print("MATCHED")
            #         formulas.append(f)
            #     else:
            #         print("NOT MATCHED")

            for kw in keyword_set:
                for f in ltl_lines:
                    if kw in f:
                        formulas.add(f)

    print("keyword_set, ", keyword_set)
    print("formulas, ", formulas)
            

    for f in formulas:
        ok = stormpy.model_checking(model,
                                    stormpy.parse_properties(f, prism)[0]).at(0)
        
        print("f, ok, ", f, ok)
        if not ok:
            violations.append(f)



    clean = not violations
    if clean and chargePending:
        battery20Warning = battery5Warning = chargePending = False

    clean = not violations

    # Explanation (per formula, with context-aware trace if applicable)
    if clean:
        return {
            "violations": [],
            "clean": True,
            "charge_pending": chargePending
        }
    else:
        explained_violations = []
        for f in violations:

            action_sequence_str = str(prism_actions)

            explanation = explain_ltl(action_sequence_str, f)
            explained_violations.append(explanation)

        return {
            "violations": explained_violations,
            "clean": False,
            "charge_pending": chargePending
        }
        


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

    """
    raw_list = []

    battery20Warning_flips = []; battery5Warning_flips = []

    battery20Warning_active = False; battery5Warning_active = False

    battery = 100

    def battery_flip_for(action_str):
        nonlocal battery, battery20Warning_active, battery5Warning_active

        lowered = action_str.lower()

        flipped20 = None
        flipped5 = None

        if ("1 grid" in lowered) or ("go" in lowered and not "charge" in lowered):
            battery -= 80
            if battery <= 20 and not battery20Warning_active:
                battery20Warning_active = True
                flipped20 = True

            if battery <= 5 and not battery5Warning_active:
                battery5Warning_active = True
                flipped5 = True
            
        if "battery charging station" in lowered or "ask_for_charger" in lowered: # TODO: should fix this snake case
            battery20Warning_active = False
            battery5Warning_active = False
            flipped20 = False
            flipped5 = False
        return flipped20, flipped5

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
                result.append(resolve_concurrent(c))  # group
            else:
                result.append(resolve_action(c))
        return result

    def resolve_fallback_set(fallback_set_id):
        """Given a fallbackSetType, return flattened list of fallbackType actions"""
        result = []
        for fallback_id in fallbackSet2fallback.get(fallback_set_id, []):
            result.extend(resolve_fallback(fallback_id))
        return result

    def resolve_concurrent(cid):
        """Return one list of param-augmented actions for concurrent block."""
        actions = [resolve_action(aid) for aid in concurrent2actions.get(cid, [])]
        return actions

    for top in program2actions.get(program_id, []):
        if top.startswith("skill"):
            for act in resolve_skill(top):
                raw_list.append(act)
                battery20_flip, battery5_flip = battery_flip_for(act)
                battery20Warning_flips.append(battery20_flip); battery5Warning_flips.append(battery5_flip)

        elif top.startswith("fallbackType"):
            for act in resolve_fallback(top):
                if isinstance(act, list):  # concurrent group
                    raw_list.append(act)
                    battery20Warning_flips.append(None); battery5Warning_flips.append(None)
                else:
                    raw_list.append(act)
                    battery20_flip, battery5_flip = battery_flip_for(act)
                    battery20Warning_flips.append(battery20_flip); battery5Warning_flips.append(battery5_flip)

        elif top.startswith("fallbackSetType"):
            for act in resolve_fallback_set(top):
                if isinstance(act, list):
                    raw_list.append(act)
                    battery20Warning_flips.append(None); battery5Warning_flips.append(None)
                else:
                    raw_list.append(act)
                    battery20_flip, battery5_flip = battery_flip_for(act)
                    battery20Warning_flips.append(battery20_flip); battery5Warning_flips.append(battery5_flip)

        elif top.startswith("concurrent"):
            acts = resolve_concurrent(top)
            raw_list.append(acts)
            battery20Warning_flips.append(None); battery5Warning_flips.append(None)

        else:  # direct action
            act = resolve_action(top)
            raw_list.append(act)
            battery20_flip, battery5_flip = battery_flip_for(act)
            battery20Warning_flips.append(battery20_flip); battery5Warning_flips.append(battery5_flip)

    return raw_list, battery20Warning_flips, battery5Warning_flips

def revise_model(deleted_thing_id, deleted_from_parentId, programData):
    global program2actions, seq2actions, fallback2components, fallbackSet2fallback, concurrent2actions, action2param

    ui_fallback_set_update = None

    fallbackSet2fallback.clear()
    for obj_id, obj in programData.items():
        if obj.get("type", "").startswith("fallbackSetType"):
            fallbackSet2fallback[obj_id] = []
            for child_id in obj.get("properties", {}).get("children", []):
                if child_id in programData and programData[child_id]["type"].startswith("fallbackType"):
                    fallbackSet2fallback[obj_id].append(child_id)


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

            print("program2actions", program2actions)
            print("----------")
            print("seq2actions", seq2actions)
            print("----------")
            print("fallbackSet2fallback", fallbackSet2fallback) #fallbackSet to fallbacks
            print("----------")
            print("fallback2components ", fallback2components) #fallback to other things
            print("----------")
            print("concurrent2actions, ", concurrent2actions)
            print("----------")
            print("action2param, ", action2param)
            print("----------")

            # Model check
            return model_check_program(prism_actions, program_id)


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

            print("program2actions", program2actions)
            print("----------")
            print("seq2actions", seq2actions)
            print("----------")
            print("fallbackSet2fallback", fallbackSet2fallback) #fallbackSet to fallbacks
            print("----------")
            print("fallback2components ", fallback2components) #fallback to other things
            print("----------")
            print("concurrent2actions, ", concurrent2actions)
            print("----------")
            print("action2param, ", action2param)
            print("----------")

            # Model check
            return model_check_program(prism_actions, program_id)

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

            print("program2actions", program2actions)
            print("----------")
            print("seq2actions", seq2actions)
            print("----------")
            print("fallbackSet2fallback", fallbackSet2fallback) #fallbackSet to fallbacks
            print("----------")
            print("fallback2components ", fallback2components) #fallback to other things
            print("----------")
            print("concurrent2actions, ", concurrent2actions)
            print("----------")
            print("action2param, ", action2param)
            print("----------")

            # Model check
            return model_check_program(prism_actions, program_id)

    #4. fallbackSetType from program
    elif deleted_thing_id.startswith("fallbackSetType") and deleted_from_parentId.startswith("program"):
        program_id = deleted_from_parentId

        program2actions[program_id].remove(deleted_thing_id)

        for program_id, children in program2actions.items():

            raw_list = parameterize(program_id)
            print(f"\n[RAW_LIST for {program_id}]\n", raw_list)

            # namify
            prism_actions = namify(raw_list)
            print(f"\n[PRISM_LIST for {program_id}]\n", prism_actions)

            print("program2actions", program2actions)
            print("----------")
            print("seq2actions", seq2actions)
            print("----------")
            print("fallbackSet2fallback", fallbackSet2fallback) #fallbackSet to fallbacks
            print("----------")
            print("fallback2components ", fallback2components) #fallback to other things
            print("----------")
            print("concurrent2actions, ", concurrent2actions)
            print("----------")
            print("action2param, ", action2param)
            print("----------")

            # Model check
            return model_check_program(prism_actions, program_id)

    #5. fallbackType from fallbackSetType
    elif deleted_thing_id.startswith("fallbackType") and deleted_from_parentId.startswith("fallbackSetType"):
        fallbackSet2fallback[deleted_from_parentId].remove(deleted_thing_id)

        ui_fallback_set_update = {
        "fallbackSetId": deleted_from_parentId,
        "fallbacks": fallbackSet2fallback[deleted_thing_id],
        "fallbackNames": {
            fid: programData.get(fid, {}).get("name", "")
            for fid in fallbackSet2fallback[deleted_from_parentId]
            }
        }
        
        for program_id, children in program2actions.items():

            raw_list = parameterize(program_id)
            print(f"\n[RAW_LIST for {program_id}]\n", raw_list)

            # namify
            prism_actions = namify(raw_list)
            print(f"\n[PRISM_LIST for {program_id}]\n", prism_actions)

            print("program2actions", program2actions)
            print("----------")
            print("seq2actions", seq2actions)
            print("----------")
            print("fallbackSet2fallback", fallbackSet2fallback) #fallbackSet to fallbacks
            print("----------")
            print("fallback2components ", fallback2components) #fallback to other things
            print("----------")
            print("concurrent2actions, ", concurrent2actions)
            print("----------")
            print("action2param, ", action2param)
            print("----------")

            # Model check
            results = model_check_program(prism_actions, program_id)
            if ui_fallback_set_update:
                results.update(ui_fallback_set_update)
            return results

    #5. skill from fallbackType
    elif deleted_thing_id.startswith("skill") and deleted_from_parentId.startswith("fallbackType"):
        fallback2components[deleted_from_parentId].remove(deleted_thing_id)

        for program_id, children in program2actions.items():

            raw_list = parameterize(program_id)
            print(f"\n[RAW_LIST for {program_id}]\n", raw_list)

            # namify
            prism_actions = namify(raw_list)
            print(f"\n[PRISM_LIST for {program_id}]\n", prism_actions)

            print("program2actions", program2actions)
            print("----------")
            print("seq2actions", seq2actions)
            print("----------")
            print("fallbackSet2fallback", fallbackSet2fallback) #fallbackSet to fallbacks
            print("----------")
            print("fallback2components ", fallback2components) #fallback to other things
            print("----------")
            print("concurrent2actions, ", concurrent2actions)
            print("----------")
            print("action2param, ", action2param)
            print("----------")

            # Model check
            return model_check_program(prism_actions, program_id)
    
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

            print("program2actions", program2actions)
            print("----------")
            print("seq2actions", seq2actions)
            print("----------")
            print("fallbackSet2fallback", fallbackSet2fallback) #fallbackSet to fallbacks
            print("----------")
            print("fallback2components ", fallback2components) #fallback to other things
            print("----------")
            print("concurrent2actions, ", concurrent2actions)
            print("----------")
            print("action2param, ", action2param)
            print("----------")

            # Model check
            return model_check_program(prism_actions, program_id)

    #7. concurrent from fallbackType
    elif deleted_thing_id.startswith("concurrent") and deleted_from_parentId.startswith("fallbackType"):
        fallback2components[deleted_from_parentId].remove(deleted_thing_id)

        for program_id, children in program2actions.items():

            raw_list = parameterize(program_id)
            print(f"\n[RAW_LIST for {program_id}]\n", raw_list)

            # namify
            prism_actions = namify(raw_list)
            print(f"\n[PRISM_LIST for {program_id}]\n", prism_actions)

            print("program2actions", program2actions)
            print("----------")
            print("seq2actions", seq2actions)
            print("----------")
            print("fallbackSet2fallback", fallbackSet2fallback) #fallbackSet to fallbacks
            print("----------")
            print("fallback2components ", fallback2components) #fallback to other things
            print("----------")
            print("concurrent2actions, ", concurrent2actions)
            print("----------")
            print("action2param, ", action2param)
            print("----------")

            # Model check
            return model_check_program(prism_actions, program_id)
    
    #8. action from concurrent
    elif starts_with_any(deleted_thing_id, ACTIONS) and deleted_from_parentId.startswith("concurrent"):
        concurrent2actions[deleted_from_parentId].remove(deleted_thing_id)

        for program_id, children in program2actions.items():

            raw_list = parameterize(program_id)
            print(f"\n[RAW_LIST for {program_id}]\n", raw_list)

            # namify
            prism_actions = namify(raw_list)
            print(f"\n[PRISM_LIST for {program_id}]\n", prism_actions)

            print("program2actions", program2actions)
            print("----------")
            print("seq2actions", seq2actions)
            print("----------")
            print("fallbackSet2fallback", fallbackSet2fallback) #fallbackSet to fallbacks
            print("----------")
            print("fallback2components ", fallback2components) #fallback to other things
            print("----------")
            print("concurrent2actions, ", concurrent2actions)
            print("----------")
            print("action2param, ", action2param)
            print("----------")

            # Model check
            return model_check_program(prism_actions, program_id)

    # THIS WORKS. test #8, #6 (concurrent removal) and then trigger fallback, test #7. add concurrent again, add actions, delete actions

    #9. action from fallbackType
    elif starts_with_any(deleted_thing_id, ACTIONS) and deleted_from_parentId.startswith("fallbackType"):
        fallback2components[deleted_from_parentId].remove(deleted_thing_id)
        
        for program_id, children in program2actions.items():

            raw_list = parameterize(program_id)
            print(f"\n[RAW_LIST for {program_id}]\n", raw_list)

            # namify
            prism_actions = namify(raw_list)
            print(f"\n[PRISM_LIST for {program_id}]\n", prism_actions)

            print("program2actions", program2actions)
            print("----------")
            print("seq2actions", seq2actions)
            print("----------")
            print("fallbackSet2fallback", fallbackSet2fallback) #fallbackSet to fallbacks
            print("----------")
            print("fallback2components ", fallback2components) #fallback to other things
            print("----------")
            print("concurrent2actions, ", concurrent2actions)
            print("----------")
            print("action2param, ", action2param)
            print("----------")

            # Model check
            return model_check_program(prism_actions, program_id)

    #10. param out of action
    elif any(deleted_from_parentId.startswith(t) for t in PARAM_ACCEPTING_TYPES):
        action2param[deleted_from_parentId] = ""

        for program_id, children in program2actions.items():

            raw_list = parameterize(program_id)
            print(f"\n[RAW_LIST for {program_id}]\n", raw_list)

            # namify
            prism_actions = namify(raw_list)
            print(f"\n[PRISM_LIST for {program_id}]\n", prism_actions)

            print("program2actions", program2actions)
            print("----------")
            print("seq2actions", seq2actions)
            print("----------")
            print("fallbackSet2fallback", fallbackSet2fallback) #fallbackSet to fallbacks
            print("----------")
            print("fallback2components ", fallback2components) #fallback to other things
            print("----------")
            print("concurrent2actions, ", concurrent2actions)
            print("----------")
            print("action2param, ", action2param)
            print("----------")

            # Model check
            return model_check_program(prism_actions, program_id)


    #NOW. in sequential move forward - 1 grid + (in fallback) concurrent-say-stop, sequential-grab-object, remove object, add one more action and a parameter
    return {
    "violations": [],
    "clean": True,
    "charge_pending": False,
    "fallbackSetId": "",
    "fallbacks": [],
    "fallbackNames": dict(),
    }

def build_model(true_src_id, src_name, dst_id, dst_idx_to_mother, programData):
    global program2actions, seq2actions, fallback2components, fallbackSet2fallback, concurrent2actions, action2param

    ui_fallback_set_update = None

    model_check_needed = False

    fallbackSet2fallback.clear()
    for obj_id, obj in programData.items():
        if obj.get("type", "").startswith("fallbackSetType"):
            fallbackSet2fallback[obj_id] = []
            for child_id in obj.get("properties", {}).get("children", []):
                if child_id in programData and programData[child_id]["type"].startswith("fallbackType"):
                    fallbackSet2fallback[obj_id].append(child_id)

    # CASE 1: action → program
    if starts_with_any(true_src_id, ACTIONS) and dst_id.startswith("program"):
        program_id = dst_id
        program2actions.setdefault(program_id, [])

        if true_src_id in program2actions[program_id]:
            program2actions[program_id].remove(true_src_id)
        program2actions[program_id].insert(dst_idx_to_mother, true_src_id)

        action2param.setdefault(true_src_id, "")

        model_check_needed = True

    # CASE 2: skill → program
    elif true_src_id.startswith("skill") and dst_id.startswith("program"):
        program_id = dst_id
        program2actions.setdefault(program_id, [])

        if true_src_id in program2actions[program_id]:
            program2actions[program_id].remove(true_src_id)
        else:
            seq2actions[true_src_id] = []

        program2actions[program_id].insert(dst_idx_to_mother, true_src_id)

    # CASE 3: action → skill
    elif starts_with_any(true_src_id, ACTIONS) and dst_id.startswith("skill"):
        skill_id = dst_id
        seq2actions.setdefault(skill_id, [])

        if true_src_id in seq2actions[skill_id]:
            seq2actions[skill_id].remove(true_src_id)

        seq2actions[skill_id].insert(dst_idx_to_mother, true_src_id)

        action2param.setdefault(true_src_id, "")

        model_check_needed = True

    # CASE 4: action → fallbackType
    elif starts_with_any(true_src_id, ACTIONS) and dst_id.startswith("fallbackType"):
        fallback_id = dst_id
        fallback2components.setdefault(fallback_id, [])

        if true_src_id in fallback2components[fallback_id]:
            fallback2components[fallback_id].remove(true_src_id)
        
        fallback2components[fallback_id].insert(dst_idx_to_mother, true_src_id)

        action2param.setdefault(true_src_id, "")

        model_check_needed = True

    # CASE 5: skill → fallbackType
    elif true_src_id.startswith("skill") and dst_id.startswith("fallbackType"):
        fallback_id = dst_id
        fallback2components.setdefault(fallback_id, [])

        if true_src_id in fallback2components[fallback_id]:
            fallback2components[fallback_id].remove(true_src_id)

        fallback2components[fallback_id].insert(dst_idx_to_mother, true_src_id)


    # CASE 6: fallbackSetType → program 
    elif true_src_id.startswith("fallbackSetType") and dst_id.startswith("program"):
        #print("the user added fallback should hit here, ", true_src_id, dst_id, dst_idx_to_mother)
        program_id = dst_id
        program2actions.setdefault(program_id, [])
        

        if true_src_id in program2actions[program_id]:
            program2actions[program_id].remove(true_src_id)

        # Insert at new index (whether it's new or reordered)
        program2actions[program_id].insert(dst_idx_to_mother, true_src_id)
        
        fallbackSet2fallback.setdefault(true_src_id, [])

    # CASE 7: fallbackType -> fallbackSetType
    elif true_src_id.startswith("fallbackType") and dst_id.startswith("fallbackSetType"):
        fallbackSetId = dst_id

        fallbackSet2fallback.setdefault(fallbackSetId, [])

        if true_src_id in fallbackSet2fallback[fallbackSetId]:
            fallbackSet2fallback[fallbackSetId].remove(true_src_id)

        fallbackSet2fallback[fallbackSetId].insert(dst_idx_to_mother, true_src_id)

        ui_fallback_set_update = {
        "fallbackSetId": fallbackSetId,
        "fallbacks": fallbackSet2fallback[fallbackSetId],
        "fallbackNames": {
            fid: programData.get(fid, {}).get("name", "")
            for fid in fallbackSet2fallback[fallbackSetId]
            }
        }

        model_check_needed = True

    # CASE 8: concurrent → program
    # TEST applying the model_check_needed logic
    elif true_src_id.startswith("concurrent") and dst_id.startswith("program"):
        program_id = dst_id
        program2actions.setdefault(program_id, [])

        if true_src_id in program2actions[program_id]:
            program2actions[program_id].remove(true_src_id)
        program2actions[program_id].insert(dst_idx_to_mother, true_src_id)

        concurrent2actions.setdefault(true_src_id, [])

    # CASE 9: concurrent → fallbackType
    elif true_src_id.startswith("concurrent") and dst_id.startswith("fallbackType"):
        fallback_id = dst_id
        fallback2components.setdefault(fallback_id, [])

        if true_src_id in fallback2components[fallback_id]:
            fallback2components[fallback_id].remove(true_src_id)
        fallback2components[fallback_id].insert(dst_idx_to_mother, true_src_id)


    # CASE 10: action → concurrent
    elif starts_with_any(true_src_id, ACTIONS) and dst_id.startswith("concurrent"):
        concurrent_id = dst_id
        concurrent2actions.setdefault(concurrent_id, [])

        if true_src_id in concurrent2actions[concurrent_id]:
            concurrent2actions[concurrent_id].remove(true_src_id)
        concurrent2actions[concurrent_id].insert(dst_idx_to_mother, true_src_id)

        action2param.setdefault(true_src_id, "")

        model_check_needed = True
    
    # CASE 11: param -> action
    elif any(dst_id.startswith(t) for t in PARAM_ACCEPTING_TYPES):
        action_id = dst_id

        if action_id.startswith("say"):
            c_client = OpenAI(api_key=os.getenv("OPENAI_API_KEY"))

            c_messages = [
                {"role": "system", "content": CLASSIFY_SYSTEM_PROMPT},
                {
                    "role": "user",
                    "content": (
                        f"Speech: {src_name}\n"
                        "Category:"
                    ),
                },
            ]
            c_reply = c_client.chat.completions.create(
                model="gpt-4o-mini",
                messages=c_messages,
                temperature=0.2,
            )

            param_classification = c_reply.choices[0].message.content.strip()
            print("in say - param_classification, ", param_classification)
            param_name = param_classification
            src_name = param_name

        action2param[action_id] = f"{src_name}+{true_src_id}"

        model_check_needed = True


    # print("program2actions", program2actions)
    # print("----------")
    # print("seq2actions", seq2actions)
    # print("----------")
    # print("fallbackSet2fallback", fallbackSet2fallback) #fallbackSet to fallbacks
    # print("----------")
    # print("fallback2components ", fallback2components) #fallback to other things
    # print("----------")
    # print("concurrent2actions, ", concurrent2actions)
    # print("----------")
    # print("action2param, ", action2param)
    # print("----------")

    if model_check_needed:
        for program_id, children in program2actions.items():

            flat_children = [c for c in flatten(program2actions[program_id]) if starts_with_any(c, ACTIONS)]

            # fire model checking when action/parameter addition, fallbackType reordering

            raw_list, battery20_flips, battery5_flips = parameterize(program_id)
            print(f"\n[RAW_LIST for {program_id}]\n", raw_list)
            print(f"\n[BATTERY20_FLIPS for {program_id}]\n", battery20_flips)
            print(f"\n[BATTERY5_FLIPS for {program_id}]\n", battery5_flips)

            assert len(raw_list) == len(battery20_flips)
            assert len(raw_list) == len(battery5_flips)
            assert len(battery20_flips) == len(battery5_flips)

            # namify
            prism_actions = namify(raw_list)
            print(f"\n[PRISM_LIST for {program_id}]\n", prism_actions)

            # Model check
            results = model_check_program(prism_actions, program_id, battery20_flips, battery5_flips) 
            if ui_fallback_set_update:
                results.update(ui_fallback_set_update)
            return results
        
    return {
        "violations": [],
        "clean": True,
        "charge_pending": False,
        "fallbackSetId": "",
        "fallbacks": [],
        "fallbackNames": dict(),
    }
       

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


# Main function 3
def handle_battery(level, value):
    global battery20Warning, battery5Warning

    value = bool(value)

    if level == 20:
        battery20Warning = value
    elif level == 5:
        battery5Warning = value

    # return {
    # "fallbackSetId": fallbackSetId,
    # "fallbacks": fallbackSet2fallback[fallbackSetId]}

 
@app.route("/receive_data", methods=["POST"])
def receive_data():
    global programDataIdList

    data = request.get_json()
    op = data.get("op", "add")

    # Get different json elements depending on the op
    if op == "add":
        print("new thing added!")
        last_program_data = data.get("programData")
        sourceInfo  = data.get("sourceInfo")
        destInfo    = data.get("destInfo")
        #print("last_program_data, sourceInfo, and destInfo read due to adding things")
        #print("printing sourceInfo for context, ", sourceInfo)

        if last_program_data:
            programTypeData = [value for (key,value) in last_program_data.items() if key.startswith("program")]
            childrenIdList = programTypeData[0]["properties"]["children"]

        src_id = sourceInfo["data"]["id"] 
        if src_id[:3] == "new":
            true_src_id = src_id
            programDataIdList.add(true_src_id)

        else:
            currentProgramDataIdList = {id for id in last_program_data if src_id in id}
            filteredProgramDataIdList = {x for x in programDataIdList if src_id in x}
            #print("filtered ", filteredProgramDataIdList) # this shouldn't be empty - this calls whatever it was there in the template id
            true_src_id_set = currentProgramDataIdList - filteredProgramDataIdList
            #print("what is true_src_id_set, ", true_src_id_set)

            # # added!
            if true_src_id_set: 
                programDataIdList |= true_src_id_set
                true_src_id = true_src_id_set.pop()
                
            else:
                true_src_id = next(iter(filteredProgramDataIdList), src_id)
                dst_id = destInfo["parentId"] 
                dst_idx_to_mother = destInfo.get("idx", 0)
                print(f"[REORDER] Moved {true_src_id} to {dst_id} at index {dst_idx_to_mother}")

        
            # programDataIdList |= true_src_id_set

            # true_src_id = true_src_id_set.pop()
            print(true_src_id) 

        src_name = sourceInfo["data"]["name"]        # e.g.  "Kitchen"
        dst_id = destInfo["parentId"] 

        dst_idx_to_mother = destInfo.get("idx", 0) # this is important because actions can switch places
        #print("what is dst_idx_to_mother, ", dst_idx_to_mother)


        ltl_results = build_model(true_src_id, src_name, dst_id, dst_idx_to_mother, last_program_data)
        print("ltl_results, ", ltl_results)


        return jsonify({"status": "added", **ltl_results}), 200

    
    elif op == "delete":
        print("thing deleted!")  
        deleted_thing = data.get("data")
        deleted_from_parentId = data.get("parentId")
        last_program_data = data.get("programData")

        deleted_thing_id = deleted_thing["id"]
        print("what is deleted_thing_id, ", deleted_thing_id)
        ltl_results = revise_model(deleted_thing_id, deleted_from_parentId, last_program_data)
        
        return jsonify({"status": "deleted", **ltl_results}), 200


    elif op == "battery":
        level = data.get("level")
        value = data.get("value")
        print("level and value changed, ", level, value)

        #fallback_info = handle_battery(level, value) or {}

        #return jsonify({"status": "battery", **fallback_info}), 200
        handle_battery(level, value)
        return jsonify({"status": "battery"}), 200

if __name__ == "__main__":
    # app.run(port=5000) <-uncomment this when you are only using Flask-React
    app.run(host="0.0.0.0", port=5000, debug=True)

