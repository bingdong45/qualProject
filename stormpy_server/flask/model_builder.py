from store import *
from constants import ACTIONS, PARAM_ACCEPTING_TYPES, CLASSIFY_SYSTEM_PROMPT

from openai import OpenAI
import os

from datetime import datetime
from pathlib import Path

from parameterizer import *
from prism_writer import *

from utils import starts_with_any, namify
from model_checker import model_check_program

program2prism_actions = dict() # {"program-484" : [action1, action2, ...]}
program2battery20Warning = dict() # {"program-484": [None, True, ...]}
program2battery5Warning = dict() 
program2sensorWarning = dict()
program2personBlockWarning = dict()
program2HeavyWarning = dict()
program2cartBlockWarning = dict()
program2packageBlockWarning = dict()

def build_model(true_src_id, src_name, dst_id, dst_idx_to_mother, programData):
    global program2actions, seq2actions, fallback2components, fallbackSet2fallback, concurrent2actions, action2param, action2fallbackSet

    global program2prism_actions, program2battery20Warning, program2battery5Warning, program2sensorWarning, program2personBlockWarning

    global program2HeavyWarning, program2cartBlockWarning, program2packageBlockWarning

    current_fallbackSetId = None; current_fallbackTypeId = None

    current_programId = None

    param_classification = None

    fallbackSet = None; fallback = None


    # Reset fallbackSet2fallback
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
            reorder_happened = True
            program2actions[program_id].remove(true_src_id)
        program2actions[program_id].insert(dst_idx_to_mother, true_src_id)

        action2param.setdefault(true_src_id, "")

        current_programId = program_id
    
    # CASE 2: skill → program
    elif true_src_id.startswith("skill") and dst_id.startswith("program"):
        program_id = dst_id
        program2actions.setdefault(program_id, [])

        if true_src_id in program2actions[program_id]:
            program2actions[program_id].remove(true_src_id)
        else:
            seq2actions[true_src_id] = []

        program2actions[program_id].insert(dst_idx_to_mother, true_src_id)

        # set current programId
        current_programId = program_id

    # CASE 3: action → skill
    elif starts_with_any(true_src_id, ACTIONS) and dst_id.startswith("skill"):
        skill_id = dst_id
        seq2actions.setdefault(skill_id, [])

        if true_src_id in seq2actions[skill_id]:
            seq2actions[skill_id].remove(true_src_id)

        seq2actions[skill_id].insert(dst_idx_to_mother, true_src_id)

        action2param.setdefault(true_src_id, "")

        # set current_fallbackSetId and current_fallbackId
        for fb_id, components in fallback2components.items():
            if skill_id in components:
                current_fallbackTypeId = fb_id
                for fsid, fallback_ids in fallbackSet2fallback.items():
                    if fb_id in fallback_ids:
                        current_fallbackSetId = fsid
                        # add into action2fallbackSet
                        add_action2fallbackSet_mapping(current_fallbackSetId, true_src_id)

                        break
                break

        # set current_programId
        for pid, items in program2actions.items():
            if skill_id in items:
                current_programId = pid
                break

    # CASE 4: action → fallbackType
    elif starts_with_any(true_src_id, ACTIONS) and dst_id.startswith("fallbackType"):
        fallback_id = dst_id
        fallback2components.setdefault(fallback_id, [])

        if true_src_id in fallback2components[fallback_id]:
            fallback2components[fallback_id].remove(true_src_id)
        
        fallback2components[fallback_id].insert(dst_idx_to_mother, true_src_id)

        action2param.setdefault(true_src_id, "")

        # set current_fallbackId
        current_fallbackTypeId = fallback_id

        # set current_fallbackSetId
        for fsid, fallback_ids in fallbackSet2fallback.items():
            if fallback_id in fallback_ids:
                current_fallbackSetId = fsid
                add_action2fallbackSet_mapping(current_fallbackSetId, true_src_id)
                break

        # set current_programId
        # 1) it could be fallbackType -> fallbackSetType -> programType
        # OR 2) it could be fallbackType -> programType
        if current_fallbackSetId:
            for pid, items in program2actions.items():
                if current_fallbackSetId in items:
                    current_programId = pid
                    break
        else:
            for pid, items in program2actions.items():
                if fallback_id in items:
                    current_programId = pid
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
                add_action2fallbackSet_mapping(current_fallbackSetId, true_src_id)
                break

        # set current_programId
        # 1) it could be fallbackType -> fallbackSetType -> programType
        # OR 2) it could be fallbackType -> programType (though unlikely)
        if current_fallbackSetId:
            for pid, items in program2actions.items():
                if current_fallbackSetId in items:
                    current_programId = pid
                    break
        else:
            for pid, items in program2actions.items():
                if fallback_id in items:
                    current_programId = pid
                    break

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

        current_fallbackSetId = fallbackSetId

        add_action2fallbackSet_mapping(current_fallbackSetId, true_src_id)

        print("fallbackSetId sent to front, ", fallbackSetId)
        print("fallbackSet2fallback[fallbackSetId] sent to front (case 6 - set added to program), ", fallbackSet2fallback[fallbackSetId])


        # set current_programId
        current_programId = program_id

        fallbackSet = True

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

        current_fallbackTypeId = fallback_id

        current_fallbackSetId = fallbackSetId
        add_action2fallbackSet_mapping(current_fallbackSetId, true_src_id)

        #print("when fallback added (for the second, third, ... time)")
        print("fallbackSetId sent to front, ", fallbackSetId)
        print("fallbackSet2fallback[fallbackSetId] sent to front (case 7 - type added to set), ", fallbackSet2fallback[fallbackSetId])


        # set current_programId
        for pid, items in program2actions.items():
            if current_fallbackSetId in items:
                current_programId = pid
                break

        fallback = True

    # CASE 8: concurrent → program
    # TEST applying the model_check_needed logic
    elif true_src_id.startswith("concurrent") and dst_id.startswith("program"):
        program_id = dst_id
        program2actions.setdefault(program_id, [])

        if true_src_id in program2actions[program_id]:
            program2actions[program_id].remove(true_src_id)
        program2actions[program_id].insert(dst_idx_to_mother, true_src_id)

        concurrent2actions.setdefault(true_src_id, [])


        # set current_programId
        current_programId = program_id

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
                add_action2fallbackSet_mapping(current_fallbackSetId, true_src_id)
                break

        # set current_programId
        # 1) it could be fallbackType -> fallbackSetType -> programType
        # OR 2) it could be fallbackType -> programType (though unlikely)
        if current_fallbackSetId:
            for pid, items in program2actions.items():
                if current_fallbackSetId in items:
                    current_programId = pid
                    break
        else:
            for pid, items in program2actions.items():
                if fallback_id in items:
                    current_programId = pid
                    break

    # CASE 10: action → concurrent
    elif starts_with_any(true_src_id, ACTIONS) and dst_id.startswith("concurrent"):
        concurrent_id = dst_id
        concurrent2actions.setdefault(concurrent_id, [])

        if true_src_id in concurrent2actions[concurrent_id]:
            concurrent2actions[concurrent_id].remove(true_src_id)
        concurrent2actions[concurrent_id].insert(dst_idx_to_mother, true_src_id)

        action2param.setdefault(true_src_id, "")

        # set current_fallbackSetId
        for fb_id, components in fallback2components.items():
            if concurrent_id in components:
                # set current_fallbackId
                current_fallbackTypeId = fb_id 
                for fsid, fallback_ids in fallbackSet2fallback.items():
                    if fb_id in fallback_ids:
                        current_fallbackSetId = fsid
                        add_action2fallbackSet_mapping(current_fallbackSetId, true_src_id)
                        break
                break
        
        # set current_programId
        # 1) concurrent -> fallbackType -> fallbackSetType -> program 
        # 2) OR concurrent -> program
        if current_fallbackSetId:
            for pid, items in program2actions.items():
                if current_fallbackSetId in items:
                    current_programId = pid
                    break
        else:
            for pid, items in program2actions.items():
                if concurrent_id in items:
                    current_programId = pid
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
        #program2actions[action_id] = f"{src_name}+{true_src_id}"

        print("what is action_id here (in build - case 11), ", action_id)

        resolved = resolve_action(action_id)
        print("what is resolved here (in build - case 11), ", resolved)

        if fallback2components:
            for fb_id, components in fallback2components.items():
                unfolded = []
                for c in components:
                    if c.startswith("skill"):
                        unfolded.extend(resolve_skill(c))
                    elif c.startswith("concurrent"):
                        unfolded.extend(resolve_concurrent(c))
                    else:
                        unfolded.append(resolve_action(c))  # wrap normal actions with resolve_action
                #print("what is resolved/unfolded, ", resolved, unfolded)
                
                if resolved in unfolded:
                    # set current_fallbackTypeId
                    current_fallbackTypeId = fb_id 
                    for fsid, fallback_ids in fallbackSet2fallback.items():
                        if fb_id in fallback_ids:
                            # set current_fallbackSetId
                            current_fallbackSetId = fsid

                            action2fallbackSet.setdefault(resolved, current_fallbackSetId)
                            action2fallbackSet.setdefault(action_id, current_fallbackSetId)
                            break
                    break

        # fallback2components can be rightfully empty
        else:
            for program_id, components in program2actions.items():
                for comp_id in components:
                    if comp_id.startswith("fallbackSetType"):
                        #print("and this is comp_id, ", comp_id)
                        if comp_id in fallbackSet2fallback:
                            # Add both resolved and raw action_id
                            if comp_id not in action2fallbackSet[resolved]:
                                action2fallbackSet[resolved].append(comp_id)
                            if comp_id not in action2fallbackSet[action_id]:
                                action2fallbackSet[action_id].append(comp_id)

        # set current_programId
        # 1) param -> action -> program
        # OR 2) param -> action -> skill -> program
        # OR 3) param -> action -> concurrent -> program
        # OR 4) param -> action -> skill -> fallbackType -> fallbackSetType -> program
        # OR 5) param -> action -> concurrent -> fallbackType -> fallbackSetType -> program
        
        # 1) param -> action -> program
        if current_programId is None:
            for pid, items in program2actions.items():
                if action_id in items or resolved in items:
                    current_programId = pid
                    break

        # 2) param -> action -> skill -> program
        if current_programId is None:
            for pid, items in program2actions.items():
                for obj in items:
                    if obj.startswith("skill"):
                        try:
                            if resolved in resolve_skill(obj):
                                current_programId = pid
                                break
                        except Exception:
                            pass
                if current_programId:
                    break

        # 3) param -> action -> concurrent -> program
        if current_programId is None:
            for pid, items in program2actions.items():
                for obj in items:
                    if obj.startswith("concurrent"):
                        try:
                            if resolved in resolve_concurrent(obj):
                                current_programId = pid
                                break
                        except Exception:
                            pass
                if current_programId:
                    break

        # 4) param -> action -> skill -> fallbackType -> fallbackSetType -> program
        # 5) param -> action -> concurrent -> fallbackType -> fallbackSetType -> program
        if current_programId is None:
            if current_fallbackSetId:
                for pid, items in program2actions.items():
                    if current_fallbackSetId in items:
                        current_programId = pid
                        break
            else:
                # Walk via fallbackType -> set -> program
                for fb_id, components in fallback2components.items():
                    # unfold components
                    unfolded = []
                    for c in components:
                        if c.startswith("skill"):
                            unfolded.extend(resolve_skill(c))
                        elif c.startswith("concurrent"):
                            unfolded.extend(resolve_concurrent(c))
                        else:
                            unfolded.append(resolve_action(c))
                    if resolved in unfolded:
                        # fb -> set
                        for fsid, fids in fallbackSet2fallback.items():
                            if fb_id in fids:
                                # set -> program
                                for pid, items in program2actions.items():
                                    if fsid in items:
                                        current_programId = pid
                                        break
                                break
                    if current_programId:
                        break

    # Part 1 - "generating action signals" with the prism_actions
    # 1-1) Read through the whole current_programId tree
    components = store.program2actions[current_programId]
    prism_actions = []

    prism_actions = expand_program_tree(prism_actions, components)

    # 1-2) Generate prism_actions
    prism_actions = namify(prism_actions)
    print(f"\n[PRISM_LIST for {current_programId}]\n", prism_actions)
    program2prism_actions[current_programId] = prism_actions

    # 1-3) Generate flips and action_signals using the prism_actions
    action_signals_20, action_signals_5, sensor_signals, person_block_signals, heavy_signals, cart_block_signals, package_block_signals = generate_flip_action_signals(
        current_programId, prism_actions, fallbackSet = fallbackSet, fallback = fallback)
    
    ## Generate fallbackSetExecutionMap using the action_signals
    fallbackSetExecutionMap = {}

    for fallbackSetId in fallbackSet2fallback:
        fallback_ids = fallbackSet2fallback[fallbackSetId]
        
        for error_type, signal_map in [("battery20Warning", action_signals_20),
                                    ("battery5Warning", action_signals_5),
                                    ("sensorWarning", sensor_signals),
                                    ("personblockWarning", person_block_signals),
                                    ("heavyWarning", heavy_signals),
                                    ("cartblockWarning", cart_block_signals),
                                    ("packageblockWarning", package_block_signals)]:
            for fid in fallback_ids:
                signal = get_signal_for_fallbackType(fid, signal_map)
                if signal == "green":
                    fallbackSetExecutionMap[fallbackSetId] = fid
                    break  # stop checking once one fallbackType succeeded

    # Part 2 - using the markers (aka action signals) to selectively expand some fallbackTypes in fallbackSetType
    # 2-1) Read through the whole current_programId tree and expand program tree selectively
    prism_actions = []
    prism_actions = expand_program_tree(prism_actions, components, fallbackSetExecutionMap = fallbackSetExecutionMap)

    # 2-2) Generate prism_actions
    prism_actions = namify(prism_actions)
    print(f"\n[PRISM_LIST for {current_programId} after fallbackSetExecutionMap]\n", prism_actions)
    program2prism_actions[current_programId] = prism_actions

    program2battery20Warning[current_programId] = program2battery20Warning[current_programId][:-1]
    program2battery5Warning[current_programId] = program2battery5Warning[current_programId][:-1] 
    #TODO... do this... yah
    
    # 2-3) Generate flips and action_signals using the prism_actions
    action_signals_20, action_signals_5, sensor_signals, person_block_signals, heavy_signals, cart_block_signals, package_block_signals = generate_flip_action_signals(
        current_programId, prism_actions, fallbackSet = fallbackSet, fallback = fallback)
    

    print(f"\n[BATTERY20_FLIPS for {current_programId}]\n", program2battery20Warning[current_programId])
    print(f"\n[BATTERY5_FLIPS for {current_programId}]\n", program2battery5Warning[current_programId])
    # print(f"\n[SENSOR_FLIPS for {current_programId}]\n", sensorWarning_for_program)
    # print(f"\n[PERSON_BLOCK_FLIPS for {current_programId}]\n", personBlockWarning_for_program)
    # print(f"\n[HEAVIER_FLIPS for {current_programId}]\n", heavyWarning_for_program)
    # print(f"\n[CART/FENCE_BLOCK_FLIPS for {current_programId}]\n", cartBlockWarning_for_program)
    # print(f"\n[PACKAGE_BLOCK_FLIPS for {current_programId}]\n", packageBlockWarning_for_program)

    # Model checking finally!

    ts_folder = Path.cwd() / "grab-model-checking" / "prisms"
    ts_folder.mkdir(exist_ok=True)

    file_ts = datetime.now(CHI).strftime("%m%d%H%M%S")

    prism_file = write_prism_for_program(
            prism_actions, current_programId, ts_folder, file_ts, 
            program2battery20Warning[current_programId], program2battery5Warning[current_programId])
    
    
    results = model_check_program(prism_file, prism_actions)

    cleaned = normalize_action2fallbackSet(action2fallbackSet, current_programId, program2actions)
        
    action2fallbackSet = cleaned

    active_error_signals = {}

    # Combine all signal maps with their corresponding flips
    signal_info = [
        ("battery20Warning", program2battery20Warning[current_programId], action_signals_20),
        ("battery5Warning", program2battery5Warning[current_programId], action_signals_5),
        # ("sensorWarning",    sensorWarning_for_program,   sensor_signals),
        # ("personblockWarning", personBlockWarning_for_program, person_block_signals),
        # ("heavyWarning", heavyWarning_for_program, heavy_signals),
        # ("cartblockWarning", cartBlockWarning_for_program, cart_block_signals),
        # ("packageblockWarning", packageBlockWarning_for_program, package_block_signals)
    ]

    for error_type, flips, signal_map in signal_info:
        if True not in flips:
            continue  # skip if no flip for this error

        # Collect fallbackSetTypes associated with any action in the signal_map
        fsids = set()
        for action in signal_map:
            base_action = action.split("_", 1)[0]  # remove param suffix
            fsids.update(action2fallbackSet.get(base_action, []))
        
        #print("so leap of faith - fsids, ", fsids)

        # Among the fsids, find the one whose name matches this error_type
        for fsid in fsids:
            name = programData.get(fsid, {}).get("name", "").lower()

            # Heuristic match
            if (
                (error_type == "battery20Warning" and "20" in name)
                or (error_type == "battery5Warning" and ("5" in name or "low" in name))
                or (error_type == "sensorWarning" and "sensor" in name)
                or (error_type == "personblockWarning" and "person" in name)
                or (error_type == "heavyWarning" and "heavy" in name)
                or (error_type == "cartblockWarning" and "cart" in name)
                or (error_type == "packageblockWarning" and "package" in name)
            ):
                fids, fbt2sig, fbt2ov = compute_fallback_signals_for_set(fsid, signal_map)
                active_error_signals[error_type] = {
                    "fallbackSetId": fsid,
                    "fallbackType2signals": fbt2sig,
                    "fallbackType2overallSignal": fbt2ov,
                }
                break  # only use the first matching fsid
    fallbackset_signal_updates = []

    for error_type, signal_bundle in active_error_signals.items():
        #_, fallbackType2signal = compute_fallback_signals_for_set(current_fallbackSetId, signal_map)
        #print("this is fallbackType2signal, ", fallbackType2signal)

        fallbackSetId = signal_bundle["fallbackSetId"]
        fallback_ids = fallbackSet2fallback.get(fallbackSetId, [])
        fallback_names = [
            programData.get(fid, {}).get("name", "")
            for fid in fallback_ids
        ]
        fallbackSet_name = programData.get(fallbackSetId, {}).get("name", "")

        fallbackType2signal = signal_bundle["fallbackType2overallSignal"]
        #print("is this not green/fallbackType2signal, ", fallbackType2signal)
        fallbackset_signal_updates.append({
            "fallbackSetId": fallbackSetId,
            "fallbackSetName": fallbackSet_name,
            "errorType": error_type,
            "fallbacks": fallback_ids,
            "fallbackNames": fallback_names,
            "actionSignals": fallbackType2signal
        })

    #results["param_classification"] = param_classification
    results["fallbackSetSignals"] = fallbackset_signal_updates

    if current_fallbackTypeId:
        results["currentFallbackTypeId"] = current_fallbackTypeId

    if param_classification:
        results["param_classification"] = param_classification


    return results
        

# return {
#     "violations": [],
#     "clean": False, # differentiate from model checked ones
#     "charge_pending": False,
#     "fallbackSetSignals": [],
#     "currentFallbackTypeId": "",
#     "param_classification": ""
# }




# Utility functions
def generate_flip_action_signals(current_programId, prism_actions, fallbackSet = False, fallback = False):
    global program2prism_actions, program2battery20Warning, program2battery5Warning, program2sensorWarning, program2personBlockWarning

    global program2HeavyWarning, program2cartBlockWarning, program2packageBlockWarning

    # initialize the error_state dictionary
    error_state = {
        # battery related
        #"battery": 100,
        "battery20Warning_signal": store.battery20Warning,
        "battery5Warning_signal": store.battery5Warning,
        "battery20Warning_active": False,
        "battery5Warning_active": False,
        "stopped": False,
        "askedForCharger": False,
        "battery20Broadcasted": False,
        "battery20WentToStation": False,

        # sensor error related
        "sensorError_signal": store.sensorErrorSignalActive,
        "sensorError_active": False,
        "sensorStopped": False,
        "sensorReset": False,
        "sensorLookedAgain": False,
        "sensorAskedPerson": False,

        # person block error related
        "personblockError_signal": store.personblockErrorSignalActive,
        "personblockError_active": False,
        "personblockStopped": False,
        "personblockSayExcuseMe": False,

        # heavy error related
        "heavyError_signal": store.heavyErrorSignalActive,
        "heavyError_active": False,
        "heavyAdjusted": False,
        "heavyAskedPerson": False,

        # cart block error related
        "cartblockError_signal": store.cartblockErrorSignalActive,
        "cartblockError_active": False,
        "cartblockAttempted": False,
        "cartblockAskedPerson": False,

        # package block error related
        "packageblockError_signal": store.packageblockErrorSignalActive,
        "packageblockError_active": False,
        "packageblockPickedOther": False,
        "packageblockPutAsideOther": False,
        "packageblockContinue": False,
        "packageblockAskedPerson": False
    }

    # battery20Warning_for_program = []
    # battery5Warning_for_program = []
    # sensorWarning_for_program = []
    # personBlockWarning_for_program = []
    # heavyWarning_for_program = []
    # cartBlockWarning_for_program = []
    # packageBlockWarning_for_program = []
    
    # parameterize and generate flips PER PRISM_ACTION
    #for i, prism_action in enumerate(prism_actions):
    prism_action = prism_actions[-1]
    if True:

        battery20_flip, battery5_flip, sensor_flip, person_block_flip, heavy_flip, cart_block_flip, package_block_flip = parameterize(prism_action, error_state)
    
        #battery5Warning_for_program = []
        sensorWarning_for_program = []
        personBlockWarning_for_program = []
        heavyWarning_for_program = []
        cartBlockWarning_for_program = []
        packageBlockWarning_for_program = []

        if current_programId not in program2battery20Warning:
            program2battery20Warning[current_programId] = [] 

        if fallbackSet is False and fallback is False:
            program2battery20Warning[current_programId].append(battery20_flip)

        # battery20Warning_for_program.append(battery20_flip)

        if current_programId not in program2battery5Warning: 
            program2battery5Warning[current_programId] = []
        program2battery5Warning[current_programId].append(battery5_flip)

        # battery5Warning_for_program.append(battery5_flip)
        
        if current_programId not in program2sensorWarning: # TODO: remove the intiialization above and also change like the above
            program2sensorWarning[current_programId] = []
        else:
            sensorWarning_for_program = program2sensorWarning[current_programId]
            sensorWarning_for_program.append(sensor_flip)

        # sensorWarning_for_program.append(sensor_flip)

        if current_programId not in program2personBlockWarning:
            program2personBlockWarning[current_programId] = []
        else:
            personBlockWarning_for_program = program2personBlockWarning[current_programId]
            personBlockWarning_for_program.append(person_block_flip)

        #personBlockWarning_for_program.append(person_block_flip)

        if current_programId not in program2HeavyWarning:
            program2HeavyWarning[current_programId] = []
        else:
            heavyWarning_for_program = program2HeavyWarning[current_programId]
            heavyWarning_for_program.append(heavy_flip)   

        #heavyWarning_for_program.append(heavy_flip)
        
        if current_programId not in program2cartBlockWarning:
            program2cartBlockWarning[current_programId] = []
        else:
            cartBlockWarning_for_program = program2cartBlockWarning[current_programId]
            cartBlockWarning_for_program.append(cart_block_flip) 

        #cartBlockWarning_for_program.append(cart_block_flip) 

        if current_programId not in program2packageBlockWarning:
            program2packageBlockWarning[current_programId] = []
        else:
            packageBlockWarning_for_program = program2packageBlockWarning[current_programId]
            packageBlockWarning_for_program.append(package_block_flip)

        #packageBlockWarning_for_program.append(package_block_flip)

    # generate action signals using the flips
    action_signals_20 = generate_action_signals(prism_actions, program2battery20Warning[current_programId])
    action_signals_5 = generate_action_signals(prism_actions, program2battery5Warning[current_programId])
    sensor_signals = generate_action_signals(prism_actions, sensorWarning_for_program)
    person_block_signals = generate_action_signals(prism_actions, personBlockWarning_for_program)
    heavy_signals = generate_action_signals(prism_actions, heavyWarning_for_program)
    cart_block_signals = generate_action_signals(prism_actions, cartBlockWarning_for_program)
    package_block_signals = generate_action_signals(prism_actions, packageBlockWarning_for_program)

    return (action_signals_20, action_signals_5, sensor_signals, person_block_signals, heavy_signals, cart_block_signals, package_block_signals)


def expand_program_tree(prism_actions, components, fallbackSetExecutionMap = None):

    for component in components:
        if component.startswith("skill"):
            for act in resolve_skill(component):
                if act:
                    prism_actions.append(act)
        elif component.startswith("fallbackType"):
            for act in resolve_fallback(component):
                if act:
                    prism_actions.append(act)
        elif component.startswith("fallbackSetType"):
            if fallbackSetExecutionMap is not None and component in fallbackSetExecutionMap:
                preferred_fallbackType = fallbackSetExecutionMap[component]
                resolved = resolve_fallback(preferred_fallbackType)
            else:
                resolved = resolve_fallback_set(component)

            for act in resolved:
                if act:
                    prism_actions.append(act)
        elif component.startswith("concurrent"):
            acts = resolve_concurrent(component)
            if acts:
                prism_actions.append(acts)
        else:
            act = resolve_action(component)
            if act:
                prism_actions.append(act)

    return prism_actions


def add_action2fallbackSet_mapping(fallbackSetId, component_id):
# Always associate the component itself
    action2fallbackSet.setdefault(component_id, fallbackSetId)

    if component_id.startswith("skill"):
        for act in resolve_skill(component_id):
            action2fallbackSet.setdefault(act, fallbackSetId)
    elif component_id.startswith("concurrent"):
        for act in resolve_concurrent(component_id):
            action2fallbackSet.setdefault(act, fallbackSetId)
    elif component_id.startswith("fallbackType"):
        # Include fallbackType itself
        action2fallbackSet.setdefault(component_id, fallbackSetId)
        for c in fallback2components.get(component_id, []):
            add_action2fallbackSet_mapping(fallbackSetId, c)
    else:
        # Include resolved action
        resolved = resolve_action(component_id)
        action2fallbackSet.setdefault(resolved, fallbackSetId)

def generate_action_signals(prism_actions, flips):
    signals = {}
    for action_id, flip in zip(prism_actions, flips):
        #print("what is action_id here", action_id)
        #print("what is flip here," ,flip)
        if isinstance(action_id, list): 
            #print("this is action_id in generate_action_signals, ", action_id)

            for sub_action in action_id:
                if flip is True:
                    signals[sub_action] = "red"
                elif flip is False:
                    signals[sub_action] = "green"
                else:
                    signals[sub_action] = "yellow"

        else:
            if flip is True:
                signals[action_id] = "red"
            elif flip is False:
                signals[action_id] = "green"
            else:
                signals[action_id] = "yellow"
    return signals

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
    
    #print("signal list, final, ", signal_list)

    if signal_list[-1] == "green":
        return "green"
    elif all(sig == "yellow" for sig in signal_list):
        return "yellow"
    elif all(sig == "red" for sig in signal_list):
        return "red"
    else:
        return "red"  # any mix of red/yellow, or incomplete resolution

def normalize_action2fallbackSet(original_map, current_programId, program2actions):
    """
    Create a cleaned copy of action2fallbackSet:
    - If any fallbackSetType is a key, redirect it to the previous action.
    - Always returns a new defaultdict(list), leaves original_map untouched.
    """
    cleaned_map = defaultdict(list)

    # Start by copying everything valid from original
    for k, v in original_map.items():
        if isinstance(v, list):
            cleaned_map[k].extend(v)
        elif isinstance(v, str):
            cleaned_map[k].append(v)

    # Fix malformed fallbackSetType mappings
    items = program2actions.get(current_programId, [])

    for i, obj_id in enumerate(items):
        if not obj_id.startswith("fallbackSetType"):
            continue
        if obj_id not in cleaned_map:
            continue
        # Find the previous non-fallbackSetType item
        prev_target = None
        for j in range(i - 1, -1, -1):
            prev_id = items[j]
            if not prev_id.startswith("fallbackSetType"):
                prev_target = prev_id
                break
        fsids = cleaned_map.get(obj_id, [])
        if prev_target and fsids:
            for fsid in fsids:
                if fsid not in cleaned_map[prev_target]:
                    cleaned_map[prev_target].append(fsid)

        if obj_id in cleaned_map:
            del cleaned_map[obj_id]

    for k, v in list(cleaned_map.items()):
        base = k.split("_", 1)[0]
        if base and base != k:
            for fsid in v:
                if fsid not in cleaned_map[base]:
                    cleaned_map[base].append(fsid)

    for k in list(cleaned_map.keys()):
        if cleaned_map[k]:
            cleaned_map[k] = list(dict.fromkeys(cleaned_map[k]))  # order-preserving dedupe
        else:
            del cleaned_map[k]

    return cleaned_map

def compute_fallback_signals_for_set(fallbackSetId, action_signals):
    """
    Given a fallbackSetId and a global action_signals dictionary,
    returns:
    - fallback_ids: list of fallbackType IDs
    - fallbackType2signals: mapping fallbackTypeId -> {actionId: signal}
    - fallbackType2overallSignal: mapping fallbackTypeId -> 'green'/'yellow'/'red'
    """
    fallback_ids = fallbackSet2fallback.get(fallbackSetId, [])
    #print("and so this is fallback_ids, ", fallback_ids)
    fallbackType2signals = {}
    fallbackType2overallSignal = {}

    for fb_id in fallback_ids:
        actions = resolve_fallback(fb_id)
        signal_map = {}
        signal_list = []

        #print("fb_id, action_signals, actions, ", fb_id, action_signals, actions)
        # somehow at this point this is not going into isinstance(a, list)

        for a in actions:
            #print("so this is a in actions, ", a)
            if isinstance(a, list):  # concurrent group # TODO_WED_MORN - yo man look at concurrent signal generation logic (battery_flip_for_concurrent)
                # currently the concurrent operation does not have 
                # depending on how acts look like: full_action_string,  tolocationtype-e7cb10c6-4def-4a6e-b099-0bf343eee343_battery charging station+new-placetype-place-b7daabbd-6e24-4b8f-9c8e-5ea22d727ad0
                #print("what is a in compute_fallback_signals_for_set and is this causing empty fallbackType2signals, ", a)
                for sub_a in a:
                    #print("and so what is sub_a, ", sub_a)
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



        