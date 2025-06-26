from flask import Flask, request, jsonify, Response
from flask_cors import CORS
import json
import re
import os, itertools
from pathlib import Path
import ast, sys
from datetime import datetime


#from tulip.interfaces import stormpy as stormpy_int
import stormpy

app = Flask(__name__)
CORS(app)

last_program_data = None; last_source_data = None; last_dest_data = None
childrenIdList = None

states = set(); transitions = set(); labels = list()
actions_list = list()


HEADER_PATH = "prism_header.txt"
FOOTER_PATH = "prism_footer.txt"

#ID to real name mapping (only for actions because parameters will be called verbatim using sourceName)
ID2NAME = {
    "locationType": "From",
    "toLocationType": "To",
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
    return f"\t[{action}_{idx}] {guard} -> {' & '.join(updates)};"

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

def rebuild_and_check_model(childrenIdList):
    global actions_list

    childrenNameList = []
    for childId in childrenIdList:
        prefix = next((key for key in ID2NAME if childId.startswith(key)), None)
        childrenNameList.append(ID2NAME.get(prefix, f"UNKNOWN:{childId}"))

    build_mdp(childrenNameList) # this will update states/transitions/labels for debugging purposes!

    actions_list = refresh_from_children(childrenNameList)

    # Rebuild transitions and write PRISM
    out_folder = Path.cwd() / "gripper-model-checking" / "prisms"
    out_file   = write_prism(actions_list, out_folder)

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
    if last_program_data:
        programTypeData = [value for (key,value) in last_program_data.items() if key.startswith("program")]
        #print("programTypeData, ", programTypeData)
        childrenIdList = programTypeData[0]["properties"]["children"]
        print("childrenIDList, ", childrenIdList)

    rebuild_and_check_model(childrenIdList)
    return jsonify({"status": "stored"})

# @app.route("/receive_source_dest", methods = ["POST"])
# def receive_source_dest():
#     global last_source_data
#     global last_dest_data
#     global childrenIdList
#     global last_program_data
#     global actions_list

#     #actions_list = list() #okay it shouldn't be here, because this doesn't stack anything up.

#     payload = request.get_json()
#     last_source_data = payload.get("sourceInfo")
#     last_dest_data = payload.get("destInfo")

#     sourceName = last_source_data["data"]["name"]
#     destTypename = last_dest_data["parentId"]
#     destName = re.match(r'^[^-]+', destTypename).group()
#     print("sourceName, ", sourceName)
#     print("destName, ", destName)


#     #print("how does childrenIDList look like, ",childrenIdList)

#     childrenNameList = []
#     for childId in childrenIdList:
#         prefix = next((key for key in ID2NAME if childId.startswith(key)), None)

#         if prefix is not None:
#             childrenNameList.append(ID2NAME[prefix])
#         else:
#             childrenNameList.append(f"UNKNOWN:{childId}")

#     if destName != "program":
#         # this means that relabeling with parameters is needed

#         try:
#             # locate the index of the parent block
#             idx = next(i for i, cid in enumerate(childrenIdList) if cid.startswith(destName))
#         except StopIteration:
#             return jsonify({"error": "parent action not found"}), 400

#         # Build a parameterized label, e.g. "Open Gripper (Delivery Object)"
#         new_label = parameterize_transition(idx, sourceName)
#         #print("parameterized edge:", new_label)
#         #print("parameterized mdp built transitions, ", transitions)
#     else:
#         build_mdp(childrenNameList)
#         #print("new mdp built transitions, ", transitions)
    
#     print("Transition system: ", states, transitions)
#     print("Labels: ",labels)




#     actions_list = refresh_from_children(childrenNameList)
#     print("actions_list, ", actions_list) #this has to update even after deletion!

#     # This version does not work with parameters, and because the parameters need not be used (for now)
#     # action_name = sourceName.lower().replace(' ', '_').replace('(', '').replace(')', '')
#     # actions_list.append(action_name)

#     out_folder = Path.cwd() / "gripper-model-checking" / "prisms"
#     out_file = write_prism(actions_list, out_folder) # this is the prism filename with full path

#     if len(actions_list) == 1:
#         print("*") # only having one actions don't trigger model checking
#     else:
#         ltl_file_full_path = Path.cwd() / "gripper-model-checking" / "ltls.txt"
#         with open(ltl_file_full_path, "r") as f:
#             for line in f:
#                 cleaned_line = line.rstrip()

#                 formula = cleaned_line

#                 prism_program = stormpy.parse_prism_program(out_file)
#                 prism_model = stormpy.build_model(prism_program)
#                 properties = stormpy.parse_properties(formula, prism_program)
#                 result = stormpy.model_checking(prism_model, properties[0]).at(0)
#                 print(result)
#         # TODO: here, logic on checking all gripper-related ltl results should be implemented













#     # # Run test one by one
#     # #prism_folder_path = os.path.join(os.getcwd(), "model-checking-test")
#     # prism_folder_path = os.path.join(os.path.dirname(__file__), "model-checking-test")

#     # # david's prism file testing
#     # formulad = 'P>=1 [ G( !( "robotSpeaking" & !("humanSpeaking") ) | X("humanSpeaking") ) ]'

#     # formula_two_opens = 'P>=1 [ G ( !("issued_open")  |  X (!"issued_open") ) ]'
#     # '''
#     # Formula explanations:
#     # 1) precedence: At all times, gripper should open before it closes
#     # 2) resolution: At all times, when a gripper opens, it should eventually close
#     # 3) pairing up(?): At all times, a gripper cannot open twice in a row
#     # '''
#     # formula1 = 'P>=1 [ (!"close_gripper_complete") U "open_gripper_complete" ]'
#     # formula2 = 'P>=1 [ G ((!"open_gripper_complete") | F "close_gripper_complete" ) ]'
#     # formula3 = 'P>=1 [G( (!"open_gripper_complete") | X((!"open_gripper_complete") U "close_gripper_complete") )]'

#     # prism_file_name = "correct_simple_gripper.prism" # change file name here
#     # full_prism_file_path = os.path.join(prism_folder_path, prism_file_name)
#     # prism_program = stormpy.parse_prism_program(full_prism_file_path)
#     # prism_model = stormpy.build_model(prism_program)
#     # properties = stormpy.parse_properties(formula_two_opens, prism_program)
#     # print(properties)
#     # result = stormpy.model_checking(prism_model, properties[0]).at(0)
#     # print(result)

#     #print(prism_program)

#     #prism_model = stormpy_int.to_tulip_transys(full_prism_file_path)

#     # out_path = os.path.join(prism_folder_path, "results.txt")
#     # print("print prism_model, ", prism_model)
#     # result1 = stormpy_int.model_checking(prism_model, formulad, out_path)
#     # print("result1, ",result1)
#     # initial_state = prism_model.states.initial
#     # state = list(initial_state)[0]; input_dict = {}
#     # pair1 = result1.get_state_input_output_pair(state, input_dict)
#     # print("verdict 1 ", pair1.output_dict["probability"])

#     # result2 = stormpy_int.model_checking(prism_model, formula2, out_path)
#     # print("result2, ",result2)
#     # initial_state = prism_model.states.initial
#     # state = list(initial_state)[0]; input_dict = {}
#     # pair2 = result2.get_state_input_output_pair(state, input_dict)
#     # print("verdict 2 ", pair2.output_dict["probability"])

#     # result3 = stormpy_int.model_checking(prism_model, formula3, out_path)
#     # print("result3, ",result3)
#     # initial_state = prism_model.states.initial
#     # state = list(initial_state)[0]; input_dict = {}
#     # pair3 = result3.get_state_input_output_pair(state, input_dict)
#     # print("verdict 3 ", pair3.output_dict["probability"])


#     # Run tests in batches
#     # prism_folder_path = os.path.join(os.getcwd(), "model-checking-test")
#     # prism_file_name_list = sorted(os.path.listdir(prism_folder_path))
#     # for prism_file_name in prism_file_name_list:
#     #     full_prism_file_path = os.path.join(prism_folder_path, prism_file_name)

#     #     prism_model = stormpy_int.to_tulip_transys(full_prism_file_path)
#     #     formula = "P>=1 [ ( ! close_gripper_complete U open_gripper_complete ) & F close_gripper_complete ]"
#     #     out_path = os.path.join("prism_folder_path", "results.txt")
#     #     result = stormpy_int.model_checking(prism_model, formula, out_path)
#     #     print("result, ",result)
#     #     initial_state = prism_model.states.initial
#     #     state = list(initial_state)[0]; input_dict = {}
#     #     pair = result.get_state_input_output_pair(state, input_dict)
#     #     print("verdict ", pair.output_dict["probability"])

#     # # step 1 - create MC from transition system
#     # init = "c0"
#     # actions = childrenNameList
#     # #mdp = _construct_mdpmc(states, transitions, init, actions)
#     return "", 204

# @app.route("/receive_source_dest", methods = ["GET"])
# def show_last_source_dest_data():
    if last_source_data is None or last_dest_data is None:
        return jsonify({"status": "no added data yet"}), 404
    src_block = json.dumps(last_source_data, indent = 2)
    dest_block = json.dumps(last_dest_data, indent = 2)
    plain_text = f"{src_block}\n{dest_block}"
    return Response(plain_text, mimetype="text/plain")

if __name__ == "__main__":
    # app.run(port=5000) <-uncomment this when you are only using Flask-React
    app.run(host="0.0.0.0", port=5000, debug=True)

