from flask import Flask, request, jsonify, Response
from flask_cors import CORS
import json
import re
import os, itertools
from pathlib import Path
from pprint import pprint
from datetime import datetime


#from tulip.interfaces import stormpy as stormpy_int
import stormpy

app = Flask(__name__)
CORS(app)

last_program_data = None

last_fallback_actions = None

childrenIdList = None
pending_idx = None

states = set(); transitions = set(); labels = list()

childrenNameList = []           
actions_list      = []          
connector_params  = {}   

HEADER_PATH = "prism_header.txt"
FOOTER_PATH = "prism_footer.txt"

#ID to real name mapping (only for actions because parameters will be called verbatim using sourceName)
ID2NAME = {
    "locationType": "Go From",
    "toLocationType": "Go To",
    "stopStretchType": "Stop Stretch Action",
    "saveLogStretchType": "Save Stretch Log",
    "closeGripperType": "Close Gripper",
    "moveGripperType": "Open Gripper",
    "sayType": "Stretch Say",
    "moveForwardType": "Move Forward",
    "rotateType": "Rotate Stretch",
    "slowerStretchType": "Move Slower",
    "fasterStretchType": "Move Faster",
    "lookForType": "Look For Object",

}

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

def parameterize_transition(src_idx, param):
    global transitions
    """Rewrite the label on edge c{idx}→c{idx+1} inside the global transitions set."""
    frm, to = f"c{src_idx}", f"c{src_idx + 1}"
    old_t   = next(t for t in transitions if t[0] == frm and t[1] == to)
    transitions.remove(old_t)

    base_label = old_t[3].split(" (")[0]  # Strip all existing parameters
    current_params = re.findall(r'\(([^()]*)\)', old_t[3])  # Get existing params
    if param not in current_params:
        current_params.append(param)
    param_str = " ".join(f"({p})" for p in current_params)
    new_label = f"{base_label} {param_str}".strip()
    transitions.add((frm, to, old_t[2], new_label))
    return new_label

def timestamp_name(folder: Path, stem: str = "gripper") -> Path:
    """Return a Path with timestamp; add _### suffix if needed."""
    ts = datetime.now().strftime("%Y%m%d_%H%M%S")
    candidate = folder / f"{ts}_{stem}.prism"
    for n in itertools.count(1):
        if not candidate.exists():
            return candidate
        candidate = folder / f"{ts}_{stem}_{n:03}.prism"
    return candidate

def transition(idx: int, action: str) -> str:
    guard, updates = f"pc={idx}", [f"(pc'={idx+1})"]
    if action == "open_gripper":
        #guard += " & s=0 & closed & !unknownOpened"
        updates += ["(s'=1)", "(unknownOpened'=true)", "(closed'=false)", "(lastOpen'=true)", "(hasOpened' = true)", "(lastClose' = false)" ]
    elif action == "close_gripper":
        #guard += " & s=1"
        updates += ["(s'=0)", "(unknownOpened'=false)", "(closed'=true)", "(lastOpen'=false)", "(lastClose' = true)"]
    elif action == "look_for_object":
        guard += " & !issued_look"
        updates += ["(issued_look'=true)", "(lastOpen'=false)", "(lastClose' = false)"]
    else:
        updates.extend(["(lastOpen'=false)", "(lastClose' = false)"])
    # all other actions (“save”, etc.) just bump pc
    return f"\t[{action}] {guard} -> {' & '.join(updates)};"

def write_prism(actions_list, out_folder):
    global HEADER_PATH
    global FOOTER_PATH

    hd_ft_folder = os.path.join(os.getcwd(), "gripper-model-checking")
    full_header_path = os.path.join(hd_ft_folder, HEADER_PATH)
    full_footer_path = os.path.join(hd_ft_folder, FOOTER_PATH)

    n = len(actions_list)
    header = Path(full_header_path).read_text()
    footer = Path(full_footer_path).read_text()

    lines = [
        "module action_sequence",
        f"\tpc : [0..{n}];",
        "\ts : [0..1];",      # 0 = closed, 1 = open-issued
    ]
    for i, act in enumerate(actions_list):
        lines.append(transition(i, act))
    lines.append("endmodule")

    prism_text = "\n".join([header, *lines, footer])
    outfile = timestamp_name(out_folder)
    
    Path(outfile).write_text(prism_text)

    return str(outfile)

def refresh_from_children(childrenNameList):
    global actions_list
    actions_list = [
        n.lower().replace(' ', '_').replace('(', '').replace(')', '')
        for n in childrenNameList
    ]
    return actions_list

def build_and_check_model(childrenIdList, sourceInfo=None, destInfo=None):
    """
    • childrenIdList  – always required (the program order right now)
    • sourceInfo/destInfo – only sent when the user drops a *place*;
      they tell us which connector gets which room name.
    The function:
       1.  Updates connector_params if a new place was just picked.
       2.  Rebuilds childrenNameList from scratch, re-applying all saved
           parameters so earlier connectors keep their names.
       3.  Calls build_mdp / write_prism exactly once.
    """
    global childrenNameList, actions_list, connector_params

    # ───────────────── 1.  Update the parameter dictionary ─────────────
    #    Only when the payload describes a place under a connector
    try:
        src_id   = sourceInfo["data"]["id"]          # e.g.  new-placeType-…
        src_name = sourceInfo["data"]["name"]        # e.g.  "Kitchen"
        dst_id   = destInfo["parentId"]              # toLocationType-…  or  locationType-…
        if "place" in src_id:                        # your rule
            connector_params[dst_id] = src_name      # persist forever
    except Exception:
        pass                                         # call may omit these

    # ───────────────── 2.  Rebuild childrenNameList fresh ──────────────
    new_children = []
    for childId in childrenIdList:
        prefix = next((k for k in ID2NAME if childId.startswith(k)), None)

        if prefix in ("locationType", "toLocationType"):
            base = ID2NAME[prefix]                   # "Go From" / "Go To"
            place = connector_params.get(childId)    # may be None
            if place:
                base += f" ({place})"
            new_children.append(base)
        else:
            new_children.append(ID2NAME.get(prefix, f"UNKNOWN:{childId}"))

    childrenNameList = new_children                  # replace, don’t append
    actions_list = refresh_from_children(childrenNameList)

    # ───────────────── 3.  Build PRISM artefacts once ──────────────────
    build_mdp(childrenNameList)

    out_folder = Path.cwd() / "gripper-model-checking" / "prisms"
    out_file   = write_prism(actions_list, out_folder)

    print("childrenNameList:", childrenNameList)
    print("actions_list   :", actions_list)

    print("Transition system:", states, transitions)
    print("Labels:", labels)
    print("actions_list:", actions_list)

    if len(actions_list) > 1:
        ltl_file = Path.cwd() / "gripper-model-checking" / "ltls.txt"
        with open(ltl_file, "r") as f:
            for line in f:
                formula = line.strip()
                prism_program = stormpy.parse_prism_program(out_file)
                prism_model = stormpy.build_model(prism_program)
                properties = stormpy.parse_properties(formula, prism_program)
                result = stormpy.model_checking(prism_model, properties[0]).at(0)
                print("LTL result:", formula, "→", result)


@app.route("/receive_data", methods=["POST"])
def receive_data():
    global last_program_data
    global childrenIdList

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
        print("childrenIDList, ", childrenIdList)

    build_and_check_model(childrenIdList, sourceInfo, destInfo)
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

