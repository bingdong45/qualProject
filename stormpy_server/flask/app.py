from flask import Flask, request, jsonify
from flask_cors import CORS

from model_builder import *

import store

from constants import *

import os

app = Flask(__name__)

CORS(
    app,
    resources={r"/receive_*": {"origins": "http://localhost:5173"},
               r"/classify_speech": {"origins": "http://localhost:5173"},},
    supports_credentials=True,           # if you ever send cookies/Authorization
    allow_headers=["Content-Type"], 
)


full_template_file_path = os.path.join(os.getcwd(), "programIdTemplates.txt")
with open(full_template_file_path, "r") as file:
    # Read each line, strip newline characters, and add to a set
    programDataIdList = {line.strip() for line in file}


# Main function 3
def handle_battery(level, value):
    #global battery20Warning, battery5Warning

    value = bool(value)

    if level == 20:
        store.battery20Warning = value
    elif level == 5:
        store.battery5Warning = value

    # return {
    # "fallbackSetId": fallbackSetId,
    # "fallbacks": fallbackSet2fallback[fallbackSetId]}
    return {
    "violations": [],
    "clean": False, # differentiate from model checking case + should also send so that "undefined" is not overriden by True/False
    "charge_pending": False,
    "fallbackSetSignals": [],
    "currentFallbackTypeId": ""
    }

# Main function 4
def handle_sensor(signal):
    #global sensorErrorSignalActive

    signal = bool(signal)

    if signal:
        store.sensorErrorSignalActive = True
    else:
        store.sensorErrorSignalActive = False

    # if level == 20:
    #     battery20Warning = value
    # elif level == 5:
    #     battery5Warning = value

    # return {
    # "fallbackSetId": fallbackSetId,
    # "fallbacks": fallbackSet2fallback[fallbackSetId]}
    return {
    "violations": [],
    "clean": False, # differentiate from model checking case + should also send so that "undefined" is not overriden by True/False
    "charge_pending": False,
    "fallbackSetSignals": [],
    "currentFallbackTypeId": ""
    }

# Main function 5
def handle_person_block(signal):

    signal = bool(signal)

    if signal:
        store.personblockErrorSignalActive = True
    else:
        store.personblockErrorSignalActive = False

    return {
    "violations": [],
    "clean": False, # differentiate from model checking case + should also send so that "undefined" is not overriden by True/False
    "charge_pending": False,
    "fallbackSetSignals": [],
    "currentFallbackTypeId": ""
    }

# Main function 6
def handle_heavy(signal):

    signal = bool(signal)

    if signal:
        store.heavyErrorSignalActive = True
    else:
        store.heavyErrorSignalActive = False

    return {
    "violations": [],
    "clean": False, # differentiate from model checking case + should also send so that "undefined" is not overriden by True/False
    "charge_pending": False,
    "fallbackSetSignals": [],
    "currentFallbackTypeId": ""
    }

# Main function 7
def handle_cart_block(signal):

    signal = bool(signal)

    if signal:
        store.cartblockErrorSignalActive = True
    else:
        store.cartblockErrorSignalActive = False

    return {
    "violations": [],
    "clean": False, # differentiate from model checking case + should also send so that "undefined" is not overriden by True/False
    "charge_pending": False,
    "fallbackSetSignals": [],
    "currentFallbackTypeId": ""
    }

# Main function 8
def handle_package_block(signal):

    signal = bool(signal)

    if signal:
        store.packageblockErrorSignalActive = True
    else:
        store.packageblockErrorSignalActive = False

    return {
    "violations": [],
    "clean": False, # differentiate from model checking case + should also send so that "undefined" is not overriden by True/False
    "charge_pending": False,
    "fallbackSetSignals": [],
    "currentFallbackTypeId": ""
    }
 
@app.route("/classify_speech", methods=["POST"])
def classify_speech():
    data = request.get_json()
    speech = data.get("speech")

    c_client = OpenAI(api_key=os.getenv("OPENAI_API_KEY"))

    c_messages = [
                {"role": "system", "content": CLASSIFY_SYSTEM_PROMPT},
                {
                    "role": "user",
                    "content": (
                        f"Speech: {speech}\n"
                        "Category:"
                    ),
                },
            ]
    
    c_reply = c_client.chat.completions.create(
                model="gpt-4o-mini",
                messages=c_messages,
                temperature=0.2,
            )
    
    speech_classification = c_reply.choices[0].message.content.strip()

    return jsonify({"classification": speech_classification})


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
            print("and this is the thing added", true_src_id) 

            store.true_src_id = true_src_id

        src_name = sourceInfo["data"]["name"]        # e.g.  "Kitchen"

        store.src_name = src_name

        dst_id = destInfo["parentId"] 

        store.dst_id = dst_id

        dst_idx_to_mother = destInfo.get("idx", 0) # this is important because actions can switch places
        #print("what is dst_idx_to_mother, ", dst_idx_to_mother)

        store.dst_idx_to_mother = dst_idx_to_mother

        store.last_program_data = last_program_data


        ltl_results = build_model(store.true_src_id, store.src_name, store.dst_id, store.dst_idx_to_mother, store.last_program_data)
        #print("ltl_results, ", ltl_results)


        return jsonify({"status": "added", **ltl_results}), 200

    
    elif op == "delete":
        print("thing deleted!")  
        deleted_thing = data.get("data")
        deleted_from_parentId = data.get("parentId")
        last_program_data = data.get("programData")

        deleted_thing_id = deleted_thing["id"]
        #print("what is deleted_thing_id, ", deleted_thing_id)
        ltl_results = revise_model(deleted_thing_id, deleted_from_parentId, last_program_data)
        
        return jsonify({"status": "deleted", **ltl_results}), 200


    elif op == "battery":
        level = data.get("level")
        value = data.get("value")
        print("level and value changed, ", level, value)

        handle_battery(level, value)

        print("this changed store.battery5Warning to (this last one should be True), ", store.battery5Warning)

        if store.last_program_data:
            results = build_model(
                store.true_src_id,
                store.src_name,
                store.dst_id,
                store.dst_idx_to_mother,
                store.last_program_data
            )
            return jsonify({"status": "battery", **results}), 200
        else:
            return jsonify({"status": "battery", "note": "No program context available", "fallbackSetSignals": []}), 200
        #return jsonify({"status": "battery", **fallback_info}), 200

    elif op == "scenario2_error":
        signal = data.get("value")  
        print("signal for sensor error - scenario2", signal)

        handle_sensor(signal)

        print("this should have changed, ", store.sensorErrorSignalActive)

        return jsonify({"status": "scenario2_error"}), 200

    elif op == "scenario3_error":
        signal = data.get("value")  
        print("signal for person block error - scenario3", signal)

        handle_person_block(signal)

        print("this should have changed, scenario 3, ", store.personblockErrorSignalActive)
        return jsonify({"status": "scenario3_error"}), 200
    
    elif op == "scenario4_error":
        signal = data.get("value")  
        print("signal for too heavy error - scenario4", signal)

        handle_heavy(signal)

        print("this should have changed, scenario 4, ", store.heavyErrorSignalActive)


        return jsonify({"status": "scenario4_error"}), 200
    
    elif op == "scenario5_cartblock":
        signal = data.get("value")
        print("signal for cart block error - scenario5", signal)

        handle_cart_block(signal)

        print("this should have changed, scenario 5_cartblock, ", store.cartblockErrorSignalActive)

        return jsonify({"status": "scenario5_cartblock"}), 200

    elif op == "scenario5_packageblock":
        signal = data.get("value")
        print("signal for package block error - scenario5", signal)

        handle_package_block(signal)

        print("this should have changed, scenario 5_packageblock, ", store.packageblockErrorSignalActive)
        
        return jsonify({"status": "scenario5_packageblock"}), 200

    

if __name__ == "__main__":
    # app.run(port=5000) <-uncomment this when you are only using Flask-React
    app.run(host="0.0.0.0", port=5000, debug=True)

