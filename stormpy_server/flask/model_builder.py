from store import *
from constants import ACTIONS, PARAM_ACCEPTING_TYPES, CLASSIFY_SYSTEM_PROMPT

from openai import OpenAI
import os

from parameterizer import parameterize
from utils import starts_with_any, namify
from model_checker import model_check_program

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
        fallbackSetId = true_src_id
        program2actions.setdefault(program_id, [])
        

        if true_src_id in program2actions[program_id]:
            program2actions[program_id].remove(true_src_id)

        # Insert at new index (whether it's new or reordered)
        program2actions[program_id].insert(dst_idx_to_mother, true_src_id)
        
        fallbackSet2fallback.setdefault(true_src_id, [])

        ui_fallback_set_update = {
        "fallbackSetId": fallbackSetId,
        "fallbacks": fallbackSet2fallback[fallbackSetId],
        "fallbackNames": {
            fid: programData.get(fid, {}).get("name", "")
            for fid in fallbackSet2fallback[fallbackSetId]
            }
        }

        print("when fallbackSet added")
        print("fallbackSetId sent to front, ", fallbackSetId)
        print("fallbackSet2fallback[fallbackSetId] sent to front, ", fallbackSet2fallback[fallbackSetId])

        model_check_needed = True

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

        print("when fallback added (for the second, third, ... time)")
        print("fallbackSetId sent to front, ", fallbackSetId)
        print("fallbackSet2fallback[fallbackSetId] sent to front, ", fallbackSet2fallback[fallbackSetId])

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

    if model_check_needed:
        for program_id, children in program2actions.items():

            # fire model checking when action/parameter addition, fallbackType reordering

            raw_list, battery20_flips, battery5_flips = parameterize(program_id)
            # print(f"\n[RAW_LIST for {program_id}]\n", raw_list)
            # print(f"\n[BATTERY20_FLIPS for {program_id}]\n", battery20_flips)
            # print(f"\n[BATTERY5_FLIPS for {program_id}]\n", battery5_flips)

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

    # 2. skill from program
    elif deleted_thing_id.startswith("skill") and deleted_from_parentId.startswith("program"):
        program_id = deleted_from_parentId

        program2actions[program_id].remove(deleted_thing_id)

       
    # 3. action from skill
    # ["actionA", "skill"]
    # skill -> ["actionB", "actionC"]

    # if remove actionB: ["actionA", "actionC"]
    # then skill -> ["actionC"]

    # if remove skill: then just print actionA straight from program

    # THIS WORKS.  test this 3 and then 2

    elif starts_with_any(deleted_thing_id, ACTIONS) and deleted_from_parentId.startswith("skill"):
        seq2actions[deleted_from_parentId].remove(deleted_thing_id)


    #4. fallbackSetType from program
    elif deleted_thing_id.startswith("fallbackSetType") and deleted_from_parentId.startswith("program"):
        program_id = deleted_from_parentId

        program2actions[program_id].remove(deleted_thing_id)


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
        

    #5. skill from fallbackType
    elif deleted_thing_id.startswith("skill") and deleted_from_parentId.startswith("fallbackType"):
        fallback2components[deleted_from_parentId].remove(deleted_thing_id)

    
    # THIS WORKS. test #5 (skill removal) and then add skill back in, then #3 (action from skill removal). add action back in.  then test #4 (fallback removal)

    #6. concurrent from program
    elif deleted_thing_id.startswith("concurrent") and deleted_from_parentId.startswith("program"):
        program_id = deleted_from_parentId
        
        program2actions[program_id].remove(deleted_thing_id)

    #7. concurrent from fallbackType
    elif deleted_thing_id.startswith("concurrent") and deleted_from_parentId.startswith("fallbackType"):
        fallback2components[deleted_from_parentId].remove(deleted_thing_id)
    
    #8. action from concurrent
    elif starts_with_any(deleted_thing_id, ACTIONS) and deleted_from_parentId.startswith("concurrent"):
        concurrent2actions[deleted_from_parentId].remove(deleted_thing_id)

    # THIS WORKS. test #8, #6 (concurrent removal) and then trigger fallback, test #7. add concurrent again, add actions, delete actions

    #9. action from fallbackType
    elif starts_with_any(deleted_thing_id, ACTIONS) and deleted_from_parentId.startswith("fallbackType"):
        fallback2components[deleted_from_parentId].remove(deleted_thing_id)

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

