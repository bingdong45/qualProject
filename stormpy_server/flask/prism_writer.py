from pathlib import Path
from constants import *

import store


def write_prism_for_program(prism_actions, program_id, out_folder, file_ts, 
                            battery20_flips, battery5_flips, 
                            sensor_flips, person_block_flips, heavy_flips,
                            cart_block_flips, package_block_flips):

    transitions = []           # lines to append
    pc = 0

    hd_ft_folder = Path.cwd() / "grab-model-checking"
    header = (hd_ft_folder / HEADER_PATH).read_text()
    footer = (hd_ft_folder / FOOTER_PATH).read_text()

    warnings = [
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

        # sensor_flip = sensor_flips[i]

        # person_block_flip = person_block_flips[i]

        # heavy_flip = heavy_flips[i]

        # cart_block_flip = cart_block_flips[i]

        # package_block_flip = package_block_flips[i]

        #print("this is the store.accum_battery20_flips, ", store.accum_battery20_flips)
        #accum_battery20_flip = store.accum_battery20_flips[i]
        
        make_up_string = str(prism_action) + "_" + str(i) + "_" + str(program_id)
        accum_battery20_flip = store.accum_battery20_flips[make_up_string]

        print("and this is make_up_string, ", make_up_string)

        print("and this is accum_battery20_flip, ", accum_battery20_flip)

        print("this is store.accum_battery20_flips, ", store.accum_battery20_flips)
        
        parts = prism_action.split("_")
        # Filter only those parts that map to PARAM_ACCEPTING_TYPES via ID2NAME
        matching_types = [
            part for part in parts 
            if any(part in ID2NAME[typ].lower().replace(" ", "_") for typ in PARAM_ACCEPTING_TYPES)
        ]

        #print("parts, these are matching types, ", parts, matching_types)

        parallelable_keywords = ["go", "grab", "put", "hand", "rotate", "look", "adjust", "stop", "reset", "save"]

        if len(matching_types) >= 3 and not ("say" in parts and "grab" in parts and "for" in parts):
            print("concurrent")
            #print("prism_action, matching_types, ", prism_action, matching_types)
            #transitions.append(transition_concur(prism_action, pc)) 
            base = transition_concur(prism_action, pc)
        # elif "say" in parts and "ask" in parts and "for" in parts and parts.count("grab") == 1:
        #     base = transition_seq(pc, prism_action)
        elif any (k in parts for k in parallelable_keywords) and ("say" in parts):
            print("concurrent, prism_action, ", prism_action)
            base = transition_concur(prism_action, pc)
        elif "rotate" in parts:
            base = transition_seq(pc, prism_action)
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

            #print("i, prism_action, battery20_flip, accum_battery20_flip, ", i, prism_action, battery20_flip, accum_battery20_flip)
            if battery20_flip is True or accum_battery20_flip is True:
                update_parts.append("(battery20Warning'=true)")
            elif battery20_flip is False or accum_battery20_flip is False:
                update_parts.append("(battery20Warning'=false)")
                # set labels that were used for this error to be resolved
                # reset_labels = [
                #     "(BroadcastedCharger'=false)",
                #     "(WentCharger'=false)",
                #     "(AskedCharger'=false)",
                #     "(Stopped'=false)"
                # ]
                # # update_parts.extend([
                # #     "(BroadcastedCharger'=false)",
                # #     "(WentCharger'=false)",
                # #     "(AskedCharger'=false)",
                # #     "(Stopped'=false)"
                # # ])
                # existing_vars = {p.split("'=")[0].strip("(") for p in update_parts}
                # for reset in reset_labels:
                #     var_name = reset.split("'=")[0].strip("(")
                #     if var_name not in existing_vars:
                #         update_parts.append(reset)

            if battery5_flip is True:
                update_parts.append("(battery5Warning'=true)")
            elif battery5_flip is False:
                update_parts.append("(battery5Warning'=false)")


            # if sensor_flip is True:
            #     update_parts.append("(sensorWarning'=true)")
            # elif sensor_flip is False:
            #     update_parts.append("(sensorWarning'=false)")

            # if person_block_flip is True:
            #     update_parts.append("(personblockWarning'=true)")
            # elif person_block_flip is False:
            #     update_parts.append("(personblockWarning'=false)")

            # if heavy_flip is True:
            #     update_parts.append("(heavyWarning'=true)")
            # elif heavy_flip is False:
            #     update_parts.append("(heavyWarning'=false)")

            # if cart_block_flip is True:
            #     update_parts.append("(cartblockWarning'=true)")
            # elif cart_block_flip is False:
            #     update_parts.append("(cartblockWarning'=false)")

            # if package_block_flip is True:
            #     update_parts.append("(packageblockWarning'=true)")
            # elif package_block_flip is False:
            #     update_parts.append("(packageblockWarning'=false)")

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

    prism_text = "\n".join([header, *warnings, "", body, "", footer])

    # # one PRISM file per EDIT, not per cluster
    outfile = out_folder / f"{file_ts}_{program_id}.prism"
    outfile.write_text(prism_text)
    return outfile

def transition_seq(idx: int, action: str) -> str:

    guard   = f"pc={idx}"
    updates = [f"(pc'={idx+1})"]

    verb = action.split("_")[0]
    print("this is verb, ", verb)

    if verb == "grab":
        const = _const_for(action) # what to check - if const gives the right parameter
        guard   += " & held = NONE"
        updates += [f"(held'={const})"]
        if const == "OBJ":                  # target object
            updates += [
                #f"(lastAction'=ACT_GRAB_{const})",
                "(Held_OBJ'=true)"      # remember we’ve held the target
            ]
        elif const == "OBS":
            updates += ["(Held_OBS'=true)"]
        # elif const == "NONE":
        #     updates += ["(lastAction'=ACT_NONE)"]
        elif const == "FENCE":
            updates += [f"(GrabbedFence'=true)"]
        elif const == "CART":
            # ASSUMING THAT CART ALSO GOES HERE
            updates += [f"(GrabbedCart'=true)"]
        
                 
    elif verb == "put":        
        const = _const_for(action)
        #guard   += f" & held = {const}"
        updates += ["(held'=NONE)"]
        if const == "OBJ":
            updates += ["(Put_OBJ'=true)"]
        elif const == "OBS":
            updates += ["(Put_OBS'=true)"]
        elif const == "FENCE":
            updates += ["(Put_Fence'=true)"]
        elif const == "CART":
            updates += ["(Put_Cart'=true)"]


    elif verb == "hand":
        const = _const_for(action)
        #guard   += f" & held = {const}"
        updates += ["(held'=NONE)"] 
        if const == "OBJ":
            updates += ["(Handed_OBJ'=true)"]
        elif const == "OBS":
            updates += ["(Handed_OBS'=true)"]
    
    # elif verb == "move":
    #     return 
    
    # elif verb == "rotate":
    #     return
    
    elif verb == "adjust":
        if "light" in action:
            const = _const_for(action)
            updates += [f"(AdjustLight'=true)"]
        elif "heav" in action:
            #print("this should hit adjust heavy")
            #print("adjust should print out NONE for _const_for")
            const = _const_for(action)
            #print("this is const, ", const)

            updates += [f"(AdjustHeavy'=true)"]

    elif verb == "go":
        const = _const_for(action)
        if const == "BATTERY_CHARGING_STATION":
            updates += ["(WentCharger'=true)"]
        elif const == "PACKAGE_ROOM":
            updates += ["(WentPackage'=true)"]
        elif const == "ACTIVITY_AREA":
            updates += ["(WentActivity'=true)"]

    elif "say" in action:
        const = _const_for(action)
        if const == "BROADCAST_CHARGER":
            updates += ["(BroadcastedCharger'=true)"]
        elif const == "ASK_FOR_CHARGER":
            updates += ["(AskedCharger'=true)"]
        elif const == "ASK_FOR_SENSOR_HELP":
            updates += ["(AskedSensorHelp'=true)"]
        elif const == "SAY_EXCUSE_ME":
            updates += ["(SaidExcuseMe'=true)"]
        elif const == "ASK_FOR_HEAVY_HELP":
            updates += ["(AskedHeavyHelp'=true)", 
                        "(GrabbedCart'=false)", "(GrabbedFence'=false)"]
            # ASSUMING THAT CART ALSO GOES HERE (asking human for help)
        elif const == "ASK_FOR_GRAB_BEHALF":
            updates += ["(AskedHelp'=true)"]

    elif "stop" in action:
        updates += ["(Stopped'=true)"]

    elif "reset" in action:
        updates += ["(Reseted'=true)"]

    elif "look" in action:
        const = _const_for(action)
        if const == "OBJ":
            updates += ["(Looked_OBJ'=true)"]
        elif const == "OBS":
            updates += ["(Looked_OBS'=true)"]
        elif const == "FENCE":
            updates += ["(Looked_FENCE'=true)"]
        elif const == "CART":
            updates += ["(Looked_CART'=true)"]

    # elif "" in action:
    #     return
    
    elif verb in ("move", "save", "rotate"):
        print("verb, ", verb)
        const = _const_for(action)

    # elif "save" in action:
    #     return

    else:
        raise ValueError(f"Unknown verb in action '{action}'")

    print(f"{action}, [{action}] {guard} -> {' & '.join(updates)};")

    return f"[{action}] {guard} -> {' & '.join(updates)};"
    # <- save, move, rotate all falls under here


def transition_concur(action, pc):
    guard   = f"pc={pc}"
    updates = [f"(pc'={pc+1})"]
    
    split_actions = split_concurrent_action(action)

    for split_action in split_actions:
        print("this is split_action, ", split_action) 

        # can hit multiple if conditions
        if "grab" in split_action:
            #print("has grab")
            const = _const_for(split_action)
            #print("const for grab, ", const)

            guard   += " & held = NONE"
            #updates += [f"(held'={const})"]
            if const == "OBJ":                  # target object
                updates += [
                    "(Held_OBJ'=true)"      # remember we’ve held the target
                ]
            elif const == "OBS":
                updates += ["(Held_OBS'=true)"]
            elif const == "FENCE":
                updates += [f"(GrabbedFence'=true)"]
            elif const == "CART":
                # ASSUMING THAT CART ALSO GOES HERE
                updates += [f"(GrabbedCart'=true)"]

            updates += ["(grabbedThisStep'=true)"]


        if "put" in split_action:     
            #print("has put")   
            const = _const_for(split_action)
            #print("const for put, ", const)

            #guard   += f" & held = {const}"
            #updates += ["(held'=NONE)"]

            if const == "OBJ":
                updates += ["(Put_OBJ'=true)"]
            elif const == "OBS":
                updates += ["(Put_OBS'=true)"]
            elif const == "FENCE":
                updates += ["(Put_Fence'=true)"]
            elif const == "CART":
                updates += ["(Put_Cart'=true)"]

            updates += ["(movedThisStep'=true)"] 

        if "hand" in split_action:
            #print("has hand")
            const = _const_for(split_action)
            #print("const for hand, ", const)

            #guard   += f" & held = {const}"
            #updates += ["(held'=NONE)"] 
            if const == "OBJ":
                updates += ["(Handed_OBJ'=true)"]
            elif const == "OBS":
                updates += ["(Handed_OBS'=true)"]

            updates += ["(handedThisStep'=true)"] 
        
        if ("move" in split_action and not "remove" in split_action) or "go" in split_action:
            const = _const_for(split_action)
            updates += ["(robotMovedThisStep'=true)"] 

        if "rotate" in split_action:
            updates += ["(rotatedThisStep'=true)"]

        if "go" in split_action:
            const = _const_for(split_action)
            if const == "BATTERY_CHARGING_STATION":
                updates += ["(WentCharger'=true)"]
            elif const == "PACKAGE_ROOM":
                updates += ["(WentPackage'=true)"]
            elif const == "ACTIVITY_AREA":
                updates += ["WentActivity'=true"]
            
        if "adjust" in split_action:
            if "light" in split_action:
                const = _const_for(split_action)
                updates += [f"(AdjustLight'=true)"]
            elif "heav" in split_action:
                #print("this should hit adjust heavy")
                #print("adjust should print out NONE for _const_for")
                const = _const_for(split_action)
                #print("this is const, ", const)

                updates += [f"(AdjustHeavy'=true)"]

        if "say" in split_action:
            const = _const_for(split_action)
            print("this is const for say, ", const)
            
            if const == "BROADCAST_CHARGER":
                updates += ["(BroadcastedCharger'=true)"]
            elif const == "ASK_FOR_CHARGER":
                updates += ["(AskedCharger'=true)"]
            elif const == "ASK_FOR_SENSOR_HELP":
                updates += ["(AskedSensorHelp'=true)"]
            elif const == "SAY_EXCUSE_ME":
                updates += ["(SaidExcuseMe'=true)"]
            elif const == "ASK_FOR_HEAVY_HELP":
                updates += ["(AskedHeavyHelp'=true)", 
                            "(GrabbedCart'=false)", "(GrabbedFence'=false)"]
                # ASSUMING THAT CART ALSO GOES HERE (asking human for help)
            elif const == "ASK_FOR_GRAB_BEHALF":
                updates += ["(AskedHelp'=true)"]


        if "stop" in split_action:
            updates += ["(Stopped'=true)"]

        if "reset" in split_action:
            updates += ["(Reseted'=true)"]

        if "look" in split_action:
            if const == "OBJ":
                updates += ["(Looked_OBJ'=true)"]
            elif const == "OBS":
                updates += ["(Looked_OBS'=true)"]
            elif const == "FENCE":
                updates += ["(Looked_FENCE'=true)"]
            elif const == "CART":
                updates += ["(Looked_CART'=true)"]
            updates += ["(Looked'=true)"]

        # if "save" in split_action:
        #     return

    #updates += ["(lastAction'=ACT_NONE)"]

    # in summary, concurrent actions: 
    # 1) can't hand and robot move/rotate, can't grab and robot move/rotate, can't object move and robot move/rotate (safety), 
    # 2) can't hand and object move, can't grab and object move (physically can't place aside = move objects and hand/grab them), can't move and object move, can't rotate and object move
    return f"[{action}] {guard} -> {' & '.join(updates)};"
    # <- save falls here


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
    if tok and tok[0] in {"grab", "hand", "put", "go", "move", "say", "adjust", "look", "save"}:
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
        print("what is key, ", key)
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


