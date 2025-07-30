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
            print("what is resolve_concurrent(c) <- hitting this in concurrent - only to, AND to-with parameters, ", resolve_concurrent(c))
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

def battery_flip_for_concurrent(acts, battery_state):
    flipped20 = None
    flipped5 = None

    pre_battery20 = battery_state["battery20Warning_active"]
    pre_battery5 = battery_state["battery5Warning_active"]

    full_action_string = "_".join(acts).lower()
    print("full_action_string, ", full_action_string)
    print("pre_battery20, ", pre_battery20)

    if pre_battery20:
        if ("battery charging station" in full_action_string or "broadcast_charger" in full_action_string):
            flipped20 = True
        if (full_action_string.startswith("tolocationtype")
            and "speechtype" in full_action_string
            and "battery charging station" in full_action_string
            and "broadcast_charger" in full_action_string):
            battery_state["battery20Warning_active"] = False
            flipped20 = False

    if pre_battery5 and "stop" in full_action_string:
        battery_state["battery5Warning_active"] = False
        flipped5 = False

    print("final flipped20, flipped5", flipped20, flipped5)
    return flipped20, flipped5


def battery_flip_for(action_str, battery_state):

    lowered = action_str.lower() #TODO: this is currently raw string (before namify)
    print("what is lowered, ", lowered)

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

    if "broadcast_charger" in lowered or "broadcast charger" in lowered:
        battery_state["battery20Broadcasted"] = True

    if "go_battery_charging_station" in lowered or "battery charging station" in lowered:
        battery_state["battery20WentToStation"] = True


    if "ask_for_charger" in lowered or "ask for charger" in lowered:
        if battery_state["battery20Warning_active"]:
            battery_state["battery20Warning_active"] = False
            flipped20 = False
        # if battery_state["battery5Warning_active"] and battery_state.get("stopped"):
        #     battery_state["battery5Warning_active"] = False
        #     flipped5 = False
        if battery_state["battery5Warning_active"]:
            battery_state["battery5Warning_active"] = False
            flipped5 = False

    elif battery_state["battery20Warning_active"]:
        if battery_state.get("stopped"):
            # Option 2 or 3
            if battery_state["battery20Broadcasted"] and battery_state["battery20WentToStation"]:
                battery_state["battery20Warning_active"] = False
                flipped20 = False
            elif battery_state["battery20Broadcasted"] or battery_state["battery20WentToStation"]:
                flipped20 = True  # Attempted partial fix
            else:
                flipped20 = None
        elif battery_state["battery20WentToStation"] and not battery_state.get("battery20Broadcasted"):
            flipped20 = True

    
    if battery_state["battery5Warning_active"]:
        if "stop" in lowered:
            battery_state["battery5Warning_active"] = False
            flipped5 = False
    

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

    def generate_action_signals(flips):
            signals = {}
            for action_id, flip in zip(raw_list, flips):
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

    for top in program2actions.get(program_id, []):
        if top.startswith("skill"):
            for act in resolve_skill(top):
                raw_list.append(act)
                battery20_flip, battery5_flip = battery_flip_for(act, battery_state)
                battery20Warning_flips.append(battery20_flip); battery5Warning_flips.append(battery5_flip)

        elif top.startswith("fallbackType"):
            for act in resolve_fallback(top):
                if isinstance(act, list):  # concurrent group
                    if act:
                        raw_list.append(act)
                        # battery20Warning_flips.append(None); battery5Warning_flips.append(None)
                        battery20_flip, battery5_flip = battery_flip_for_concurrent(act, battery_state) # TODO: should test
                        battery20Warning_flips.append(battery20_flip); battery5Warning_flips.append(battery5_flip)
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
                    print("this is act from concurrent calling battery_flip_for_concurrent, ", act)
                    if act:
                        raw_list.append(act)
                        # battery20Warning_flips.append(None); battery5Warning_flips.append(None)
                        battery20_flip, battery5_flip = battery_flip_for_concurrent(act, battery_state) # TODO: should test
                        battery20Warning_flips.append(battery20_flip); battery5Warning_flips.append(battery5_flip)
                else:
                    raw_list.append(act)
                    battery20_flip, battery5_flip = battery_flip_for(act, battery_state)
                    battery20Warning_flips.append(battery20_flip); battery5Warning_flips.append(battery5_flip)

        elif top.startswith("concurrent"):
            acts = resolve_concurrent(top)
            if acts:
                raw_list.append(acts)
                # battery20Warning_flips.append(None); battery5Warning_flips.append(None)
                battery20_flip, battery5_flip = battery_flip_for_concurrent(acts, battery_state) # TODO: should test
                battery20Warning_flips.append(battery20_flip); battery5Warning_flips.append(battery5_flip)


        else:  # direct action
            act = resolve_action(top)
            raw_list.append(act)
            battery20_flip, battery5_flip = battery_flip_for(act, battery_state)
            battery20Warning_flips.append(battery20_flip); battery5Warning_flips.append(battery5_flip)

        # def generate_action_signals(flips):
        #     signals = {}
        #     for action_id, flip in zip(raw_list, flips):
        #         #print("what is action_id here", action_id)
        #         #print("what is flip here," ,flip)
        #         if isinstance(action_id, list): continue
        #         if flip is True:
        #             signals[action_id] = "red"
        #         elif flip is False:
        #             signals[action_id] = "green"
        #         else:
        #             signals[action_id] = "yellow"
        #     return signals

        print("this is battery20Warning_flips, output from concurrent battery flip, ", battery20Warning_flips)
        action_signals_20 = generate_action_signals(battery20Warning_flips)
        action_signals_5 = generate_action_signals(battery5Warning_flips)

        #print("debugging action_signals_20 from parameterize, ", action_signals_20)
    return raw_list, battery20Warning_flips, battery5Warning_flips, action_signals_20, action_signals_5

