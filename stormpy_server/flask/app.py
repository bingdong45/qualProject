from flask import Flask, request, jsonify, Response
from flask_cors import CORS, cross_origin
import json
import re
import os, itertools
from pathlib import Path
from pprint import pprint
from datetime import datetime
from zoneinfo import ZoneInfo 
from collections import defaultdict


#from tulip.interfaces import stormpy as stormpy_int
import stormpy

app = Flask(__name__)

CORS(
    app,
    resources={r"/receive_*": {"origins": "http://localhost:5173"}},
    supports_credentials=True,           # if you ever send cookies/Authorization
    allow_headers=["Content-Type"], 
)

last_program_data = None; childrenIdList = None

states = set(); transitions = set(); labels = list()
        
actions_list      = []          

cluster2children = defaultdict(list); program2cluster = defaultdict(list); namified_cluster2children = defaultdict(list)
battery20Warning = False; battery5Warning = False

CHI = ZoneInfo("America/Chicago")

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
    "rotateType"
}

OBJECT_CONST = {                     
    "target_parcel": "OBJ",
    "other_residents_parcel":         "OBS",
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
                    

    elif verb == "put":        # covers place_aside_* etc.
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


def write_prism(actions_list, out_folder, file_ts):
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

    #outfile = out_folder / f"{ts}_hold.prism" # this holds one prism for one skillType -> TODO: do this in the real version
    outfile = out_folder / f"{file_ts}_hold.prism"
    
    outfile.write_text(prism_text)
    return str(outfile)

def model_checking(namified_action_list, skill_id):
    """Write / rewrite the PRISM file for one skill cluster."""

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
    write_prism(namified_action_list, base, file_ts)
    out_file = base / (file_ts + '_hold.prism')          
    print(f"PRISM written to {out_file}")

    # LTL model checking
    ltl_file = Path.cwd() / "grab-model-checking" / "ltls.txt"
    with open(ltl_file, "r") as f:
        for line in f:
            formula = line.strip()
            prism_program = stormpy.parse_prism_program(str(out_file)) #noticed that when parentId don't match, prism file is just not written at all.
            prism_model = stormpy.build_model(prism_program)
            properties = stormpy.parse_properties(formula, prism_program)
            result = stormpy.model_checking(prism_model, properties[0]).at(0)
            print("LTL result:", formula, "→", result)


##########
# Main function - 1

def build_model(true_src_id, src_name, dst_id, dst_idx_to_mother, childrenIdList):
    global cluster2children, program2cluster, namified_cluster2children 

    # Action into Action Cluster
    if "skill" in dst_id:
        lst = cluster2children[dst_id]  
        if true_src_id not in lst:
            lst.insert(dst_idx_to_mother, true_src_id)

        skill_id = dst_id                                
        actions = cluster2children[skill_id]
        print("this is action into skill's branch - accumulated actions, ", actions)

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
        print("this is action into skill's branch - accumulated named actions, ", named_actions)

        # Write to prism with named_actions AND do model checking for that prism
        model_checking(named_actions, skill_id)



    # Action Cluster into Program 
    elif "program" in dst_id:
        #dst_id is program
        #src_id is skill
        lst = program2cluster.setdefault(dst_id, [])
        if true_src_id not in lst:
            lst.insert(dst_idx_to_mother, true_src_id)

    # Param into Action 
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
                actions[idx] = f"{actions[idx]}+{param_name}+{true_src_id}"

                # NAMIFY
                param_in_underscore = param_name.strip().lower().replace(" ", "_")
                namified_cluster2children[cluster_id][idx] += f"_{param_in_underscore}"
                
            skill_id = cluster_id
            break

        if skill_id is not None:
            actions = cluster2children[skill_id]
            print("this is param into action's branch - actions, ", actions)

            named_actions = namified_cluster2children[skill_id]
            print("this is action into skill's branch - accumulated named actions, ", named_actions)

        # Write to prism with named_actions AND do model checking for that prism
        model_checking(named_actions, skill_id)

        
    print("this is cluster2children, ", cluster2children)
    print("this is program2cluster," ,program2cluster)

# Main function - 2
def revise_model(deleted_thing_id, deleted_from_parentId):
    global cluster2children, program2cluster 

    # 1) Action Cluster removed from program
    if deleted_from_parentId.startswith("program"):

        # 1-1) Delete deleted_thing = item in list (e.g., "skillType-xyz") from program2cluster
        prog_children = program2cluster.get(deleted_from_parentId, {}) # this is the list of skillTypes
        if deleted_thing_id in prog_children:
            prog_children.remove(deleted_thing_id)
      
        # 1-2) Delete deleted_thing = key from cluster2children
        if deleted_thing_id in cluster2children:
            del cluster2children[deleted_thing_id]


    # 2) Action removed from Action Cluster
    elif deleted_from_parentId.startswith("skill"):

        # Delete Action from the matching Action Cluster's list
        action_list_of_cluster = cluster2children.get(deleted_from_parentId, {})
        print("action_list_of_cluster, ", action_list_of_cluster)
        if deleted_thing_id in action_list_of_cluster:
            idx = action_list_of_cluster.index(deleted_thing_id)   
            action_list_of_cluster.pop(idx)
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

        # Write to prism with named_actions AND do model checking for that prism
        model_checking(named_actions, deleted_from_parentId)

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
            print("this is the namified action into param's branch DELETED - named_actions, ", namified_action_list_of_cluster)

            # Write to prism with named_actions AND do model checking for that prism
            model_checking(namified_cluster2children[cluster_id], cluster_id)
            
        actions_for_prism = actions
        print("this is action into param's branch DELETED - actions_for_prism, ", actions_for_prism)
        
        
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
        program2cluster[dst_id] = childrenIdList # this would be the skills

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

            # TODO: don't add param_name just yet
            if f"+{param_name}" not in actions[idx]:
                actions[idx] = f"{actions[idx]}+{param_name}"
            skill_id = cluster_id
            break

        if skill_id is not None:
            #actions_for_prism = cluster2children[skill_id]
            #print("this is param into action's branch - actions_for_prism, ", actions_for_prism) # this focuses on the very cluster that we are looking at

            actions_for_prism = [namify_parameterized_action(action_id) for action_id in cluster2children[skill_id]]
            print("this is param into action's branch - actions_for_prism, ", actions_for_prism)

            # # Write to prism
            # base_folder = Path.cwd() / "grab-model-checking" / "prisms"
            # out_folder = out_folder = base_folder / skill_id  
            # out_folder.mkdir(parents=True, exist_ok=True)      
            # out_file   = write_prism(actions_for_prism, out_folder)
            # print("prism written with params")
        
    print("this is the param version of cluster2children, ", cluster2children)
    print("this is program2cluster," ,program2cluster)

    
    # # LTL model checking
    # ltl_file = Path.cwd() / "grab-model-checking" / "ltls.txt"
    # with open(ltl_file, "r") as f:
    #     for line in f:
    #         formula = line.strip()
    #         prism_program = stormpy.parse_prism_program(out_file) #noticed that when parentId don't match, prism file is just not written at all.
    #         prism_model = stormpy.build_model(prism_program)
    #         properties = stormpy.parse_properties(formula, prism_program)
    #         result = stormpy.model_checking(prism_model, properties[0]).at(0)
    #         print("LTL result:", formula, "→", result)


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

            program_id   = programTypeData[0]["id"]  
            skill_ids    = programTypeData[0]["properties"]["children"]
            lst = program2cluster[program_id]
            for sid in skill_ids:
                if sid not in lst:
                    lst.append(sid)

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

        build_model(true_src_id, src_name, dst_id, dst_idx_to_mother, childrenIdList)

        return jsonify({"status": "added"}), 200
    
    elif op == "delete":
        print("thing deleted!")  
        deleted_thing = data.get("data")
        deleted_from_parentId = data.get("parentId")
        #print("printing data 'the thing that got deleted', ", deleted_thing)
        #print("printing deleted_from_parentId for context - rely on this? ", deleted_from_parentId)

        deleted_thing_id = deleted_thing["id"]
        revise_model(deleted_thing_id, deleted_from_parentId)
        
        return jsonify({"status": "deleted"}), 200

    elif op == "battery":
        level = data.get("level")
        value = data.get("value")
        print("level and value changed, ", level, value)
        handle_battery(level, value)

        return jsonify({"status": "deleted"}), 200


if __name__ == "__main__":
    # app.run(port=5000) <-uncomment this when you are only using Flask-React
    app.run(host="0.0.0.0", port=5000, debug=True)

