from store import *
from constants import ACTIONS, PARAM_ACCEPTING_TYPES, CLASSIFY_SYSTEM_PROMPT

from openai import OpenAI
import os

from parameterizer import *
from utils import starts_with_any, namify
from model_checker import model_check_program

def get_signal_for_fallbackType(fallbackTypeId, action_signals):
    """
    Given a fallbackTypeId and a global action_signals dictionary (from parameterize),
    return the overall signal (red/yellow/green) for that fallbackType block.
    """

    actions = resolve_fallback(fallbackTypeId)  # flattened list of actions
    signal_list = []

    for a in actions:
        if isinstance(a, list):  # concurrent group 
            for sub_a in a:
                sig = action_signals.get(sub_a)
                if sig:
                    signal_list.append(sig)
                    #print("signal list, incremental, ", signal_list)

        else:
            sig = action_signals.get(a)
            if sig:
                signal_list.append(sig)

    
    if not signal_list:
        return None
    
    print("signal list, final, ", signal_list)

    if signal_list[-1] == "green":
        return "green"
    elif all(sig == "yellow" for sig in signal_list):
        return "yellow"
    elif all(sig == "red" for sig in signal_list):
        return "red"
    else:
        return "red"  # any mix of red/yellow, or incomplete resolution

# def compute_fallback_signals_for_set(fallbackSetId, action_signals):

#     fallback_ids = fallbackSet2fallback.get(fallbackSetId, [])
#     fallbackType2signal = {}

#     for fb_id in fallback_ids:
#         signal = get_signal_for_fallbackType(fb_id, action_signals)
#         fallbackType2signal[fb_id] = signal

#     return fallback_ids, fallbackType2signal

def compute_fallback_signals_for_set(fallbackSetId, action_signals):
    """
    Given a fallbackSetId and a global action_signals dictionary,
    returns:
      - fallback_ids: list of fallbackType IDs
      - fallbackType2signals: mapping fallbackTypeId -> {actionId: signal}
      - fallbackType2overallSignal: mapping fallbackTypeId -> 'green'/'yellow'/'red'
    """
    fallback_ids = fallbackSet2fallback.get(fallbackSetId, [])
    print("and so this is fallback_ids, ", fallback_ids)
    fallbackType2signals = {}
    fallbackType2overallSignal = {}

    for fb_id in fallback_ids:
        actions = resolve_fallback(fb_id)
        signal_map = {}
        signal_list = []

        print("fb_id, action_signals, actions, ", fb_id, action_signals, actions)
        # somehow at this point this is not going into isinstance(a, list)

        for a in actions:
            print("so this is a in actions, ", a)
            if isinstance(a, list):  # concurrent group # TODO_WED_MORN - yo man look at concurrent signal generation logic (battery_flip_for_concurrent)
                # currently the concurrent operation does not have 
                # depending on how acts look like: full_action_string,  tolocationtype-e7cb10c6-4def-4a6e-b099-0bf343eee343_battery charging station+new-placetype-place-b7daabbd-6e24-4b8f-9c8e-5ea22d727ad0
                print("what is a in compute_fallback_signals_for_set and is this causing empty fallbackType2signals, ", a)
                for sub_a in a:
                    print("and so what is sub_a, ", sub_a)
                    sig = action_signals.get(sub_a)
                    if sig:
                        signal_map[sub_a] = sig
                        signal_list.append(sig)
            else:
                sig = action_signals.get(a)
                if sig:
                    signal_map[a] = sig
                    signal_list.append(sig)

        fallbackType2signals[fb_id] = signal_map

        # Determine overall signal
        if not signal_list:
            overall = None
        elif signal_list[-1] == "green":
            overall = "green"
        elif all(sig == "yellow" for sig in signal_list):
            overall = "yellow"
        elif all(sig == "red" for sig in signal_list):
            overall = "red"
        else:
            overall = "red"

        fallbackType2overallSignal[fb_id] = overall

    return fallback_ids, fallbackType2signals, fallbackType2overallSignal



def build_model(true_src_id, src_name, dst_id, dst_idx_to_mother, programData):
    global program2actions, seq2actions, fallback2components, fallbackSet2fallback, concurrent2actions, action2param

    ui_fallback_set_update = None

    model_check_needed = False

    current_fallbackSetId = None; current_fallbackTypeId = None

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

        model_check_needed = True

    # CASE 3: action → skill
    elif starts_with_any(true_src_id, ACTIONS) and dst_id.startswith("skill"):
        skill_id = dst_id
        seq2actions.setdefault(skill_id, [])

        if true_src_id in seq2actions[skill_id]:
            seq2actions[skill_id].remove(true_src_id)

        seq2actions[skill_id].insert(dst_idx_to_mother, true_src_id)

        action2param.setdefault(true_src_id, "")

        model_check_needed = True

        # set current_fallbackSetId and current_fallbackId
        for fb_id, components in fallback2components.items():
            if skill_id in components:
                current_fallbackTypeId = fb_id
                for fsid, fallback_ids in fallbackSet2fallback.items():
                    if fb_id in fallback_ids:
                        current_fallbackSetId = fsid
                        break
                break

    # CASE 4: action → fallbackType
    elif starts_with_any(true_src_id, ACTIONS) and dst_id.startswith("fallbackType"):
        fallback_id = dst_id
        fallback2components.setdefault(fallback_id, [])

        if true_src_id in fallback2components[fallback_id]:
            fallback2components[fallback_id].remove(true_src_id)
        
        fallback2components[fallback_id].insert(dst_idx_to_mother, true_src_id)

        action2param.setdefault(true_src_id, "")

        model_check_needed = True

        # set current_fallbackId
        current_fallbackTypeId = fallback_id

        # set current_fallbackSetId
        for fsid, fallback_ids in fallbackSet2fallback.items():
            if fallback_id in fallback_ids:
                current_fallbackSetId = fsid
                break

    # CASE 5: skill → fallbackType
    elif true_src_id.startswith("skill") and dst_id.startswith("fallbackType"):
        fallback_id = dst_id
        fallback2components.setdefault(fallback_id, [])

        if true_src_id in fallback2components[fallback_id]:
            fallback2components[fallback_id].remove(true_src_id)

        fallback2components[fallback_id].insert(dst_idx_to_mother, true_src_id)

        # set current_fallbackId
        current_fallbackTypeId = fallback_id

        # set current_fallbackSetId
        for fsid, fallback_ids in fallbackSet2fallback.items():
            if fallback_id in fallback_ids:
                current_fallbackSetId = fsid
                break

        model_check_needed = True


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

        fallback_ids = fallbackSet2fallback[fallbackSetId]
        fallback_names = {
            fid: programData.get(fid, {}).get("name", "")
            for fid in fallback_ids
        }

        ui_fallback_set_update = {
            "fallbackSetId": fallbackSetId,
            "fallbacks": fallback_ids,
            "fallbackNames": fallback_names,
        }

        current_fallbackSetId = fallbackSetId


        #print("when fallbackSet added")
        #print("fallbackSetId sent to front, ", fallbackSetId)
        print("fallbackSet2fallback[fallbackSetId] sent to front, ", fallbackSet2fallback[fallbackSetId])

        model_check_needed = True

    # CASE 7: fallbackType -> fallbackSetType
    elif true_src_id.startswith("fallbackType") and dst_id.startswith("fallbackSetType"):
        fallbackSetId = dst_id
        fallback_id = true_src_id

        fallbackSet2fallback.setdefault(fallbackSetId, [])

        if true_src_id in fallbackSet2fallback[fallbackSetId]:
            fallbackSet2fallback[fallbackSetId].remove(true_src_id)

        fallbackSet2fallback[fallbackSetId].insert(dst_idx_to_mother, true_src_id)

        fallbackSet2fallback.setdefault(true_src_id, [])

        fallback_ids = fallbackSet2fallback[fallbackSetId]
        fallback_names = {
            fid: programData.get(fid, {}).get("name", "")
            for fid in fallback_ids
        }

        ui_fallback_set_update = {
            "fallbackSetId": fallbackSetId,
            "fallbacks": fallback_ids,
            "fallbackNames": fallback_names,
        }

        current_fallbackTypeId = fallback_id

        current_fallbackSetId = fallbackSetId

        #print("when fallback added (for the second, third, ... time)")
        #print("fallbackSetId sent to front, ", fallbackSetId)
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

        model_check_needed = True

    # CASE 9: concurrent → fallbackType
    elif true_src_id.startswith("concurrent") and dst_id.startswith("fallbackType"):
        fallback_id = dst_id
        fallback2components.setdefault(fallback_id, [])

        if true_src_id in fallback2components[fallback_id]:
            fallback2components[fallback_id].remove(true_src_id)
        fallback2components[fallback_id].insert(dst_idx_to_mother, true_src_id)

        # set current_fallbackId
        current_fallbackTypeId = fallback_id

        # set current_fallbackSetId
        for fsid, fallback_ids in fallbackSet2fallback.items():
            if fallback_id in fallback_ids:
                current_fallbackSetId = fsid
                break

        model_check_needed = True


    # CASE 10: action → concurrent
    elif starts_with_any(true_src_id, ACTIONS) and dst_id.startswith("concurrent"):
        concurrent_id = dst_id
        concurrent2actions.setdefault(concurrent_id, [])

        if true_src_id in concurrent2actions[concurrent_id]:
            concurrent2actions[concurrent_id].remove(true_src_id)
        concurrent2actions[concurrent_id].insert(dst_idx_to_mother, true_src_id)

        action2param.setdefault(true_src_id, "")

        model_check_needed = True

        # set current_fallbackSetId
        for fb_id, components in fallback2components.items():
            if concurrent_id in components:
                current_fallbackTypeId = fb_id 
                for fsid, fallback_ids in fallbackSet2fallback.items():
                    if fb_id in fallback_ids:
                        current_fallbackSetId = fsid
                        break
                break

    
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

        # set current_fallbackSetId
        for fb_id, components in fallback2components.items():

            # if action_id in components:
            #     current_fallbackTypeId = fb_id 
            #     for fsid, fallback_ids in fallbackSet2fallback.items():
            #         if fb_id in fallback_ids:
            #             current_fallbackSetId = fsid
            #             break
            #     break

            print("what is action_id here (in build - case 11), ", action_id)

            resolved = resolve_action(action_id)
            print("what is resolved here (in build - case 11), ", resolved)

            for fb_id, components in fallback2components.items():
                unfolded = []
                for c in components:
                    if c.startswith("skill"):
                        unfolded.extend(resolve_skill(c))
                    elif c.startswith("concurrent"):
                        unfolded.extend(resolve_concurrent(c))
                    else:
                        unfolded.append(resolve_action(c))  # wrap normal actions with resolve_action
                
                if resolved in unfolded:
                    current_fallbackTypeId = fb_id 
                    for fsid, fallback_ids in fallbackSet2fallback.items():
                        if fb_id in fallback_ids:
                            current_fallbackSetId = fsid
                            print("this sets current_fallbackSetId, ", current_fallbackSetId)
                            break
                    break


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
            # TODO: maybe switch parameterize and namify order

            raw_list, battery20_flips, battery5_flips, sensor_flips, action_signals_20, action_signals_5, sensor_signals = parameterize(program_id)
            #print("RAW_LIST in full parameterize, ", raw_list)


            # Build fallbackSetExecutionMap using action_signals
            fallbackSetExecutionMap = {}

            for fallbackSetId in fallbackSet2fallback:
                fallback_ids = fallbackSet2fallback[fallbackSetId]
                
                for error_type, signal_map in [("battery20Warning", action_signals_20),
                                            ("battery5Warning", action_signals_5)]:
                    for fid in fallback_ids:
                        signal = get_signal_for_fallbackType(fid, signal_map)
                        if signal == "green":
                            fallbackSetExecutionMap[fallbackSetId] = fid
                            break  # stop checking once one fallbackType succeeded
            
            print("fallbackSetExecutionMap, ", fallbackSetExecutionMap)

            
            # Parameterize again now with fallbackSetExecutionMap
            raw_list, battery20_flips, battery5_flips, sensor_flips, action_signals_20, action_signals_5, sensor_signals = parameterize(
                        program_id,
                        fallbackSetExecutionMap=fallbackSetExecutionMap
                    ) # TODO: okay this seems like a deeper issue... generating 
            
            #print("RAW_LIST after selective parameterize, ", raw_list)

            # print(f"\n[RAW_LIST for {program_id}]\n", raw_list)

            print(f"\n[BATTERY20_FLIPS for {program_id}]\n", battery20_flips)
            print(f"\n[BATTERY5_FLIPS for {program_id}]\n", battery5_flips)
            print(f"\n[SENSOR_FLIPS for {program_id}]\n", sensor_flips)


            # print("what is action_signals_20, ", action_signals_20)

            # assert len(raw_list) == len(battery20_flips)
            # assert len(raw_list) == len(battery5_flips)
            
            # assert len(battery20_flips) == len(action_signals_20)
            # assert len(battery5_flips) == len(action_signals_5)

            # namify
            prism_actions = namify(raw_list)
            print(f"\n[PRISM_LIST for {program_id}]\n", prism_actions)

            # Model check
            results = model_check_program(prism_actions, program_id, battery20_flips, battery5_flips) 


            # Fallback results signaling
            # active_error_signals = []
            # if True in battery20_flips:
            #     active_error_signals.append(("battery20Warning", action_signals_20))
            # if True in battery5_flips:
            #     active_error_signals.append(("battery5Warning", action_signals_5))

            # print("this is active_error_signals, ", active_error_signals)
            active_error_signals = {}

            # not just True but also having False means that it got resolved, so maybe do
            # if True in battery20_flips and False not in battery20_flips?
            if True in battery20_flips and False not in battery20_flips:
                fallback_ids_20, fallbackType2signals_20, fallbackType2overallSignal_20 = compute_fallback_signals_for_set(current_fallbackSetId, action_signals_20)
                active_error_signals["battery20Warning"] = {
                    "fallbackType2signals": fallbackType2signals_20,
                    "fallbackType2overallSignal": fallbackType2overallSignal_20,
                }

            if True in battery5_flips and False not in battery20_flips:
                fallback_ids_5, fallbackType2signals_5, fallbackType2overallSignal_5= compute_fallback_signals_for_set(current_fallbackSetId, action_signals_5)
                active_error_signals["battery5Warning"] = {
                    "fallbackType2signals": fallbackType2signals_5,
                    "fallbackType2overallSignal": fallbackType2overallSignal_5,
                }

            if True in sensor_flips and False not in sensor_flips:
                fallback_ids_sensor, fallbackType2signals_sensor, fallbackType2overallSignal_sensor= compute_fallback_signals_for_set(current_fallbackSetId, sensor_signals)
                active_error_signals["sensorWarning"] = {
                    "fallbackType2signals": fallbackType2signals_sensor,
                    "fallbackType2overallSignal": fallbackType2overallSignal_sensor,
                }

            print("this is active_error_signals, ", active_error_signals) # the if True ones are making it empty in the middle (when N)


            fallbackset_signal_updates = []

            if current_fallbackSetId:
                fallback_ids = fallbackSet2fallback.get(current_fallbackSetId, [])
                # for fid in fallback_ids:
                #     print(programData.get(fid))
                #     break
                fallback_names = [
                        programData.get(fid, {}).get("name", "")
                        for fid in fallback_ids
                ]
                
                fallbackSet_name = programData.get(current_fallbackSetId).get("name","")
                
                for error_type, signal_bundle in active_error_signals.items():
                    #_, fallbackType2signal = compute_fallback_signals_for_set(current_fallbackSetId, signal_map)
                    #print("this is fallbackType2signal, ", fallbackType2signal)

                    fallbackType2signal = signal_bundle["fallbackType2overallSignal"]
                    fallbackset_signal_updates.append({
                        "fallbackSetId": current_fallbackSetId,
                        "fallbackSetName": fallbackSet_name,
                        "errorType": error_type,
                        "fallbacks": fallback_ids,
                        "fallbackNames": fallback_names,
                        "actionSignals": fallbackType2signal
                    })

                results["fallbackSetSignals"] = fallbackset_signal_updates

            if current_fallbackTypeId:
                results["currentFallbackTypeId"] = current_fallbackTypeId

            return results
        
    return {
        "violations": [],
        "clean": False, # differentiate from model checked ones
        "charge_pending": False,
        "fallbackSetSignals": [],
        "currentFallbackTypeId": ""
    }
       

def revise_model(deleted_thing_id, deleted_from_parentId, programData):
    global program2actions, seq2actions, fallback2components, fallbackSet2fallback, concurrent2actions, action2param

    ui_fallback_set_update = None
    
    current_fallbackSetId = None; current_fallbackTypeId = None

    fallbackSet2fallback.clear()
    for obj_id, obj in programData.items():
        if obj.get("type", "").startswith("fallbackSetType"):
            fallbackSet2fallback[obj_id] = []
            for child_id in obj.get("properties", {}).get("children", []):
                if child_id in programData and programData[child_id]["type"].startswith("fallbackType"):
                    fallbackSet2fallback[obj_id].append(child_id)


    # CASE 1: action from program
    if starts_with_any(deleted_thing_id, ACTIONS) and deleted_from_parentId.startswith("program"):
        program_id = deleted_from_parentId

        program2actions[program_id].remove(deleted_thing_id)


    # CASE 2: skill from program
    elif deleted_thing_id.startswith("skill") and deleted_from_parentId.startswith("program"):
        program_id = deleted_from_parentId
        skill_id = deleted_thing_id

        program2actions[program_id].remove(deleted_thing_id)

       
    # CASE 3: action from skill

    # ["actionA", "skill"]
    # skill -> ["actionB", "actionC"]

    # if remove actionB: ["actionA", "actionC"]
    # then skill -> ["actionC"]

    # if remove skill: then just print actionA straight from program

    # THIS WORKS.  test this 3 and then 2
    elif starts_with_any(deleted_thing_id, ACTIONS) and deleted_from_parentId.startswith("skill"):
        seq2actions[deleted_from_parentId].remove(deleted_thing_id)

        skill_id = deleted_from_parentId

        # get current_fallbackSetId and current_fallbackTypeId
        for fb_id, components in fallback2components.items():
            if skill_id in components:
                current_fallbackTypeId = fb_id 
                for fsid, fallback_ids in fallbackSet2fallback.items():
                    if fb_id in fallback_ids:
                        current_fallbackSetId = fsid
                        break
                break


    # CASE 4: action from fallbackType
    elif starts_with_any(deleted_thing_id, ACTIONS) and deleted_from_parentId.startswith("fallbackType"):
        fallback_id = deleted_from_parentId
        fallback2components[deleted_from_parentId].remove(deleted_thing_id)

        # get current_fallbackTypeId:
        current_fallbackTypeId = fallback_id

        # get current_fallbackSetId
        for fsid, fallback_ids in fallbackSet2fallback.items():
            if fallback_id in fallback_ids:
                current_fallbackSetId = fsid
                break

    # CASE 5: skill from fallbackType
    elif deleted_thing_id.startswith("skill") and deleted_from_parentId.startswith("fallbackType"):
        fallback_id = deleted_from_parentId
        fallback2components[deleted_from_parentId].remove(deleted_thing_id)

        # get current_fallbackTypeId:
        current_fallbackTypeId = fallback_id

        # get current_fallbackSetId
        for fsid, fallback_ids in fallbackSet2fallback.items():
            if fallback_id in fallback_ids:
                current_fallbackSetId = fsid
                break

    
    # THIS WORKS. test #5 (skill removal) and then add skill back in, then #3 (action from skill removal). add action back in.  then test #4 (fallback removal)

    # CASE 6: fallbackSetType from program
    elif deleted_thing_id.startswith("fallbackSetType") and deleted_from_parentId.startswith("program"):
        program_id = deleted_from_parentId

        program2actions[program_id].remove(deleted_thing_id)

        current_fallbackSetId = deleted_thing_id


    # CASE 7: fallbackType from fallbackSetType
    elif deleted_thing_id.startswith("fallbackType") and deleted_from_parentId.startswith("fallbackSetType"):
        fallbackSet2fallback[deleted_from_parentId].remove(deleted_thing_id)

        current_fallbackTypeId = deleted_thing_id
        current_fallbackSetId = deleted_from_parentId

        ui_fallback_set_update = {
        "fallbackSetId": deleted_from_parentId,
        "fallbacks": fallbackSet2fallback[deleted_thing_id],
        "fallbackNames": {
            fid: programData.get(fid, {}).get("name", "")
            for fid in fallbackSet2fallback[deleted_from_parentId]
            }
        }
        

    # CASE 8: concurrent from program
    elif deleted_thing_id.startswith("concurrent") and deleted_from_parentId.startswith("program"):
        program_id = deleted_from_parentId
        
        program2actions[program_id].remove(deleted_thing_id)


    # CASE 9: concurrent from fallbackType
    elif deleted_thing_id.startswith("concurrent") and deleted_from_parentId.startswith("fallbackType"):
        fallback_id = deleted_from_parentId

        fallback2components[deleted_from_parentId].remove(deleted_thing_id)

        # get current_fallbackTypeId
        current_fallbackTypeId = fallback_id

        # get current_fallbackSetId
        for fsid, fallback_ids in fallbackSet2fallback.items():
            if fallback_id in fallback_ids:
                current_fallbackSetId = fsid
                break
    
    # CASE 10: action from concurrent
    elif starts_with_any(deleted_thing_id, ACTIONS) and deleted_from_parentId.startswith("concurrent"):
        concurrent_id = deleted_from_parentId
        concurrent2actions[deleted_from_parentId].remove(deleted_thing_id)

        # get current_fallbackSetId and current_fallbackTypeId
        for fb_id, components in fallback2components.items():
            if concurrent_id in components:
                current_fallbackTypeId = fb_id 
                for fsid, fallback_ids in fallbackSet2fallback.items():
                    if fb_id in fallback_ids:
                        current_fallbackSetId = fsid
                        break
                break

    # THIS WORKS. test #8, #6 (concurrent removal) and then trigger fallback, test #7. add concurrent again, add actions, delete actions

    
    # CASE 11: param out of action
    elif any(deleted_from_parentId.startswith(t) for t in PARAM_ACCEPTING_TYPES):
        action2param[deleted_from_parentId] = ""

        action_id = deleted_from_parentId

        # get current_fallbackSetId and current_fallbackTypeId
        for fb_id, components in fallback2components.items():
            if action_id in components:
                current_fallbackTypeId = fb_id
                for fsid, fallback_ids in fallbackSet2fallback.items():
                    if fb_id in fallback_ids:
                        current_fallbackSetId = fsid
                        break
                break

    for program_id, _ in program2actions.items():

        raw_list, battery20_flips, battery5_flips, sensor_flips, action_signals_20, action_signals_5, sensor_signals = parameterize(program_id)
        
        
        # Build fallbackSetExecutionMap using action_signals
        fallbackSetExecutionMap = {}

        for fallbackSetId in fallbackSet2fallback:
            fallback_ids = fallbackSet2fallback[fallbackSetId]
            
            for error_type, signal_map in [("battery20Warning", action_signals_20),
                                        ("battery5Warning", action_signals_5),
                                        ("sensorWarning", sensor_signals)]:
                for fid in fallback_ids:
                    signal = get_signal_for_fallbackType(fid, signal_map)
                    if signal == "green":
                        fallbackSetExecutionMap[fallbackSetId] = fid
                        break  # stop checking once one fallbackType succeeded
        
        #print("fallbackSetExecutionMap, ", fallbackSetExecutionMap)

        # Parameterize again now with fallbackSetExecutionMap
        raw_list, battery20_flips, battery5_flips, sensor_flips, action_signals_20, action_signals_5, sensor_signals = parameterize(
                    program_id,
                    fallbackSetExecutionMap=fallbackSetExecutionMap
                )
        
        #print(f"\n[RAW_LIST for {program_id}]\n", raw_list)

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
        results = model_check_program(prism_actions, program_id) # model check applies to all cases when deletion

        active_error_signals = []
        # not just True but also having False means that it got resolved, so maybe do
            # if True in battery20_flips and False not in battery20_flips?
        if True in battery20_flips and False not in battery20_flips:
            active_error_signals.append(("battery20Warning", action_signals_20))
        if True in battery5_flips and False not in battery5_flips:
            active_error_signals.append(("battery5Warning", action_signals_5))

        if True in sensor_flips and False not in sensor_flips:
            active_error_signals.append(("sensorWarning", sensor_signals))

        fallbackset_signal_updates = []

        if current_fallbackSetId:
            fallback_ids = fallbackSet2fallback.get(current_fallbackSetId, [])
            fallback_names = [
                programData.get(fid, {}).get("name", "")
                for fid in fallback_ids
            ]
            fallbackSet_name = programData.get(current_fallbackSetId).get("name","")

            for error_type, signal_map in active_error_signals:
                _, fallbackType2signal = compute_fallback_signals_for_set(current_fallbackSetId, signal_map)
                #print("this is fallbackType2signal (deletion path), ", fallbackType2signal)

                fallbackset_signal_updates.append({
                    "fallbackSetId": current_fallbackSetId,
                    "fallbackSetName": fallbackSet_name,
                    "errorType": error_type,
                    "fallbacks": fallback_ids,
                    "fallbackNames": fallback_names,
                    "actionSignals": fallbackType2signal
                })

            results["fallbackSetSignals"] = fallbackset_signal_updates

        if current_fallbackTypeId:
            results["currentFallbackTypeId"] = current_fallbackTypeId

        return results


    #NOW. in sequential move forward - 1 grid + (in fallback) concurrent-say-stop, sequential-grab-object, remove object, add one more action and a parameter
    
    return {
    "violations": [],
    "clean": False, # differentiate from model checking case
    "charge_pending": False,
    "fallbackSetSignals": [],
    "currentFallbackTypeId": ""
    }

