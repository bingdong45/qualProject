#from store import *
import store
import re


# battery20Warning_flips = []; battery5Warning_flips = []
# sensor_flips = []
# person_block_flips = []
# heavy_flips = []
# cart_block_flips = []
# package_block_flips = []

# battery20Warning_concur_flips = []; battery5Warning_concur_flips = []
# sensor_concur_flips = []
# person_block_concur_flips = []
# heavy_concur_flips = []
# cart_block_concur_flips = []
# package_block_concur_flips = []

def resolve_action(action_id):
        """Attach param to action if any."""
        param = store.action2param.get(action_id, "")
        return f"{action_id}_{param}" if param else action_id

def resolve_skill(skill_id):
    """Convert each action in a skill into its param-augmented form."""
    return [resolve_action(aid) for aid in store.seq2actions.get(skill_id, [])]

def resolve_fallback(fb_id):
    """Convert fallback into a list of resolved actions or skills."""
    result = []
    for c in store.fallback2components.get(fb_id, []):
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
    for fallback_id in store.fallbackSet2fallback.get(fallback_set_id, []):
        result.extend(resolve_fallback(fallback_id))
    return result

def resolve_concurrent(cid):
    """Return one list of param-augmented actions for concurrent block."""
    actions = [resolve_action(aid) for aid in store.concurrent2actions.get(cid, [])]
    return actions


################
# Battery related flips
def battery_flip_for_concurrent(acts, error_state):
    # global battery20Warning_concur_flips
    # global battery5Warning_concur_flips

    flipped20 = None
    flipped5 = None

    pre_battery20 = error_state["battery20Warning_active"]
    pre_battery5 = error_state["battery5Warning_active"]

    full_action_string = "_".join(acts).lower()
    #print("full_action_string, ", full_action_string)
    #print("pre_battery20, ", pre_battery20)

    if pre_battery20:
        if ("battery charging station" in full_action_string or "broadcast_charger" in full_action_string):
            flipped20 = True
        if (full_action_string.startswith("tolocationtype")
            and "speechtype" in full_action_string
            and "battery charging station" in full_action_string
            and "broadcast_charger" in full_action_string):
            error_state["battery20Warning_active"] = False
            flipped20 = False

    if pre_battery5:
        if "stop" in full_action_string and "ask_for_charger" in full_action_string:
            error_state["battery5Warning_active"] = False
            flipped5 = False

    # battery20Warning_concur_flips.append(flipped20)
    # battery5Warning_concur_flips.append(flipped5)

    # store.accum_battery20_flips.append(flipped20)
    # store.accum_battery5_flips.append(flipped5)

    return flipped20, flipped5



def battery_flip_for(action_str, error_state):
    # global battery20Warning_flips
    # global battery5Warning_flips

    lowered = action_str.lower() #TODO: this is currently raw string (before namify)
    #print("what is lowered in battery_flip_for, ", lowered)

    #print("action_str, error_state['battery20Warning_signal'], ", action_str, error_state['battery20Warning_signal'])

    flipped20 = None
    flipped5 = None

    # TODO - check here
    match = re.search(r"(\d+)\s*grid", lowered)
    #if match and "charge" not in lowered:

    BATTERY_TRIGGERING_ACTIONS = ["moveforwardtype" , "tolocationtype"]
    #print("error_state in battery_flip_for, ", error_state)
    if any(lowered.startswith(prefix) for prefix in BATTERY_TRIGGERING_ACTIONS):
        #steps = int(match.group(1))
        #print("yes it does go here and so this is error_state, ", error_state)

        #error_state["battery"] -= 80 * steps # actually, this works?!
        if error_state["battery5Warning_signal"] and not error_state["battery5Warning_active"]:
            error_state["battery5Warning_active"] = True
            flipped5 = True

        if error_state["battery20Warning_signal"] and not error_state["battery20Warning_active"]:
            #print("does it not hit here")
            error_state["battery20Warning_active"] = True
            flipped20 = True


    if "stop" in lowered:
        error_state["stopped"] = True

    if "broadcast_charger" in lowered or "broadcast charger" in lowered:
        error_state["battery20Broadcasted"] = True

    if "go_battery_charging_station" in lowered or "battery charging station" in lowered:
        error_state["battery20WentToStation"] = True

    if "ask_for_charger" in lowered or "ask for charger" in lowered:
        error_state["askedForCharger"] = True


    if error_state["battery20Warning_active"]:
        if error_state["battery20Broadcasted"] and error_state["battery20WentToStation"]:
            error_state["battery20Warning_active"] = False
            flipped20 = False
            # set back to the initial false values
            error_state["battery20Broadcasted"] = False
            error_state["battery20WentToStation"] = False

        elif error_state["battery20WentToStation"] and not error_state.get("battery20Broadcasted"):
            flipped20 = True

        elif error_state["askedForCharger"]:
            error_state["battery20Warning_active"] = False
            flipped20 = False
            # set back to the initial false values
            error_state["askedForCharger"] = False

        

    if error_state["battery5Warning_active"]:
        if error_state.get("stopped") and error_state.get("askedForCharger"):
            error_state["battery5Warning_active"] = False
            flipped5 = False # keep this still?
        elif error_state.get("stopped") and not error_state.get("askedForCharger"):
            flipped5 = None
        elif error_state.get("askedForCharger") and not error_state.get("stopped"):
            flipped5 = True
    

    # battery20Warning_flips.append(flipped20)
    # battery5Warning_flips.append(flipped5)

    # store.accum_battery20_flips.append(flipped20)
    # store.accum_battery5_flips.append(flipped5)

    return flipped20, flipped5
################

################
# Sensor related flips
def sensor_flip_for_concurrent(acts, error_state):
    # global sensor_concur_flips

    flipped = None

    sensor_error = error_state["sensorError_active"]

    full_action_string = "_".join(acts).lower()
    #print("full_action_string, ", full_action_string)

    if sensor_error:
        if "stop" in full_action_string and "ask_for_sensor_help" in full_action_string:
            error_state["sensorError_active"] = False
            flipped = False

    # sensor_concur_flips.append(flipped)

    return flipped


def sensor_flip_for(action_str, error_state):
    # global sensor_flips

    lowered = action_str.lower()
    #print("what is lowered in sensor_flip_for, ", lowered)

    flipped = None

    # If scenario2_error signal is active, mark sensor error as active
    if error_state.get("sensorError_signal", False) and not error_state.get("sensorError_active", False):
        error_state["sensorError_active"] = True
        flipped = True

    if "stop" in lowered:
        error_state["sensorStopped"] = True

    if "reset_camera" in lowered or "reset camera" in lowered or "reset" in lowered:
        error_state["sensorReset"] = True

    if "look" in lowered and "target parcel" in lowered:
        error_state["sensorLookedAgain"] = True

    if "ask_for_help" in lowered or "ask for help" in lowered or "help" in lowered:
        error_state["sensorAskedPerson"] = True


    if error_state["sensorError_active"]:
        if error_state["sensorStopped"] and error_state["sensorReset"] and error_state["sensorLookedAgain"]:
            error_state["sensorError_active"] = False
            flipped = False
        elif error_state["sensorStopped"] and error_state["sensorAskedPerson"]:
            error_state["sensorError_active"] = False
            flipped = False
    
    # sensor_flips.append(flipped)

    return flipped

################
# Person block related flips

def person_block_flip_for_concurrent(acts, error_state):
    # global person_block_concur_flips

    flipped = None

    personblock_error = error_state["personblockError_active"]

    full_action_string = "_".join(acts).lower()
    #print("full_action_string, ", full_action_string)

    if personblock_error:
        if "stop" in full_action_string and "excuse_me" in full_action_string:
            error_state["personblockError_active"] = False
            flipped = False

    # person_block_concur_flips.append(flipped)
    return flipped

def person_block_flip_for(action_str, error_state):
    # global person_block_flips

    lowered = action_str.lower()
    #print("what is lowered in person_block_flip_for, ", lowered)

    flipped = None

    # If scenario3_error signal is active, mark person block error as active
    if error_state.get("personblockError_signal", False) and not error_state.get("personblockError_active", False):
        error_state["personblockError_active"] = True
        flipped = True

    if "stop" in lowered:
        error_state["personblockStopped"] = True

    if "excuse" in lowered:
        error_state["personblockSayExcuseMe"] = True

    if error_state["personblockError_active"]:
        if error_state["personblockStopped"] and error_state["personblockSayExcuseMe"]:
            error_state["personblockError_active"] = False
            flipped = False

    # person_block_flips.append(flipped)
    
    return flipped

################
# Heavy related flips

def heavy_flip_for_concurrent(acts, error_state):
    # global heavy_concur_flips

    flipped = None

    heavy_error = error_state["heavyError_active"]

    full_action_string = "_".join(acts).lower()
    #print("full_action_string, ", full_action_string)

    if heavy_error:
        if ("adjust" in full_action_string) and ("heav" in full_action_string):
            #print("is this not it")
            error_state["heavyAdjusted"] = True
        if (("ask" in full_action_string) and ("heav" in full_action_string)) or (("ask" in full_action_string) and ("pick" in full_action_string)): 
            error_state["heavyAskedPerson"] = True

        if error_state["heavyAdjusted"] or error_state["heavyAskedPerson"]:
            error_state["heavyError_active"] = False
            flipped = False
    
    # heavy_concur_flips.append(flipped)
    
    return flipped

def heavy_flip_for(action_str, error_state):
    # global heavy_flips

    lowered = action_str.lower()
    #print("what is lowered in heavy_flip_for/should check here!, ", lowered)

    flipped = None

    # If scenario4_error signal is active, mark heavy error as active
    if error_state.get("heavyError_signal", False) and not error_state.get("heavyError_active", False):
        error_state["heavyError_active"] = True
        flipped = True

    if ("adjust" in lowered) and ("heav" in lowered):
        error_state["heavyAdjusted"] = True
    
    if ("ask" in lowered) and ("heavy" in lowered): 
        error_state["heavyAskedPerson"] = True

    if error_state["heavyError_active"]:
        if error_state["heavyAdjusted"] or error_state["heavyAskedPerson"]:
            error_state["heavyError_active"] = False
            flipped = False
    
    # heavy_flips.append(flipped)

    return flipped

################
# Cartblock related flips

def cart_block_flip_for_concurrent(acts, error_state):
    # global cart_block_concur_flips

    flipped = None

    cart_error = error_state["cartblockError_active"]

    full_action_string = "_".join(acts).lower()

    if cart_error:
        if (("ask" in full_action_string) and ("grab" in full_action_string or "heav" in full_action_string)) or ("ask" in full_action_string and "pick" in full_action_string):
            error_state["cartblockAskedPerson"] = True
        
        if error_state["cartblockAskedPerson"]:
            error_state["cartblockError_active"] = False
            flipped = False
    
    # cart_block_concur_flips.append(flipped)
    return flipped


def cart_block_flip_for(action_str, error_state):
    # global cart_block_flips

    lowered = action_str.lower()
    #print("what is lowered in cart_block_flip_for and this is the error_state, ", lowered, error_state)

    flipped = None

    # Adding this to see whether initial rotate action is no longer flipped True after
    # signal changed to True
    TRIGGERING_ACTIONS = ["grabtype", "tolocationtype", "moveforwardtype", "saytype"]
    if not any(lowered.startswith(typ) for typ in TRIGGERING_ACTIONS) and not ("cart" in lowered or "fence" in lowered):
        return None

    # If scenario5_cartblock error signal is active, mark cartblock error as active
    if error_state.get("cartblockError_signal", False) and not error_state.get("cartblockError_active", False):
        error_state["cartblockError_active"] = True
        flipped = True

    if ("cart" in lowered or "fence" in lowered) and ("grab" in lowered):
        #print("grab in lowered, right, ", lowered)
        error_state["cartblockAttempted"] = True
    
    if ("ask" in lowered) and ("heavy" in lowered): 
        error_state["cartblockAskedPerson"] = True
        error_state["cartblockAttempted"] = False

    if error_state["cartblockError_active"]:
        if error_state["cartblockAskedPerson"]:
            error_state["cartblockError_active"] = False
            flipped = False
        # just attempting is not enough; error remains active
        elif error_state["cartblockAttempted"]:
            flipped = True
    
    #print("this is error_state after lowered applied, lowered, error_state,", lowered, error_state)
    
    # cart_block_flips.append(flipped)
    return flipped

################
# Package block related flips

def package_block_flip_for_concurrent(acts, error_state):
    # global package_block_concur_flips

    flipped = None

    package_error = error_state["packageblockError_active"]

    full_action_string = "_".join(acts).lower()

    if package_error:
        if ("other" in full_action_string) and ("grab" in full_action_string):
            error_state["packageblockPickedOther"] = True
        
        if ("other" in full_action_string) and ("put" in full_action_string):
            error_state["packageblockPutAsideOther"] = True
        
        if ("ask" in full_action_string) and ("grab" in full_action_string):
            error_state["packageblockAskedPerson"] = True

        if ("look" in full_action_string) and ("target" in full_action_string):
            #print("so not this?")
            error_state["packageblockContinue"] = True

        
        if (
            (error_state["packageblockPickedOther"] 
             and error_state["packageblockPutAsideOther"] 
             and error_state["packageblockContinue"])
            or error_state["packageblockAskedPerson"]
        ):
            error_state["packageblockError_active"] = False
            flipped = False

    # package_block_concur_flips.append(flipped)

    return flipped

def package_block_flip_for(action_str, error_state):
    # global package_block_flips

    lowered = action_str.lower()
    #print("what is lowered in package_block_flip_for, ", lowered)

    flipped = None

    TRIGGERING_ACTIONS = ["grabtype", "tolocationtype", "moveforwardtype", "putasidetype", "saytype", "lookfortype"]

    #print("does lowered not start with lookfortype, ", lowered.startswith("lookfortype"))
    if not any(lowered.startswith(typ) for typ in TRIGGERING_ACTIONS):
        return None

    # If scenario5_packageblock error signal is active, mark packageblock error as active
    if error_state.get("packageblockError_signal", False) and not error_state.get("packageblockError_active", False):
        error_state["packageblockError_active"] = True
        flipped = True

    if ("other" in lowered) and ("grab" in lowered):
        error_state["packageblockPickedOther"] = True
    
    if ("other" in lowered) and ("put" in lowered):
        error_state["packageblockPutAsideOther"] = True
    
    if ("ask" in lowered) and ("grab" in lowered):
        error_state["packageblockAskedPerson"] = True

    if ("look" in lowered) and ("target" in lowered):
        #print("so not this?")
        error_state["packageblockContinue"] = True

    if error_state["packageblockError_active"]:
        if (error_state["packageblockPickedOther"] and error_state["packageblockPutAsideOther"] and error_state["packageblockContinue"]) or error_state["packageblockAskedPerson"]:
            print("hey not this?")
            error_state["packageblockError_active"] = False
            flipped = False
    #this point, ", error_state)

    # package_block_flips.append(flipped)

    return flipped


def parameterize(program_id, fallbackSetExecutionMap=None):
    """
    Given a program_id and the map of fallbackSets to succeeded fallbackTypes, return the full list of parameterized and readable
    actions in execution order.

    """

    
    if fallbackSetExecutionMap is None:
        fallbackSetExecutionMap = {}

    raw_list = []

    battery20Warning_flips = []; battery5Warning_flips = []

    sensor_flips = []

    person_block_flips = []

    heavy_flips = []

    cart_block_flips = []

    package_block_flips = []

    #print("this is sensorErrorSignalActive from checkpoint now this should read normally, ", store.sensorErrorSignalActive)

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

    #print("error_state, ", error_state) 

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

    for top in store.program2actions.get(program_id, []):

        #print("the very error_state is passing, battery5Warning should be true, no, ", error_state)
        print("this is top, ", top)

        if top.startswith("skill"):
            for act in resolve_skill(top):
                if act=='':
                    continue
                print("1, skill")
                raw_list.append(act)
                battery20_flip, battery5_flip = battery_flip_for(act, error_state)
                battery20Warning_flips.append(battery20_flip); battery5Warning_flips.append(battery5_flip)

                sensor_flip = sensor_flip_for(act, error_state)
                #sensor_flips.append(sensor_flip)

                person_block_flip = person_block_flip_for(act, error_state)
                #person_block_flips.append(person_block_flip)

                heavy_flip = heavy_flip_for(act, error_state)
                #heavy_flips.append(heavy_flip)

                cart_block_flip = cart_block_flip_for(act, error_state)
                #cart_block_flips.append(cart_block_flip)

                package_block_flip = package_block_flip_for(act, error_state)
                #package_block_flips.append(package_block_flip)

        elif top.startswith("fallbackType"):
            for act in resolve_fallback(top):

                if isinstance(act, list):  # concurrent group
                    if act:
                        print("2, fallback concurrent")
                        raw_list.append(act)
                        # battery20Warning_flips.append(None); battery5Warning_flips.append(None)
                        battery20_flip, battery5_flip = battery_flip_for_concurrent(act, error_state) 
                        battery20Warning_flips.append(battery20_flip); battery5Warning_flips.append(battery5_flip)

                        sensor_flip = sensor_flip_for_concurrent(act, error_state)
                        #sensor_flips.append(sensor_flip)

                        person_block_flip = person_block_flip_for_concurrent(act, error_state)
                        #person_block_flips.append(person_block_flip)

                        heavy_flip = heavy_flip_for_concurrent(act, error_state)
                        #heavy_flips.append(heavy_flip)

                        cart_block_flip = cart_block_flip_for_concurrent(act, error_state)
                        #cart_block_flips.append(cart_block_flip)

                        package_block_flip = package_block_flip_for_concurrent(act, error_state)
                        #package_block_flips.append(package_block_flip)

                else:
                    print("3, fallback seq")
                    raw_list.append(act)
                    battery20_flip, battery5_flip = battery_flip_for(act, error_state)
                    battery20Warning_flips.append(battery20_flip); battery5Warning_flips.append(battery5_flip)

                    sensor_flip = sensor_flip_for(act, error_state)
                    #sensor_flips.append(sensor_flip)

                    person_block_flip = person_block_flip_for(act, error_state)
                    #person_block_flips.append(person_block_flip)

                    heavy_flip = heavy_flip_for(act, error_state)
                    #heavy_flips.append(heavy_flip)

                    cart_block_flip = cart_block_flip_for(act, error_state)
                    #cart_block_flips.append(cart_block_flip)

                    package_block_flip = package_block_flip_for(act, error_state)
                    #package_block_flips.append(package_block_flip)

        elif top.startswith("fallbackSetType"):
            # here don't resolve the entire fallbackSetType but resolve only the fallbackTypes that "succeeded"
            if top in fallbackSetExecutionMap:
                    preferred_fallbackType = fallbackSetExecutionMap[top]
                    resolved = resolve_fallback(preferred_fallbackType)
            else:
                resolved = resolve_fallback_set(top)

            print("what is resolved, ", resolved)

            for act in resolved:
                print("what is act in fallbackSetType, ", act)
                if act=='':
                    continue
                if isinstance(act, list):
                    #print("this is act from concurrent calling battery_flip_for_concurrent, ", act)
                    if act:
                        print("4, fallbackset concur")
                        raw_list.append(act)
                        # battery20Warning_flips.append(None); battery5Warning_flips.append(None)
                        battery20_flip, battery5_flip = battery_flip_for_concurrent(act, error_state) 
                        battery20Warning_flips.append(battery20_flip); battery5Warning_flips.append(battery5_flip)

                        sensor_flip = sensor_flip_for_concurrent(act, error_state)
                        #sensor_flips.append(sensor_flip)

                        person_block_flip = person_block_flip_for_concurrent(act, error_state)
                        #person_block_flips.append(person_block_flip)

                        heavy_flip = heavy_flip_for_concurrent(act, error_state)
                        #heavy_flips.append(heavy_flip)

                        cart_block_flip = cart_block_flip_for_concurrent(act, error_state)
                        #cart_block_flips.append(cart_block_flip)

                        package_block_flip = package_block_flip_for_concurrent(act, error_state)
                        #package_block_flips.append(package_block_flip)

                else:
                    print("5, fallbackset seq")
                    raw_list.append(act)
                    battery20_flip, battery5_flip = battery_flip_for(act, error_state)
                    battery20Warning_flips.append(battery20_flip); battery5Warning_flips.append(battery5_flip)

                    sensor_flip = sensor_flip_for(act, error_state)
                    #sensor_flips.append(sensor_flip)

                    person_block_flip = person_block_flip_for(act, error_state)
                    #person_block_flips.append(person_block_flip)

                    heavy_flip = heavy_flip_for(act, error_state)
                    #heavy_flips.append(heavy_flip)

                    cart_block_flip = cart_block_flip_for(act, error_state)
                    #cart_block_flips.append(cart_block_flip)

                    package_block_flip = package_block_flip_for(act, error_state)
                    #package_block_flips.append(package_block_flip)

        elif top.startswith("concurrent"):
            acts = resolve_concurrent(top)
            if acts:
                print("6, concur")
                raw_list.append(acts)
                # battery20Warning_flips.append(None); battery5Warning_flips.append(None)
                battery20_flip, battery5_flip = battery_flip_for_concurrent(acts, error_state) 
                battery20Warning_flips.append(battery20_flip); battery5Warning_flips.append(battery5_flip)

                sensor_flip = sensor_flip_for_concurrent(acts, error_state)
                #sensor_flips.append(sensor_flip)

                person_block_flip = person_block_flip_for_concurrent(acts, error_state)
                #person_block_flips.append(person_block_flip)

                heavy_flip = heavy_flip_for_concurrent(acts, error_state)
                #heavy_flips.append(heavy_flip)

                cart_block_flip = cart_block_flip_for_concurrent(acts, error_state)
                #cart_block_flips.append(cart_block_flip)

                package_block_flip = package_block_flip_for_concurrent(acts, error_state)
                #package_block_flips.append(package_block_flip)

                # TODO: for now even turn off sensor_flip_for, etc 
                print("this is raw_list for concurrent actions, ", raw_list)


        else:  # direct action
            act = resolve_action(top)
            #print("act adding things / actionFlag, ", act, actionFlag)
            if act != '':
                #raise Exception("oops")
                print("7, action/param")
                raw_list.append(act)
                battery20_flip, battery5_flip = battery_flip_for(act, error_state)
                battery20Warning_flips.append(battery20_flip); battery5Warning_flips.append(battery5_flip)
                # store.accum_battery20_flips.append(battery20_flip)
                # store.accum_battery5_flips.append(battery5_flip)

                sensor_flip = sensor_flip_for(act, error_state)
                #sensor_flips.append(sensor_flip)

                person_block_flip = person_block_flip_for(act, error_state)
                #person_block_flips.append(person_block_flip)

                heavy_flip = heavy_flip_for(act, error_state)
                #heavy_flips.append(heavy_flip)

                cart_block_flip = cart_block_flip_for(act, error_state)
                #cart_block_flips.append(cart_block_flip)

                package_block_flip = package_block_flip_for(act, error_state)
                #package_block_flips.append(package_block_flip)


        #print("this is battery20Warning_flips, output from concurrent battery flip, ", battery20Warning_flips)
        action_signals_20 = generate_action_signals(battery20Warning_flips)
        action_signals_5 = generate_action_signals(battery5Warning_flips)

        sensor_signals = generate_action_signals(sensor_flips)

        person_block_signals = generate_action_signals(person_block_flips)

        heavy_signals = generate_action_signals(heavy_flips)

        cart_block_signals = generate_action_signals(cart_block_flips)

        package_block_signals = generate_action_signals(package_block_flips)

        #print("debugging action_signals_20 from parameterize, ", action_signals_20)

        print("so this should be raw_list, right, ", raw_list)
    return raw_list, battery20Warning_flips, battery5Warning_flips, sensor_flips, person_block_flips, heavy_flips, cart_block_flips, package_block_flips, action_signals_20, action_signals_5, sensor_signals, person_block_signals, heavy_signals, cart_block_signals, package_block_signals

