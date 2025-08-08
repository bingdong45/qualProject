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
    
    #print("signal list, final, ", signal_list)

    if signal_list[-1] == "green":
        return "green"
    elif all(sig == "yellow" for sig in signal_list):
        return "yellow"
    elif all(sig == "red" for sig in signal_list):
        return "red"
    else:
        return "red"  # any mix of red/yellow, or incomplete resolution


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

def pick_fallbackSetIds(signal_map):
    """
    Given an action signal map, return all relevant fallbackSetIds that
    correspond to actions with red/yellow/green signals.
    """
    fallback_set_ids = list()

    #print("is this seeing the clean one, action2fallbackSet, ", action2fallbackSet)
    #print("what is action here, signal_map, ", signal_map)

    for action, signal in signal_map.items():
        base_action = action.split("_", 1)[0]
        #print("and this is base_action, ", base_action)
        if signal in ("red", "yellow", "green") and base_action in action2fallbackSet and action2fallbackSet[base_action]:
            #print("correct fallback_set_id?, ", action2fallbackSet[base_action])
            fallback_set_ids.extend(action2fallbackSet[base_action])

    #print("so what does this look like in pick_fallbackSetIds, ", fallback_set_ids)
    
    return fallback_set_ids



def build_model(true_src_id, src_name, dst_id, dst_idx_to_mother, programData):
    global program2actions, seq2actions, fallback2components, fallbackSet2fallback, concurrent2actions, action2param, action2fallbackSet

    ui_fallback_set_update = None

    model_check_needed = False

    current_fallbackSetId = None; current_fallbackTypeId = None

    current_programId = None

    param_classification = None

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

        # set current programId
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

        model_check_needed = True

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

        model_check_needed = True

        # set current_fallbackSetId and current_fallbackId
        for fb_id, components in fallback2components.items():
            if skill_id in components:
                current_fallbackTypeId = fb_id
                for fsid, fallback_ids in fallbackSet2fallback.items():
                    if fb_id in fallback_ids:
                        current_fallbackSetId = fsid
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

        model_check_needed = True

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

        model_check_needed = True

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

        model_check_needed = True

        # set current_programId
        current_programId = program_id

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

        model_check_needed = True

        # set current_programId
        for pid, items in program2actions.items():
            if current_fallbackSetId in items:
                current_programId = pid
                break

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

        model_check_needed = True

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

        model_check_needed = True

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

        model_check_needed = True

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
                            if resolved in resolve_skill(obj):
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

        # fire model checking when action/parameter addition, fallbackType reordering

        raw_list, battery20_flips, battery5_flips, sensor_flips, person_block_flips, heavy_flips, cart_block_flips, package_block_flips, action_signals_20, action_signals_5, sensor_signals, person_block_signals, heavy_signals, cart_block_signals, package_block_signals = parameterize(current_programId)
        print("RAW_LIST in full parameterize, ", raw_list)


        # Build fallbackSetExecutionMap using action_signals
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
        
        #print("fallbackSetExecutionMap, ", fallbackSetExecutionMap)

            
        # Parameterize again now with fallbackSetExecutionMap
        raw_list, battery20_flips, battery5_flips, sensor_flips, person_block_flips, heavy_flips, cart_block_flips, package_block_flips, action_signals_20, action_signals_5, sensor_signals, person_block_signals, heavy_signals, cart_block_signals, package_block_signals = parameterize(
                    current_programId,
                    fallbackSetExecutionMap=fallbackSetExecutionMap
                ) # TODO: okay this seems like a deeper issue... generating 
        
        #print("RAW_LIST after selective parameterize, ", raw_list)

        # print(f"\n[RAW_LIST for {program_id}]\n", raw_list)

        print(f"\n[BATTERY20_FLIPS for {current_programId}]\n", battery20_flips)
        print(f"\n[BATTERY5_FLIPS for {current_programId}]\n", battery5_flips)
        print(f"\n[SENSOR_FLIPS for {current_programId}]\n", sensor_flips)
        print(f"\n[PERSON_BLOCK_FLIPS for {current_programId}]\n", person_block_flips)
        print(f"\n[HEAVIER_FLIPS for {current_programId}]\n", heavy_flips)
        print(f"\n[CART/FENCE_BLOCK_FLIPS for {current_programId}]\n", cart_block_flips)
        print(f"\n[PACKAGE_BLOCK_FLIPS for {current_programId}]\n", package_block_flips)

        # namify
        prism_actions = namify(raw_list)
        print(f"\n[PRISM_LIST for {current_programId}]\n", prism_actions)

        # Model check
        results = model_check_program(prism_actions, current_programId, 
                                        battery20_flips, battery5_flips, 
                                        sensor_flips, person_block_flips, heavy_flips, 
                                        cart_block_flips, package_block_flips) 

        # print("this is active_error_signals, ", active_error_signals)


        #print("this is action2fallbackSet, ", action2fallbackSet)
        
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
                if obj_id.startswith("fallbackSetType") and obj_id in original_map:
                    # Find the previous non-fallbackSetType item
                    prev_target = None
                    for j in range(i - 1, -1, -1):
                        prev_id = items[j]
                        if not prev_id.startswith("fallbackSetType"):
                            prev_target = prev_id
                            break
                        # Remove fallbackSetType self-mapping
                        if prev_target:
                            for fsid in cleaned_map[obj_id]:
                                if fsid not in cleaned_map[prev_target]:
                                    cleaned_map[prev_target].append(fsid)
                            del cleaned_map[obj_id]
                        else:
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

        cleaned = normalize_action2fallbackSet(action2fallbackSet, current_programId, program2actions)
        
        action2fallbackSet = cleaned
        #print("this is the cleaned one action2fallbackSet:, ", action2fallbackSet)

        ##################
    
        # now got to determine which fsids_ should pass on
        # so pick yields: ['fallbackSetType-e727fb13-72fd-4b42-9786-c12c967c1470', 'fallbackSetType-f65354a2-f2c2-4d23-83fc-ec87db2d319e']

        # would it be just easy to use action2fallbackSet straight ahead
        # is this seeing the clean one, action2fallbackSet,  defaultdict(<class 'list'>, 
        # {'toLocationType-982b407f-7114-4114-aa9f-83e8270431e7': ['fallbackSetType-e727fb13-72fd-4b42-9786-c12c967c1470', 'fallbackSetType-f65354a2-f2c2-4d23-83fc-ec87db2d319e']})

        active_error_signals = {}

        # Combine all signal maps with their corresponding flips
        signal_info = [
            ("battery20Warning", battery20_flips, action_signals_20),
            ("battery5Warning", battery5_flips, action_signals_5),
            ("sensorWarning",    sensor_flips,   sensor_signals),
            ("personblockWarning", person_block_flips, person_block_signals),
            ("heavyWarning", heavy_flips, heavy_signals),
            ("cartblockWarning", cart_block_flips, cart_block_signals),
            ("packageblockWarning", package_block_flips, package_block_signals)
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

        #print("this is active_error_signals - for real?, ", active_error_signals)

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
        

        # for program_id, children in program2actions.items(): # TODO: this needs fixing

        #     # fire model checking when action/parameter addition, fallbackType reordering

        #     raw_list, battery20_flips, battery5_flips, sensor_flips, person_block_flips, heavy_flips, cart_block_flips, package_block_flips, action_signals_20, action_signals_5, sensor_signals, person_block_signals, heavy_signals, cart_block_signals, package_block_signals = parameterize(program_id)
        #     print("RAW_LIST in full parameterize, ", raw_list)


        #     # Build fallbackSetExecutionMap using action_signals
        #     fallbackSetExecutionMap = {}

        #     for fallbackSetId in fallbackSet2fallback:
        #         fallback_ids = fallbackSet2fallback[fallbackSetId]
                
        #         for error_type, signal_map in [("battery20Warning", action_signals_20),
        #                                     ("battery5Warning", action_signals_5),
        #                                     ("sensorWarning", sensor_signals),
        #                                     ("personblockWarning", person_block_signals),
        #                                     ("heavyWarning", heavy_signals),
        #                                     ("cartblockWarning", cart_block_signals),
        #                                     ("packageblockWarning", package_block_signals)]:
        #             for fid in fallback_ids:
        #                 signal = get_signal_for_fallbackType(fid, signal_map)
        #                 if signal == "green":
        #                     fallbackSetExecutionMap[fallbackSetId] = fid
        #                     break  # stop checking once one fallbackType succeeded
            
        #     #print("fallbackSetExecutionMap, ", fallbackSetExecutionMap)

            
        #     # Parameterize again now with fallbackSetExecutionMap
        #     raw_list, battery20_flips, battery5_flips, sensor_flips, person_block_flips, heavy_flips, cart_block_flips, package_block_flips, action_signals_20, action_signals_5, sensor_signals, person_block_signals, heavy_signals, cart_block_signals, package_block_signals = parameterize(
        #                 program_id,
        #                 fallbackSetExecutionMap=fallbackSetExecutionMap
        #             ) # TODO: okay this seems like a deeper issue... generating 
            
        #     #print("RAW_LIST after selective parameterize, ", raw_list)

        #     # print(f"\n[RAW_LIST for {program_id}]\n", raw_list)

        #     print(f"\n[BATTERY20_FLIPS for {program_id}]\n", battery20_flips)
        #     print(f"\n[BATTERY5_FLIPS for {program_id}]\n", battery5_flips)
        #     print(f"\n[SENSOR_FLIPS for {program_id}]\n", sensor_flips)
        #     print(f"\n[PERSON_BLOCK_FLIPS for {program_id}]\n", person_block_flips)
        #     print(f"\n[HEAVIER_FLIPS for {program_id}]\n", heavy_flips)
        #     print(f"\n[CART/FENCE_BLOCK_FLIPS for {program_id}]\n", cart_block_flips)
        #     print(f"\n[PACKAGE_BLOCK_FLIPS for {program_id}]\n", package_block_flips)

        #     # namify
        #     prism_actions = namify(raw_list)
        #     print(f"\n[PRISM_LIST for {program_id}]\n", prism_actions)

        #     # Model check
        #     results = model_check_program(prism_actions, program_id, 
        #                                   battery20_flips, battery5_flips, 
        #                                   sensor_flips, person_block_flips, heavy_flips, 
        #                                   cart_block_flips, package_block_flips) 

        #     # print("this is active_error_signals, ", active_error_signals)


        #     #print("this is action2fallbackSet, ", action2fallbackSet)
            
        #     def normalize_action2fallbackSet(original_map, program2actions):
        #         """
        #         Create a cleaned copy of action2fallbackSet:
        #         - If any fallbackSetType is a key, redirect it to the previous action.
        #         - Always returns a new defaultdict(list), leaves original_map untouched.
        #         """
        #         cleaned_map = defaultdict(list)

        #         # Start by copying everything valid from original
        #         for k, v in original_map.items():
        #             if isinstance(v, list):
        #                 cleaned_map[k].extend(v)
        #             elif isinstance(v, str):
        #                 cleaned_map[k].append(v)

        #         # Fix malformed fallbackSetType mappings
        #         for program_id, items in program2actions.items():
        #             for i, obj_id in enumerate(items):
        #                 if obj_id.startswith("fallbackSetType") and obj_id in original_map:
        #                     # Find the previous non-fallbackSetType item
        #                     for j in range(i - 1, -1, -1):
        #                         prev_id = items[j]
        #                         if not prev_id.startswith("fallbackSetType"):
        #                             cleaned_map[prev_id].append(obj_id)
        #                             break
        #                         # Remove fallbackSetType self-mapping
        #                         if obj_id in cleaned_map:
        #                             del cleaned_map[obj_id]

        #         for k in list(cleaned_map.keys()):
        #             if k.startswith("fallbackSetType") and cleaned_map[k] == [k]:
        #                 del cleaned_map[k]

        #         return cleaned_map

        #     cleaned = normalize_action2fallbackSet(action2fallbackSet, program2actions)
            
        #     action2fallbackSet = cleaned
        #     #print("this is the cleaned one action2fallbackSet:, ", action2fallbackSet)

        #     ##################
        #     fsids_20 = pick_fallbackSetIds(action_signals_20)
        #     fsids_5 = pick_fallbackSetIds(action_signals_5)
        #     fsids_sensor = pick_fallbackSetIds(sensor_signals)

        #     # now got to determine which fsids_ should pass on
        #     # so pick yields: ['fallbackSetType-e727fb13-72fd-4b42-9786-c12c967c1470', 'fallbackSetType-f65354a2-f2c2-4d23-83fc-ec87db2d319e']

        #     # would it be just easy to use action2fallbackSet straight ahead
        #     # is this seeing the clean one, action2fallbackSet,  defaultdict(<class 'list'>, 
        #     # {'toLocationType-982b407f-7114-4114-aa9f-83e8270431e7': ['fallbackSetType-e727fb13-72fd-4b42-9786-c12c967c1470', 'fallbackSetType-f65354a2-f2c2-4d23-83fc-ec87db2d319e']})

        #     active_error_signals = {}

        #     # Combine all signal maps with their corresponding flips
        #     signal_info = [
        #         ("battery20Warning", battery20_flips, action_signals_20),
        #         ("battery5Warning", battery5_flips, action_signals_5),
        #         ("sensorWarning",    sensor_flips,   sensor_signals),
        #         ("personblockWarning", person_block_flips, person_block_signals),
        #         ("heavyWarning", heavy_flips, heavy_signals),
        #         ("cartblockWarning", cart_block_flips, cart_block_signals),
        #         ("packageblockWarning", package_block_flips, package_block_signals)
        #     ]

        #     for error_type, flips, signal_map in signal_info:
        #         if True not in flips:
        #             continue  # skip if no flip for this error

        #         # Collect fallbackSetTypes associated with any action in the signal_map
        #         fsids = set()
        #         for action in signal_map:
        #             base_action = action.split("_", 1)[0]  # remove param suffix
        #             fsids.update(action2fallbackSet.get(base_action, []))
                
        #         #print("so leap of faith - fsids, ", fsids)

        #         # Among the fsids, find the one whose name matches this error_type
        #         for fsid in fsids:
        #             name = programData.get(fsid, {}).get("name", "").lower()

        #             # Heuristic match
        #             if (
        #                 (error_type == "battery20Warning" and "20" in name)
        #                 or (error_type == "battery5Warning" and ("5" in name or "low" in name))
        #                 or (error_type == "sensorWarning" and "sensor" in name)
        #                 or (error_type == "personblockWarning" and "person" in name)
        #                 or (error_type == "heavyWarning" and "heavy" in name)
        #                 or (error_type == "cartblockWarning" and "cart" in name)
        #                 or (error_type == "packageblockWarning" and "package" in name)
        #             ):
        #                 fids, fbt2sig, fbt2ov = compute_fallback_signals_for_set(fsid, signal_map)
        #                 active_error_signals[error_type] = {
        #                     "fallbackSetId": fsid,
        #                     "fallbackType2signals": fbt2sig,
        #                     "fallbackType2overallSignal": fbt2ov,
        #                 }
        #                 break  # only use the first matching fsid

        #     #print("this is active_error_signals - for real?, ", active_error_signals)

        #     fallbackset_signal_updates = []

        #     for error_type, signal_bundle in active_error_signals.items():
        #         #_, fallbackType2signal = compute_fallback_signals_for_set(current_fallbackSetId, signal_map)
        #         #print("this is fallbackType2signal, ", fallbackType2signal)

        #         fallbackSetId = signal_bundle["fallbackSetId"]
        #         fallback_ids = fallbackSet2fallback.get(fallbackSetId, [])
        #         fallback_names = [
        #             programData.get(fid, {}).get("name", "")
        #             for fid in fallback_ids
        #         ]
        #         fallbackSet_name = programData.get(fallbackSetId, {}).get("name", "")

        #         fallbackType2signal = signal_bundle["fallbackType2overallSignal"]
        #         #print("is this not green/fallbackType2signal, ", fallbackType2signal)
        #         fallbackset_signal_updates.append({
        #             "fallbackSetId": fallbackSetId,
        #             "fallbackSetName": fallbackSet_name,
        #             "errorType": error_type,
        #             "fallbacks": fallback_ids,
        #             "fallbackNames": fallback_names,
        #             "actionSignals": fallbackType2signal
        #         })

        #     #results["param_classification"] = param_classification
        #     results["fallbackSetSignals"] = fallbackset_signal_updates

        #     if current_fallbackTypeId:
        #         results["currentFallbackTypeId"] = current_fallbackTypeId

        #     if param_classification:
        #         results["param_classification"] = param_classification


        #     return results
        

    return {
        "violations": [],
        "clean": False, # differentiate from model checked ones
        "charge_pending": False,
        "fallbackSetSignals": [],
        "currentFallbackTypeId": "",
        "param_classification": ""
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
        
        print(f"\n[RAW_LIST for {program_id}]\n", raw_list)
        print(f"\n[BATTERY20 for {program_id}]\n", battery20_flips)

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
        if True in battery20_flips:
            active_error_signals.append(("battery20Warning", action_signals_20))
        if True in battery5_flips:
            active_error_signals.append(("battery5Warning", action_signals_5))

        if True in sensor_flips:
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

