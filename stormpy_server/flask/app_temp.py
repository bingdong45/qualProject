from flask import Flask, request, jsonify
from flask_cors import CORS, cross_origin

import os, itertools
from pathlib import Path
from pprint import pprint
from datetime import datetime
from zoneinfo import ZoneInfo 
from collections import defaultdict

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


##########
# Main function - 1

def build_model(true_src_id, src_name, dst_id, dst_idx_to_mother):
    global cluster2children, program2cluster, namified_cluster2children, chargePending 

    ltl_results = {}
    program_id = None


    # 1) Action into Sequential Action Cluster / Concurrent Action Cluster
    if "skill" in dst_id or "concurrent" in dst_id:
        lst = cluster2children[dst_id]  
        if true_src_id not in lst:
            lst.insert(dst_idx_to_mother, true_src_id)

        skill_id = dst_id                                
        actions = cluster2children[skill_id]
        print("this is action into sequential/concurrent action cluster branch - accumulated actions, ", actions)

        #NAMIFY
        #e.g. "grabType - "
        nlst = namified_cluster2children[dst_id]
        if true_src_id not in nlst:
            prefix = next((k for k in ID2NAME if true_src_id.startswith(k)), None)
            prefix_name = ID2NAME.get(prefix, f"UNKNOWN:{true_src_id}")
            prism_action_name = prefix_name.strip().lower().replace(" ", "_")
            nlst.insert(dst_idx_to_mother, prism_action_name) # the id2name value-matching thing

        skill_id = dst_id
        named_actions = namified_cluster2children[skill_id]
        print("this is action into sequential/concurrent action cluster branch - accumulated named actions, ", named_actions)

        program_id = next(
            (pid for pid, clist in program2cluster.items() if skill_id in clist),
            None
        )
        print("[action add] what is program_id passed in here, ", program_id)

    # 2) Action Cluster into Program (both Sequential and Concurrent)
    elif "program" in dst_id:
        #dst_id is program
        #src_id is skill
        lst = program2cluster.setdefault(dst_id, [])
        if true_src_id not in lst:
            lst.insert(dst_idx_to_mother, true_src_id)
        
        program_id = dst_id
        print("[cluster add] what is program_id passed in here, ", program_id)

    # 3) Param into Action 
    elif any(dst_id.startswith(t) for t in PARAM_ACCEPTING_TYPES):
        #dst_id is action
        #src_id is param

        param_name = src_name
        target_id = dst_id
        skill_id   = None

        for cluster_id, actions in cluster2children.items():
            try:
                idx = actions.index(target_id)
            except ValueError:
                idx = next(
                (
                    i for i, act in enumerate(actions)
                    if act.split("+", 1)[0] == target_id      
                ),
                None,
                )
                if idx is None:
                    continue # check for the next skillset

            if f"+{true_src_id}" not in actions[idx]:

                if target_id.startswith("say"):
                    
                    # call LLM for param_name classification into:
                    # either 1) broadcast_charger, 2) ask_for_charger, 3) ask_for_sensor_help, 4) excuse_me, 5) ask_for_grab_help

                    c_client = OpenAI(api_key=os.getenv("OPENAI_API_KEY"))

                    c_messages = [
                        {"role": "system", "content": CLASSIFY_SYSTEM_PROMPT},
                        {
                            "role": "user",
                            "content": (
                                f"Speech: {param_name}\n"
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
                    param_in_underscore = param_classification

                #actions[idx] = f"{actions[idx]}+{param_name}+{true_src_id}" #HERE - pass the classified param_name version


                else:
                    param_in_underscore = param_name.strip().lower().replace(" ", "_")

            actions[idx] = f"{actions[idx]}+{param_name}+{true_src_id}" #HERE - pass the classified param_name version
            namified_cluster2children[cluster_id][idx] += f"_{param_in_underscore}"

            # Defer decision on charging battery back up to 100
            if namified_cluster2children[cluster_id][idx].startswith("go_to_battery_charging_station"):

                chargePending = True
        
                
            skill_id = cluster_id
            break
        program_id = next(
                (pid for pid, clist in program2cluster.items()
                if cluster_id in clist),
                None
            )
        
        # PREVIOUS - model checking per skill_id
        # if skill_id is not None:
        #     actions = cluster2children[skill_id]
        #     print("this is param into action's branch - actions, ", actions)

        #     #named_actions = namified_cluster2children[skill_id]
            

        #     # Write to prism with named_actions AND do model checking for that prism 
        #     #named_actions = collapsed_for_check(namified_cluster2children[skill_id])
        #     named_actions = namified_cluster2children[skill_id]
        #     print("this is action into skill's branch - accumulated named actions, ", named_actions)

        #     ltl_msg = model_checking(named_actions, skill_id)
        #     print("ltl_msg passing through ok, ", ltl_msg)
        #     if ltl_msg:
        #         #ltl_results.append(ltl_msg)
        #         ltl_results = ltl_msg
        
    print("this is cluster2children, ", cluster2children)
    print("this is program2cluster," ,program2cluster)

    print("[param add] what is program_id passed in here, ", program_id)
    if program_id:
        ltl_results = model_check_program(program_id)
    return ltl_results

# Main function - 2
def revise_model(deleted_thing_id, deleted_from_parentId):
    global cluster2children, program2cluster 
    ltl_results = {}
    program_id = None

    # 1) Action Cluster removed from program
    if deleted_from_parentId.startswith("program"):

        # 1-1) Delete deleted_thing = item in list (e.g., "skillType-xyz") from program2cluster
        prog_children = program2cluster.get(deleted_from_parentId, {}) # this is the list of skillTypes
        if deleted_thing_id in prog_children:
            prog_children.remove(deleted_thing_id)
      
        # 1-2) Delete deleted_thing = key from cluster2children
        if deleted_thing_id in cluster2children:
            del cluster2children[deleted_thing_id]

        program_id = deleted_from_parentId
        print("[cluster remove] what is program_id passed in here, ", program_id)

    # 2) Action removed from Sequential Action Cluster / Concurrent Action Cluster
    elif deleted_from_parentId.startswith("skill") or deleted_from_parentId.startswith("concurrent"):

        # Delete Action from the matching Action Cluster's list
        action_list_of_cluster = cluster2children.get(deleted_from_parentId, {})
        print("action_list_of_cluster, ", action_list_of_cluster)
        if deleted_thing_id in action_list_of_cluster: 
            idx = action_list_of_cluster.index(deleted_thing_id)   
            action_list_of_cluster.pop(idx)
        elif (idx := next(
            (i for i, act in enumerate(action_list_of_cluster)
             if act.startswith(f"{deleted_thing_id}+")),
            None)) is not None:
            action_list_of_cluster.pop(idx)
            pass
        else:
            idx = None

        actions_for_prism = cluster2children[deleted_from_parentId]
        print("this is action into skill's branch DELETED - actions_for_prism, ", actions_for_prism)

        # remove from namifiedcluster2children
        if idx is not None:
            namified_action_list_of_cluster = namified_cluster2children.get(deleted_from_parentId, {})
            # get the index of what got deleted in action_list and pop that very same index in namified_action_list_of_cluster
            namified_action_list_of_cluster.pop(idx)
            
            named_actions = namified_cluster2children[deleted_from_parentId]
            print("this is the namified action into skill's branch DELETED - named_actions, ", named_actions)

            # # Write to prism with named_actions AND do model checking for that prism
            # ltl_msg = model_checking(named_actions, deleted_from_parentId)
            # if ltl_msg:
            #     #ltl_results.append(ltl_msg)
            #     ltl_results = ltl_msg
        
        # get parent_id
        program_id = next(
            (pid for pid, clist in program2cluster.items()
            if deleted_from_parentId in clist),
            None
            )

        print("[action remove] what is program_id passed in here, ", program_id)
    # 3) Parameter removed from Action
    elif any(deleted_from_parentId.startswith(t) for t in PARAM_ACCEPTING_TYPES):
        
        #####
        for cluster_id, actions in cluster2children.items():
            idx = next(
            (
                i for i, act in enumerate(actions)
                if act.startswith(f"{deleted_from_parentId}+")
            ),
            None,          
        )
            if idx is None:
                continue        # Nothing to remove in this cluster, move onto the next

            # Remove the parameter in that action
            actions[idx] = actions[idx].split("+", 1)[0]

            namified_action_list_of_cluster = namified_cluster2children.get(cluster_id, {})
            
            def strip_param_suffix(parameterized):
                parts = parameterized.split("_")
                cut = next((i for i, seg in enumerate(parts) if seg in PARAM_PREFIXES),
                        len(parts))       # if no param token, keep all
                return "_".join(parts[:cut])
            
            namified_action_list_of_cluster[idx] = strip_param_suffix(namified_action_list_of_cluster[idx])
            # # HERE: if cluster_id startswith concurrent then join all with _
            # named_actions = (
            # ["_".join(namified_action_list_of_cluster)]    # concurrent → single joined name
            # if cluster_id.startswith("concurrent")
            # else namified_action_list_of_cluster           # sequential → list as-is


            #print("this is the namified action into param's branch DELETED - named_actions, ", named_actions)
            print("this is the namified action into param's branch DELETED - named_actions, ", namified_action_list_of_cluster)

            program_id = next(
                (pid for pid, clist in program2cluster.items()
                if cluster_id in clist),
                None
            )

            print("[param remove] what is program_id passed in here, ", program_id)

            # Write to prism with named_actions AND do model checking for that prism
            #model_checking(namified_cluster2children[cluster_id], cluster_id)
            
            # actions_for_prism = actions
            # print("this is action into param's branch DELETED - actions_for_prism, ", actions_for_prism)

    if program_id:
        ltl_results = model_check_program(program_id)
    return ltl_results
    #print("this is cluster2children, ", cluster2children)
    #print("this is program2cluster," ,program2cluster)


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

        ltl_results = build_model(true_src_id, src_name, dst_id, dst_idx_to_mother)

        #return jsonify({"status": "added", "ltl_results": ltl_results}), 200
        return jsonify({"status": "added", **ltl_results}), 200

    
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
        return jsonify({"status": "deleted", **ltl_results}), 200


    elif op == "battery":
        level = data.get("level")
        value = data.get("value")
        print("level and value changed, ", level, value)
        handle_battery(level, value)

        return jsonify({"status": "battery"}), 200


if __name__ == "__main__":
    # app.run(port=5000) <-uncomment this when you are only using Flask-React
    app.run(host="0.0.0.0", port=5000, debug=True)

