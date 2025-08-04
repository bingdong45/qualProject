from pathlib import Path
from constants import *


def write_prism_for_program(prism_actions, program_id, out_folder, file_ts, 
                            battery20_flips, battery5_flips, 
                            sensor_flips, person_block_flips, heavy_flips,
                            cart_block_flips, package_block_flips):

    transitions = []           # lines to append
    pc = 0

    hd_ft_folder = Path.cwd() / "grab-model-checking"
    header = (hd_ft_folder / HEADER_PATH).read_text()
    footer = (hd_ft_folder / FOOTER_PATH).read_text()

    battery_globals = [
        f"global battery20Warning: bool init false;",
        f"global battery5Warning : bool init false;",
        f"global sensorWarning: bool init false;",
        f"global personblockWarning: bool init false;",
        f"global heavyWarning: bool init false;",
        f"global cartblockWarning: bool init false;",
        f"global packageblockWarning: bool init false;"
        ""
    ]

    for i, prism_action in enumerate(prism_actions):

        battery20_flip = battery20_flips[i]
        battery5_flip = battery5_flips[i]

        sensor_flip = sensor_flips[i]

        person_block_flip = person_block_flips[i]

        heavy_flip = heavy_flips[i]

        cart_block_flip = cart_block_flips[i]

        package_block_flip = package_block_flips[i]

        parts = prism_action.split("_")
        # Filter only those parts that map to PARAM_ACCEPTING_TYPES via ID2NAME
        matching_types = [
            part for part in parts 
            if any(part in ID2NAME[typ].lower().replace(" ", "_") for typ in PARAM_ACCEPTING_TYPES)
        ]

        print("parts, these are matching types, ", parts, matching_types)

        if len(matching_types) >= 3 and not ("say" in parts and "grab" in parts and "for" in parts):
            print("concurrent")
            #print("prism_action, matching_types, ", prism_action, matching_types)
            #transitions.append(transition_concur(prism_action, pc)) 
            base = transition_concur(prism_action, pc)
        else:
            #print("single")
            #print("prism_action, matching_types, ", prism_action, matching_types)
            #transitions.append(transition_seq(pc, prism_action))
            base = transition_seq(pc, prism_action)

            # OH the zero matching types also go into here, which is fine, as long as they have the correct prism_action

        if base:
            #print("base, prism_action, ",base, prism_action)
            guard, updates = base.split("->")
            update_parts = updates.strip().rstrip(";").split(" & ")

            if battery20_flip is True:
                update_parts.append("(battery20Warning'=true)")
            elif battery20_flip is False:
                update_parts.append("(battery20Warning'=false)")

            if battery5_flip is True:
                update_parts.append("(battery5Warning'=true)")
            elif battery5_flip is False:
                update_parts.append("(battery5Warning'=false)")


            if sensor_flip is True:
                update_parts.append("(sensorWarning'=true)")
            elif sensor_flip is False:
                update_parts.append("(sensorWarning'=false)")

            if person_block_flip is True:
                update_parts.append("(personblockWarning'=true)")
            elif person_block_flip is False:
                update_parts.append("(personblockWarning'=false)")

            if heavy_flip is True:
                update_parts.append("(heavyWarning'=true)")
            elif heavy_flip is False:
                update_parts.append("(heavyWarning'=false)")

            if cart_block_flip is True:
                update_parts.append("(cartblockWarning'=true)")
            elif cart_block_flip is False:
                update_parts.append("(cartblockWarning'=false)")

            if package_block_flip is True:
                update_parts.append("(packageblockWarning'=true)")
            elif package_block_flip is False:
                update_parts.append("(packageblockWarning'=false)")


            new_transition = f"{guard}-> {' & '.join(update_parts)};"
            transitions.append(new_transition)
            pc += 1

    body = "\n".join(
    ["module action_sequence",
        f"\tpc : [0..{pc}] init 0;",
        "\theld : [0..4] init NONE;",
        *transitions,
        "endmodule"]
    )

    prism_text = "\n".join([header, *battery_globals, "", body, "", footer])

    # # one PRISM file per EDIT, not per cluster
    outfile = out_folder / f"{file_ts}_{program_id}.prism"
    outfile.write_text(prism_text)
    return outfile

def transition_seq(idx: int, action: str) -> str:
    """
    Builds a PRISM transition line, even if the action has no parameter
    (e.g. 'grab_object').  Missing constants are mapped to 'GEN'.
    """
    guard   = f"pc={idx}"
    updates = [f"(pc'={idx+1})"]

    verb = action.split("_")[0]

    # TODO: lastAction should be removed for grab, put, hand, and move
    if verb == "grab":
        const = _const_for(action) # what to check - if const gives the right parameter
        guard   += " & held = NONE"
        updates += [f"(held'={const})"]
        if const == "OBJ":                  # target object
            updates += [
                #f"(lastAction'=ACT_GRAB_{const})",
                "(everHeld_OBJ'=true)"      # remember we’ve held the target
            ]
        elif const == "OBS":
            updates += ["(everHeld_OBS'=true)"]
        # elif const == "NONE":
        #     updates += ["(lastAction'=ACT_NONE)"]
        elif const == "FENCE":
            updates += [f"(everGrabbedFence'=true)"]
        elif const == "CART":
            # ASSUMING THAT CART ALSO GOES HERE
            updates += [f"(everGrabbedCart'=true)"]
        
                    
    elif verb == "put":        
        const = _const_for(action)
        #guard   += f" & held = {const}"
        updates += ["(held'=NONE)"]
        if const == "OBJ":
            updates += ["(everPut_OBJ'=true)"]
        elif const == "OBS":
            updates += ["(everPut_OBS'=true)"]
        elif const == "FENCE":
            updates += ["(everPut_Fence'=true)"]
        elif const == "CART":
            updates += ["(everPut_Cart'=true)"]


    elif verb == "hand":
        const = _const_for(action)
        #guard   += f" & held = {const}"
        updates += ["(held'=NONE)"] 
        if const == "NONE":
            updates += ["(lastAction'=ACT_NONE)"]
        else:
            updates += [f"(lastAction'=ACT_HAND_{const})"]
    
    elif verb == "move":
        const = _const_for(action)
    
    elif verb == "adjust":
        if "light" in action:
            const = _const_for(action)
            updates += [f"(ever_AdjustLight'=true)"]
        elif "heav" in action:
            #print("this should hit adjust heavy")
            #print("adjust should print out NONE for _const_for")
            const = _const_for(action)
            #print("this is const, ", const)

            updates += [f"(ever_AdjustHeavy'=true)"]

    elif verb == "go":
        const = _const_for(action)
        if const == "BATTERY_CHARGING_STATION":
            updates += ["(ever_WentCharger'=true)"]
        elif const == "PACKAGE_ROOM":
            updates += ["(ever_WentPackage'=true)"]

    elif "say" in action:
        const = _const_for(action)
        if const == "BROADCAST_CHARGER":
            updates += ["(ever_BroadcastedCharger'=true)"]
        elif const == "ASK_FOR_CHARGER":
            updates += ["(ever_AskedCharger'=true)"]
        elif const == "ASK_FOR_SENSOR_HELP":
            updates += ["(ever_AskedSensorHelp'=true)"]
        elif const == "SAY_EXCUSE_ME":
            updates += ["(ever_SaidExcuseMe'=true)"]
        elif const == "ASK_FOR_HEAVY_HELP":
            updates += ["(ever_AskedHeavyHelp'=true)", 
                        "(everGrabbedCart'=false)", "(everGrabbedFence'=false)"]
            # ASSUMING THAT CART ALSO GOES HERE (asking human for help)
        elif const == "ASK_FOR_GRAB_BEHALF":
            updates += ["(ever_AskedHelp'=true)"]

    elif "stop" in action:
        updates += ["(ever_Stopped'=true)"]

    elif "reset" in action:
        updates += ["(ever_Reseted'=true)"]

    elif "look" in action:
        const = _const_for(action)
        if const == "OBJ":
            updates += ["(ever_Looked_OBJ'=true)"]
        elif const == "OBS":
            updates += ["(ever_Looked_OBS'=true)"]
        elif const == "FENCE":
            updates += ["(ever_Looked_FENCE'=true)"]
        elif const == "CART":
            updates += ["(ever_Looked_CART'=true)"]

    elif "" in action:
        return
    else:
        raise ValueError(f"Unknown verb in action '{action}'")

    return f"[{action}] {guard} -> {' & '.join(updates)};"


def transition_concur(action, pc):
    guard   = f"pc={pc}"
    updates = [f"(pc'={pc+1})"]
    
    split_actions = split_concurrent_action(action)
    #print("split_actions, ", split_actions)

    # only concurrent action pair that denotes context-aware battery charging
    # has_broadcast = any("broadcast" in a for a in split_actions)
    # has_go_charger = any("go_battery_charging_station" in a for a in split_actions)

    # if has_go_charger:
    #     if has_broadcast:
    #         updates += ["(battery20Warning'=false)"]
    #     else:
    #         updates += ["(battery20Warning'=true)"]

    for split_action in split_actions:

        # TODO: lastAction should be removed for grab, put, hand, and move

        # can hit multiple if conditions
        if "grab" in split_action:
            #print("has grab")
            const = _const_for(split_action)
            #print("const for grab, ", const)

            guard   += " & held = NONE"
            updates += [f"(held'={const})"]
            if const == "OBJ":                  # target object
                updates += [
                    "(everHeld_OBJ'=true)"      # remember we’ve held the target
                ]
            elif const == "OBS":
                updates += ["(everHeld_OBS'=true)"]
            updates += ["(grabbedThisStep'=true)"]


        if "put" in split_action:     
            #print("has put")   
            const = _const_for(split_action)
            #print("const for put, ", const)

            #guard   += f" & held = {const}"
            updates += ["(held'=NONE)"]
            # if const == "NONE":
            #     updates += ["(lastAction'=ACT_NONE)"]
            # else:
            #     updates += [f"(lastAction'=ACT_MOVE_{const})"]

            updates += ["(movedThisStep'=true)"] 

        if "hand" in split_action:
            #print("has hand")
            const = _const_for(split_action)
            #print("const for hand, ", const)

            #guard   += f" & held = {const}"
            updates += ["(held'=NONE)"] 
            # if const == "NONE":
            #     updates += ["(lastAction'=ACT_NONE)"]
            # else:
            #     updates += [f"(lastAction'=ACT_HAND_{const})"]

            updates += ["(handedThisStep'=true)"] 
        
        if "move" in split_action or "go" in split_action:
            const = _const_for(split_action)
            updates += ["(robotMovedThisStep'=true)"] 

        if "go_battery_charging_station" in split_action:
            updates += ["(ever_WentCharger'=true)"]
            
        if "say" in split_action:
            const = _const_for(split_action)
            
            if "broadcast_charger" in split_action:
                updates += ["(ever_BroadcastedCharger'=true)"]

            if "ask_for_charger" in split_action:
                updates += ["(ever_AskedCharger'=true)"]

            if "ask_for_sensor_help" in split_action or "sensor" in split_action:
                updates += ["(ever_AskedSensorHelp'=true)"]

        if "stop" in split_action:
            updates += ["(ever_Stopped'=true)"]

        if "reset" in split_action:
            updates += ["(ever_Reseted'=true)"]

        if "look" in action:
            updates += ["(ever_Looked'=true)"]

    #updates += ["(lastAction'=ACT_NONE)"]

    # in summary, concurrent actions: 
    # 1) can't hand and robot move, can't grab and robot move, can't object move and robot move (safety), 
    # 2) can't hand and object move, can't grab and object move (physically can't place aside = move objects and hand/grab them)
    return f"[{action}] {guard} -> {' & '.join(updates)};"



def _const_for(sub_action: str) -> str:
    """
    Returns the OBJECT_CONST code (e.g. "CHARGER", "BROADCAST_CHARGER")
    for one *sub-action* such as

        "say_broadcast_charger"
        "go_to_battery_charging_station"
        "grab_target_parcel"

    ─ The leading verb ("go", "say", …) is skipped.
    ─ If the next token is the preposition "to", that is also skipped.
    ─ We then look for the *longest* suffix of the remaining tokens that
      matches a key in OBJECT_CONST.  (That lets you map two-word and
      three-word objects with the same code table.)
    """
    tok = sub_action.split("_")

    # 1) drop the verb
    if tok and tok[0] in {"grab", "hand", "put", "go", "move", "say", "adjust", "look"}:
        tok = tok[1:]

    # 2) drop the optional "to"
    if tok and tok[0] == "to":
        tok = tok[1:]

    if not tok:
        return "NONE"

    #print("what is tok, ", tok)
    # 3) try longest-to-shortest suffix against the dictionary
    for start in range(len(tok)):
        key = "_".join(tok[start:]).lower()         # longest first
        #print("what is key, ", key)
        if key in OBJECT_CONST:
            return OBJECT_CONST[key]

    return "NONE"        # nothing matched

def split_concurrent_action(action: str) -> list[str]:
        toks = action.split("_")
        sub_actions = []
        i = 0

        while i < len(toks):
            if toks[i] in VERBS:
                start = i
                i += 1
                if i < len(toks) and toks[i] == "to":
                    i += 1
                while i < len(toks) and toks[i] not in VERBS:
                    i += 1
                sub_actions.append("_".join(toks[start:i]))
            else:
                i += 1

        return sub_actions


