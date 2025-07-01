from flask import Flask, request, jsonify, Response
from flask_cors import CORS, cross_origin
import json
import re
import os, itertools
from pathlib import Path
from pprint import pprint
from datetime import datetime
from collections import defaultdict


#from tulip.interfaces import stormpy as stormpy_int
import stormpy

app = Flask(__name__)
#CORS(app)
CORS(
    app,
    resources={r"/receive_*": {"origins": "http://localhost:5173"}},
    supports_credentials=True,           # if you ever send cookies/Authorization
    allow_headers=["Content-Type"], 
)

last_program_data = None

last_fallback_actions = None

childrenIdList = None
pending_idx = None

states = set(); transitions = set(); labels = list()

childrenNameList = []           
actions_list      = []          
connector_params  = {}   

cluster2children = defaultdict(list); program2cluster = defaultdict(list)


full_template_file_path = os.path.join(os.getcwd(), "programIdTemplates.txt")
with open(full_template_file_path, "r") as file:
    # Read each line, strip newline characters, and add to a set
    programDataIdList = {line.strip() for line in file}


HEADER_PATH = "prism_header.txt"
FOOTER_PATH = "prism_footer.txt"

#ID to real name mapping (only for actions because parameters will be called verbatim using sourceName)
ID2NAME = {
    "locationType": "Go From",
    "toLocationType": "Go To",
    "stopStretchType": "Stop Stretch Action",
    "saveLogStretchType": "Save Stretch Log",
    "placeAsideType": "Place Aside Object",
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
    "placeAsideType",
    "handObjToType", # this takes in two params
    "sayType",
    "moveForwardType",
    "rotateType"
}

OBJECT_CONST = {                     
    "delivery_object": "OBJ",
    "obstacle":         "OBS",
}

##########
# MDP building-related functions
def namify_parameterized_action(act_id):
    parts = [p.strip() for p in act_id.split("+")]
    base_id, suffixes = parts[0], parts[1:]
    prefix = next((k for k in ID2NAME if base_id.startswith(k)), None)
    base_name = ID2NAME.get(prefix, f"UNKNOWN:{base_id}")

    readable_parts = [base_name] + suffixes

    if len(readable_parts) == 3:
        last = readable_parts[-1].lower()
        if last in {"elderly person", "facility employee"}:
            readable_parts[-1] = "Person"
    
    sets_of_strings = [
        p.lower().replace(" ", "_")           
        for p in readable_parts
    ]

    return "_".join(sets_of_strings)


def refresh_from_children(childrenNameList):
    global actions_list
    actions_list = [
        n.lower().replace(' ', '_').replace('(', '').replace(')', '')
        for n in childrenNameList
    ]
    return actions_list

def build_mdp(actions):
    global states, transitions, labels
    """
    Build a fresh (states, transitions, labels) triple from an ordered list
    of actions, e.g.  ['Close Gripper', 'Open Gripper'].
    - states      :  {'c0', 'c1', 'c2'}
    - transitions :  {('c0','c1',1.0,'Close Gripper'), ('c1','c2',1.0,'Open Gripper')}
                     (a *set* — so we can remove/replace edges easily)
    - labels      :  ['label "a0" = s=0;', 'label "xyz-complete" = s=1;', ...] 
        <- only the initial state has a obscure symbol, while other labels are {action_name}-complete
        for referring to the states AFTER some action named 'action_name'
    """
    old_trans = transitions.copy() 

    states = {f"c{i}" for i in range(len(actions) + 1)}

    new_trans = set()
    for i, base_act in enumerate(actions):
        frm, to = f"c{i}", f"c{i+1}"
        old_t   = next((t for t in old_trans if t[0] == frm and t[1] == to), None)

        label = old_t[3] if old_t else base_act  # keep previous label if exists
        new_trans.add((frm, to, 1.0, label))

    transitions = new_trans
    # labels      = [f'label "a{i}" = s={i};' for i in range(len(actions) + 1)] <- uncomment if all label prefixes to be 'a'
    
    labels = list()
    labels.append('label "start" = s=0;')
    for i in range(1, len(actions) + 1):
        action_name = actions[i - 1].lower().replace(' ', '_').replace('(', '').replace(')', '')
        labels.append(f'label "{action_name}_complete" = s={i};')
        #labels.append(f'label "a{actions}-complete" = s={i};')

    return states, transitions, labels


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

# def transition(idx: int, action: str) -> str:
#     guard, updates = f"pc={idx}", [f"(pc'={idx+1})"]
#     if action == "open_gripper":
#         #guard += " & s=0 & closed & !unknownOpened"
#         updates += ["(s'=1)", "(unknownOpened'=true)", "(closed'=false)", "(lastOpen'=true)", "(hasOpened' = true)", "(lastClose' = false)" ]
#     elif action == "close_gripper":
#         #guard += " & s=1"
#         updates += ["(s'=0)", "(unknownOpened'=false)", "(closed'=true)", "(lastOpen'=false)", "(lastClose' = true)"]
#     elif action == "look_for_object":
#         guard += " & !issued_look"
#         updates += ["(issued_look'=true)", "(lastOpen'=false)", "(lastClose' = false)"]
#     else:
#         updates.extend(["(lastOpen'=false)", "(lastClose' = false)"])
#     # all other actions (“save”, etc.) just bump pc
#     return f"\t[{action}] {guard} -> {' & '.join(updates)};"

OBJECT_CONST = {                    
    "delivery_object": "OBJ",
    "obstacle":         "OBS",
}

def _const_for(action: str) -> str:
    parts = action.split("_")
    if len(parts) < 3 : 
        return "NONE"
    param_key = "_".join(parts[2:]).lower() 

    return OBJECT_CONST.get(param_key, "NONE")

def transition(idx: int, action: str) -> str:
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
                    

    elif verb == "place":        # covers place_aside_* etc.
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

    else:
        raise ValueError(f"Unknown verb in action '{action}'")

    return f"[{action}] {guard} -> {' & '.join(updates)};"


def write_prism(actions_list, out_folder):
    global HEADER_PATH
    global FOOTER_PATH

    hd_ft_folder = os.path.join(os.getcwd(), "grab-model-checking")
    full_header_path = os.path.join(hd_ft_folder, HEADER_PATH)
    full_footer_path = os.path.join(hd_ft_folder, FOOTER_PATH)

    n = len(actions_list)
    header = Path(full_header_path).read_text()
    footer = Path(full_footer_path).read_text()

    lines = [
        "module action_sequence",
        f"\tpc : [0..{n}] init 0;",
        "\theld : [0..2] init NONE;",
        "\tlastAction: [0..6] init ACT_NONE;"
    ]
    for i, act in enumerate(actions_list):
        lines.append(transition(i, act))
    lines.append("endmodule")

    prism_text = "\n".join([header, "", *lines, "", footer])
    outfile = timestamp_name(out_folder)
    
    Path(outfile).write_text(prism_text)

    return str(outfile)

##########
# Main function
def build_and_check_model(true_src_id, src_name, dst_id, dst_idx_to_mother, childrenIdList):
    global cluster2children, program2cluster  

    # Action into Skill
    if "skill" in dst_id:
        lst = cluster2children[dst_id]  
        if true_src_id not in lst:
            lst.insert(dst_idx_to_mother, true_src_id)

        skill_id = dst_id                                
        #actions_for_prism = cluster2children[skill_id]
        #print("this is action into skill's branch - actions_for_prism, ", actions_for_prism) # this focuses on the very cluster that we are looking at
        actions_for_prism = [namify_parameterized_action(action_id) for action_id in cluster2children[skill_id]]
        print("this is action into skill's branch - actions_for_prism, ", actions_for_prism)

        # Write to prism
        base_folder = Path.cwd() / "grab-model-checking" / "prisms"
        out_folder = out_folder = base_folder / skill_id  
        out_folder.mkdir(parents=True, exist_ok=True)      
        out_file   = write_prism(actions_for_prism, out_folder)
        print("prism written with just actions")

    # Skill into Program 
    elif "program" in dst_id:
        #dst_id is program
        #src_id is skill
        program2cluster[dst_id] = childrenIdList

    # Param into Action 
    elif any(dst_id.startswith(t) for t in PARAM_ACCEPTING_TYPES):
        #dst_id is action
        #src_id is param

        param_name = src_name
        target_id = dst_id
        skill_id   = None
        print("dst_id, ", dst_id)
        print("param_name, ", param_name)
    
        #print("param_id, ", param_id)
        print("target_id, ", target_id) # this should match the id of hand object to "grabType"

        for cluster_id, actions in cluster2children.items():
            try:
                print("actions, ", actions)
                idx = actions.index(target_id)
            except ValueError:
                idx = next(
                (
                    i for i, act in enumerate(actions)
                    if act.split("+", 1)[0] == target_id      # base part
                ),
                None,
                )
                if idx is None:
                    continue # check for the next skillset

            #print("existing actions[idx], ", actions[idx])

            if f"+{param_name}" not in actions[idx]:
                actions[idx] = f"{actions[idx]}+{param_name}"
            skill_id = cluster_id
            break

        if skill_id is not None:
            #actions_for_prism = cluster2children[skill_id]
            #print("this is param into action's branch - actions_for_prism, ", actions_for_prism) # this focuses on the very cluster that we are looking at

            actions_for_prism = [namify_parameterized_action(action_id) for action_id in cluster2children[skill_id]]
            print("this is param into action's branch - actions_for_prism, ", actions_for_prism)

            # Write to prism
            base_folder = Path.cwd() / "grab-model-checking" / "prisms"
            out_folder = out_folder = base_folder / skill_id  
            out_folder.mkdir(parents=True, exist_ok=True)      
            out_file   = write_prism(actions_for_prism, out_folder)
            print("prism written with params")
        
        print("this is the param version of cluster2children, ", cluster2children)

    
    # LTL model checking
    ltl_file = Path.cwd() / "grab-model-checking" / "ltls.txt"
    with open(ltl_file, "r") as f:
        for line in f:
            formula = line.strip()
            prism_program = stormpy.parse_prism_program(out_file) #noticed that when parentId don't match, prism file is just not written at all.
            prism_model = stormpy.build_model(prism_program)
            properties = stormpy.parse_properties(formula, prism_program)
            result = stormpy.model_checking(prism_model, properties[0]).at(0)
            print("LTL result:", formula, "→", result)


           

    #print("this is program2cluster, ", program2cluster)
   

    # build_mdp(childrenNameList)

    # out_folder = Path.cwd() / "gripper-model-checking" / "prisms"
    # out_file   = write_prism(actions_list, out_folder)

    # print("childrenNameList:", childrenNameList)
    # print("actions_list   :", actions_list)

    # print("Transition system:", states, transitions)
    # print("Labels:", labels)
    # print("actions_list:", actions_list)

    # if len(actions_list) > 1:
    #     ltl_file = Path.cwd() / "gripper-model-checking" / "ltls.txt"
    #     with open(ltl_file, "r") as f:
    #         for line in f:
    #             formula = line.strip()
    #             prism_program = stormpy.parse_prism_program(out_file)
    #             prism_model = stormpy.build_model(prism_program)
    #             properties = stormpy.parse_properties(formula, prism_program)
    #             result = stormpy.model_checking(prism_model, properties[0]).at(0)
    #             print("LTL result:", formula, "→", result)

#@cross_origin()
@app.route("/receive_data", methods=["POST"])
def receive_data():
    global last_program_data
    global childrenIdList
    global programDataIdList

    data = request.get_json()
    last_program_data = data.get("programData")
    sourceInfo  = data.get("sourceInfo")
    destInfo    = data.get("destInfo")
    # print("sourceInfo and destInfo also fetched!")
    # print("\n–– sourceInfo ––")
    # pprint(sourceInfo)                

    # print("\n–– destInfo ––")
    # pprint(destInfo)

    if last_program_data:
        programTypeData = [value for (key,value) in last_program_data.items() if key.startswith("program")]
        #print("programTypeData, ", programTypeData)
        childrenIdList = programTypeData[0]["properties"]["children"]
        #print("[UI Updated]let me see all programData, ", last_program_data)

        program_id   = programTypeData[0]["id"]  
        skill_ids    = programTypeData[0]["properties"]["children"]
        lst = program2cluster[program_id]
        for sid in skill_ids:
            if sid not in lst:
                lst.append(sid)
        #print("childrenIDList that initiates all the process, ", childrenIdList)

    src_id = sourceInfo["data"]["id"] 
    #print("how does src_id look like, ", src_id)
    if src_id[:3] == "new":
        true_src_id = src_id
        programDataIdList.add(true_src_id)

    else:
        currentProgramDataIdList = {id for id in last_program_data if src_id in id}
        #print("current ", currentProgramDataIdList)
        filteredProgramDataIdList = {x for x in programDataIdList if src_id in x}
        print("filtered ", filteredProgramDataIdList) # this shouldn't be empty - this calls whatever it was there in the template id
        #print("matching? ", src_id, programDataIdList)
        true_src_id_set = currentProgramDataIdList - filteredProgramDataIdList

        programDataIdList |= true_src_id_set

        true_src_id = true_src_id_set.pop()
        print(true_src_id) 

    print("[UI Updated]let me see all sourceInfo, ", sourceInfo)
    print("[UI Updated]let me see all destInfo, ", destInfo)
    src_name = sourceInfo["data"]["name"]        # e.g.  "Kitchen"
    dst_id = destInfo["parentId"] 

    #print("destInfo ,", destInfo) #expecting: skill -> action

    #dst_idx_to_mother = destInfo["idx"] # this is important because actions can switch places
    dst_idx_to_mother = destInfo.get("idx", 0) # this is important because actions can switch places

    build_and_check_model(true_src_id, src_name, dst_id, dst_idx_to_mother, childrenIdList)
    return jsonify({"status": "stored"})

@app.route("/receive_fallback_actions", methods=["POST"])
def receive_fallback_actions():
    global last_fallback_actions
    data = request.get_json()
    last_fallback_actions = data.get("fallbackActions")

    #print("did this receive okay, last_fallback_actions, ", last_fallback_actions) # [{...}, {...}, ...]
    # TODO: only get names from each dictionary and store it in fallback_actions global list, 
    # then do something similar to build_check_model, but go straight into build_mdp(fallback_actions)
    # then write_prism ...
    

    return jsonify({"status": "fallback stored"})

if __name__ == "__main__":
    # app.run(port=5000) <-uncomment this when you are only using Flask-React
    app.run(host="0.0.0.0", port=5000, debug=True)

