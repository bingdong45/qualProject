from store import *
import re

def resolve_action(action_id):
        """Attach param to action if any."""
        param = action2param.get(action_id, "")
        return f"{action_id}_{param}" if param else action_id

def resolve_skill(skill_id):
    """Convert each action in a skill into its param-augmented form."""
    return [resolve_action(aid) for aid in seq2actions.get(skill_id, [])]

def resolve_fallback(fb_id):
    """Convert fallback into a list of resolved actions or skills."""
    result = []
    for c in fallback2components.get(fb_id, []):
        if c.startswith("skill"):
            result.extend(resolve_skill(c))
        elif c.startswith("concurrent"):
            result.append(resolve_concurrent(c))  # group
        else:
            result.append(resolve_action(c))
    return result

def resolve_fallback_set(fallback_set_id):
    """Given a fallbackSetType, return flattened list of fallbackType actions"""
    result = []
    for fallback_id in fallbackSet2fallback.get(fallback_set_id, []):
        result.extend(resolve_fallback(fallback_id))
    return result

def resolve_concurrent(cid):
    """Return one list of param-augmented actions for concurrent block."""
    actions = [resolve_action(aid) for aid in concurrent2actions.get(cid, [])]
    return actions

def battery_flip_for(action_str, battery_state):

    lowered = action_str.lower() #TODO: this is currently raw string (before namify)
    #print("what is lowered, ", lowered)

    flipped20 = None
    flipped5 = None

    match = re.search(r"(\d+)\s*grid", lowered)
    if match and "charge" not in lowered:
        steps = int(match.group(1))
        battery_state["battery"] -= 80 * steps # actually, this works?!
        if battery_state["battery"] <= 5 and not battery_state["battery5Warning_active"]:
            battery_state["battery5Warning_active"] = True
            flipped5 = True

        elif battery_state["battery"] <= 20 and not battery_state["battery20Warning_active"]:
            battery_state["battery20Warning_active"] = True
            flipped20 = True

    if "stop" in lowered:
        battery_state["stopped"] = True

    if "broadcast_charger" in lowered:
        battery_state["battery20Broadcasted"] = True

    if "go_battery_charging_station" in lowered:
        battery_state["battery20WentToStation"] = True

    if "go_battery_charging_station_and_broadcast" in lowered:
        battery_state["battery20Broadcasted"] = True
        battery_state["battery20WentToStation"] = True


    if "ask_for_charger" in lowered:
        if battery_state["battery20Warning_active"]:
            battery_state["battery20Warning_active"] = False
            flipped20 = False
        if battery_state["battery5Warning_active"] and battery_state.get("stopped"):
            battery_state["battery5Warning_active"] = False
            flipped5 = False

    elif battery_state["battery20Warning_active"]:
        if battery_state.get("stopped"):
            # Option 2 or 3
            if battery_state["battery20Broadcasted"] and battery_state["battery20WentToStation"]:
                battery_state["battery20Warning_active"] = False
                flipped20 = False

    
    if battery_state["battery5Warning_active"]:
        if "stop" in lowered:
            battery_state["battery5Warning_active"] = False
            flipped5 = False

    # if "ask_for_charger" in lowered:
    #     if battery_state["battery20Warning_active"]:
    #         battery_state["battery20Warning_active"] = False
    #         flipped20 = False
    #     if battery_state["battery5Warning_active"]:
    #         battery_state["battery5Warning_active"] = False
    #         flipped5 = False

    # elif "battery charging station" in lowered:
    #     if battery_state["battery20Warning_active"]:
    #         flipped20 = False # rather than None, False is correct because only having that is a violation of the LTL

    # elif "broadcast_charger" in lowered:
    #     if battery_state["battery20Warning_active"]:
    #         battery_state["battery20Warning_active"] = False
    #         flipped20 = False  

    # elif "stop" in lowered:
    #     if battery_state["battery5Warning_active"]:
    #         battery_state["battery5Warning_active"] = False
    #         flipped5 = False
    

    return flipped20, flipped5


def parameterize(program_id, fallbackSetExecutionMap=None):
    """
    Given a program_id and the map of fallbackSets to succeeded fallbackTypes, return the full list of parameterized and readable
    actions in execution order.

    """
    if fallbackSetExecutionMap is None:
        fallbackSetExecutionMap = {}

    raw_list = []

    battery20Warning_flips = []; battery5Warning_flips = []

    battery_state = {
        "battery": 100,
        "battery20Warning_active": False,
        "battery5Warning_active": False,
        "stopped": False,
        "battery20Broadcasted": False,
        "battery20WentToStation": False
    }

    for top in program2actions.get(program_id, []):
        if top.startswith("skill"):
            for act in resolve_skill(top):
                raw_list.append(act)
                battery20_flip, battery5_flip = battery_flip_for(act, battery_state)
                battery20Warning_flips.append(battery20_flip); battery5Warning_flips.append(battery5_flip)

        elif top.startswith("fallbackType"):
            for act in resolve_fallback(top):
                if isinstance(act, list):  # concurrent group
                    raw_list.append(act)
                    battery20Warning_flips.append(None); battery5Warning_flips.append(None)
                else:
                    raw_list.append(act)
                    battery20_flip, battery5_flip = battery_flip_for(act, battery_state)
                    battery20Warning_flips.append(battery20_flip); battery5Warning_flips.append(battery5_flip)

        elif top.startswith("fallbackSetType"):
            # here don't resolve the entire fallbackSetType but resolve only the fallbackTypes that "succeeded"
            if top in fallbackSetExecutionMap:
                    preferred_fallbackType = fallbackSetExecutionMap[top]
                    resolved = resolve_fallback(preferred_fallbackType)
            else:
                resolved = resolve_fallback_set(top)


            for act in resolved:
                if isinstance(act, list):
                    raw_list.append(act)
                    battery20Warning_flips.append(None); battery5Warning_flips.append(None)
                else:
                    raw_list.append(act)
                    battery20_flip, battery5_flip = battery_flip_for(act, battery_state)
                    battery20Warning_flips.append(battery20_flip); battery5Warning_flips.append(battery5_flip)

        elif top.startswith("concurrent"):
            acts = resolve_concurrent(top)
            raw_list.append(acts)
            battery20Warning_flips.append(None); battery5Warning_flips.append(None)

        else:  # direct action
            act = resolve_action(top)
            raw_list.append(act)
            battery20_flip, battery5_flip = battery_flip_for(act, battery_state)
            battery20Warning_flips.append(battery20_flip); battery5Warning_flips.append(battery5_flip)

        def generate_action_signals(flips):
            signals = {}
            for action_id, flip in zip(raw_list, flips):
                #print("what is action_id here", action_id)
                #print("what is flip here," ,flip)
                if isinstance(action_id, list): continue
                if flip is True:
                    signals[action_id] = "red"
                elif flip is False:
                    signals[action_id] = "green"
                else:
                    signals[action_id] = "yellow"
            return signals

        action_signals_20 = generate_action_signals(battery20Warning_flips)
        action_signals_5 = generate_action_signals(battery5Warning_flips)


    return raw_list, battery20Warning_flips, battery5Warning_flips, action_signals_20, action_signals_5

