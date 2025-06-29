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
    "closeGripperType": "Close Gripper",
    "moveGripperType": "Open Gripper",
    "sayType": "Stretch Say",
    "moveForwardType": "Move Forward",
    "rotateType": "Rotate Stretch",
    "slowerStretchType": "Move Slower",
    "fasterStretchType": "Move Faster",
    "lookForType": "Look For Object",
    "skillType": "Action Cluster",
    "handObjToType": "Hand To",

}

PARAM_ACCEPTING_TYPES = {
    "moveGripperType",
    "lookForType",
    "handObjToType", # this takes in two params
    "sayType",
    "moveForwardType",
    "rotateType"
}

##########
# Program to action-cluster division-related functions
def segment_by_action_cluster(src_id, dst_id):
    """
    Returns a dictionary of (skill_id, segment) pairs, where
       • skill_id  is the 'skillType…' id that opened the segment
       • segment   is the list of action_ids
                   inside that skill.
    """
    global cluster2children
    cur_cluster = None # key to the dict

    # first build the action cluster dictionary
    if dst_id not in cluster2children:
        cluster2children[dst_id] = []
    else:
        cluster2children[dst_id].append(src_id) #which is stupiditly types for some REASON

    return cluster2children

    #         if cur_chunk:
    #             action_clusters_list.append((cur_cluster, cur_chunk))
    #         else:
    #             cur_cluster, cur_chunk = cid, []           # start new segment
    #     # else:
    #     #     cur_chunk.append(cid)
    #     print("what does cur chunk look like, ", cur_chunk)
    # if cur_chunk:
    #     action_clusters_list.append((cur_cluster, cur_chunk))
    # return action_clusters_list

##########
# MDP building-related functions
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

##########
# Main function
def build_and_check_model(true_src_id, src_name, dst_id, dst_idx_to_mother, childrenIdList):
    global cluster2children, program2cluster
    #global childrenNameList, actions_list, connector_params

    # Keep track of parameters being added to their "mother" actions
    #print("where can I get the full id though? ", sourceInfo)
    
    # src_id   = sourceInfo["data"]["id"]          # e.g.  new-placeType-…fdfadaf AND moveGripperType
    # #print("and so source id is not source id, ", src_id)
    # src_name = sourceInfo["data"]["name"]        # e.g.  "Kitchen"
    # dst_id = destInfo["parentId"]              # toLocationType-…  or  locationType-…
    
    # if "place" in src_id:                        
    #     connector_params[dst_id] = src_name      

    # Action into Skill
    if "skill" in dst_id:
        lst = cluster2children[dst_id]  
        if true_src_id not in lst:
            lst.insert(dst_idx_to_mother, true_src_id)

    # Skill into Program 
    elif "program" in dst_id:
        #dst_id is program
        #src_id is skill
        program2cluster[dst_id] = childrenIdList
        # if true_src_id not in lst:
        #     lst.insert(dst_idx_to_mother, true_src_id) 
            # noticed that when skill is added to program, dst_idx_to_mother is undefined

    # Param into Action (later todo: TEST with multiple params - should work but should check)
    elif any(dst_id.startswith(t) for t in PARAM_ACCEPTING_TYPES):
        #dst_id is action
        #src_id is param

        param_id = true_src_id
        param_name = src_name
        target_id = dst_id
        
    
        #print("param_id, ", param_id)
        #print("target_id, ", target_id) # this should match the id of hand object to "handObjToType"

        for cluster_id, actions in cluster2children.items():
            try:
                #print("actions, ", actions)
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
            break

    #print("this is program2cluster, ", program2cluster)
    print("this is the param version of cluster2children, ", cluster2children)









    # if "place" not in src_id:
    #     if dst_id not in cluster2children:
    #         cluster2children[dst_id] = []
    #     else:
    #         cluster2children[dst_id].insert(dst_idx_to_mother, src_id)
    #         # so now the problem is whenever a src_id of type placeType
        
    #     actions_list = build_mdp(cluster2children[dst_id])
    #     write_prism(actions_list, out_folder)
    # else:
    #     skill_id, action_id = dst_id
    #     actions = cluster2children[skill_id]

        
    



    ######### FORGET ABOUT IT
    # cluster2children = segment_by_action_cluster(src_id, dst_id) # this is global, across all actions
    # print("what is cluster2children here, ", cluster2children) # this will look BEAUT

    # #childrenNameList = []
    # connector_index = {}

    # # for skill_id, seg_ids in cluster2children.items():
    # seg_ids = cluster2children.get(dst_id, [])
    # for cid in seg_ids:
    #     # cid is stupiditly the TYPE and NOT THE UNIQUE ID

    #     # i am reading the updated version (diff of 1) "cluster2children"
    #     # i am unpacking the whole thing (even if it's in the same skillType)





    #     prefix = next((k for k in ID2NAME if cid.startswith(k)), None)

    #     if prefix in ("locationType", "toLocationType"):
    #         label = ID2NAME[prefix]
    #         connector_index[cid] = len(childrenNameList)
    #         childrenNameList.append(label)

    #     else:
    #         childrenNameList.append(
    #             ID2NAME.get(prefix, f"UNKNOWN:{cid}")
    #         )
    # #print("what is childrenNameList here, ", childrenNameList)

    # if "place" in src_id:
    #     childrenNameList[-1] += f" ({src_name})"
    # print("so now what is childrenNameList here, does it have parameters, ", childrenNameList)
    # actions_list = refresh_from_children(childrenNameList)
    # print("so is actions_list okay then, ", actions_list)
    # new_children = []
    # for childId in childrenIdList:
    #     prefix = next((k for k in ID2NAME if childId.startswith(k)), None)

    #     if prefix in ("locationType", "toLocationType"):
    #         base = ID2NAME[prefix]                   # "Go From" / "Go To"
    #         place = connector_params.get(childId)    # may be None
    #         if place:
    #             base += f" ({place})"
    #         new_children.append(base)
    #     else:
    #         new_children.append(ID2NAME.get(prefix, f"UNKNOWN:{childId}"))

    # childrenNameList = new_children                  # replace, don’t append
        # actions_list = refresh_from_children(childrenNameList)
        # print("cluster2children ,", cluster2children)
        # print("childrenNameList, ", childrenNameList)
        # print("actions_list, ", actions_list)

    # ───────────────── 3.  Build PRISM artefacts once ──────────────────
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

@cross_origin()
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
        print("this is the skill ground truth orders, ", childrenIdList)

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
        #print("filtered ", filteredProgramDataIdList)
        # print("matching? ", src_id, programDataIdList)
        true_src_id_set = currentProgramDataIdList - filteredProgramDataIdList

        programDataIdList |= true_src_id_set

        true_src_id = true_src_id_set.pop()
        print(true_src_id) 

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

