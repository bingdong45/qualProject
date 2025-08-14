from pathlib import Path
from datetime import datetime
import os

from constants import *
import store

from prism_writer import write_prism_for_program

import stormpy

from openai import OpenAI

def model_check_program(prism_file, prism_actions):

    # ts_folder = Path.cwd() / "grab-model-checking" / "prisms"
    # ts_folder.mkdir(exist_ok=True)

    # file_ts = datetime.now(CHI).strftime("%m%d%H%M%S")
    # outfile = write_prism_for_program(
    #     prism_actions, program_id, ts_folder, file_ts,
    #     battery20_flips, battery5_flips, 
    #     sensor_flips, person_block_flips, heavy_flips, cart_block_flips, package_block_flips)

    ltl_file = Path.cwd() / "grab-model-checking" / "ltls.txt"
    ltl_lines = [
        f for f in ltl_file.read_text().splitlines()
    ]
    #print("ltl_lines, ",ltl_lines)

    violations = []
    prism = stormpy.parse_prism_program(str(prism_file))
    model = stormpy.build_model(prism)

    active_labels = set()
    formulas = set()
    keyword_set = set()

    for state in model.states:
        active_labels.update(model.labeling.get_labels_of_state(state))

        #print("active_labels, ", active_labels)

        keyword_set |= {label.lower() for label in active_labels}

    #print("battery20Warning, ", battery20Warning)


    for label in prism_actions:
        if isinstance(label, list):  # for concurrent groups
            keyword_set.update(label)
        else:
            keyword_set.add(label)


    keyword_set = {kw.lower() for kw in keyword_set if kw}
    print("active_labels, ", active_labels)

    for f in ltl_lines:
        if "battery5Warning" in f:
            if "battery5Warning" in active_labels:
                formulas.add(f)
        if "battery20Warning" in f:
            if "battery20Warning" in active_labels:
                formulas.add(f)
        if "sensorWarning" in f:
            if "sensorWarning" in active_labels:
                formulas.add(f)
        if "personblockWarning" in f:
            if "personblockWarning" in active_labels:
                formulas.add(f)
        if "heavyWarning" in f:
            if "heavyWarning" in active_labels:
                formulas.add(f)
        if "cartblockWarning" in f:
            if "cartblockWarning" in active_labels:
                formulas.add(f)
        if "packageblockWarning" in f:
            if "packageblockWarning" in active_labels:
                formulas.add(f)
        for kw in keyword_set:
            if kw in f:
                if kw == "go": #TODO - should switch to only go and not other go_***s
                    continue
                formulas.add(f)
        # else:
        #     for kw in keyword_set:
        #         #for example, kw = "ask_for_charger"
        #         if "battery20Warning" in f and "battery20Warning" not in active_labels:
        #             continue
        #         if "battery5Warning" in f and "battery5Warning" not in active_labels:
        #             continue
        #         if kw in f:
        #             formulas.add(f)

    print("keyword_set, ", keyword_set)
    print("formulas, ", formulas)
            

    for f in formulas:
        ok = stormpy.model_checking(model,
                                    stormpy.parse_properties(f, prism)[0]).at(0)
        
        print("f, ok, ", f, ok)
        if not ok:
            violations.append(f)


    # Battery warning LTL violation resolution
    hadBatteryWarning = bool(store.battery20Warning or store.battery5Warning)

    trigger_recharge = False

    clean = not violations

    if hadBatteryWarning and not clean:
        # violation happened
        store.chargePending = True

    elif clean and store.chargePending:
        # violation resolved now
        store.chargePending = False
        trigger_recharge = True
        # important!
        store.battery20Warning = False
        store.battery5Warning = False
    
    else:
        trigger_recharge = False

    
    # Sensor warning LTL violation resolution
    hadSensorWarning = bool(store.sensorErrorSignalActive)
    if hadSensorWarning and clean:
        store.sensorErrorSignalActive = False


    # Person block warning LTL violation resolution
    hadPersonBlockWarning = bool(store.personblockErrorSignalActive)
    if hadPersonBlockWarning and clean:
        store.personblockErrorSignalActive = False

    # if clean and chargePending:
    #     battery20Warning = battery5Warning = chargePending = False

    # Explanation (per formula, with context-aware trace if applicable)
    if clean:
        return {
            "violations": [],
            "clean": True,
            "charge_pending": store.chargePending,
            "trigger_charge": trigger_recharge
        }
    else:
        explained_violations = []
        for f in violations:

            action_sequence_str = str(prism_actions)

            explanation = explain_ltl(action_sequence_str, f)
            explained_violations.append(explanation)

        return {
            "violations": explained_violations,
            "clean": False,
            "charge_pending": store.chargePending
        }
        
def explain_ltl(action_sequence, ltl_props):
    global EXPLAIN_PROMPT_PATH, EXPLAIN_SYSTEM_PROMPT
    
    # LLM violation interpretation
    client = OpenAI(api_key=os.getenv("OPENAI_API_KEY"))

    messages = [
        {"role": "system", "content": EXPLAIN_SYSTEM_PROMPT},
        {
            "role": "user",
            "content": (
                f"Action sequence: {action_sequence}\n"
                f"LTL properties: {ltl_props}\n"
                "Explanation:"
            ),
        },
    ]
    #print("messages, ", messages)
    reply = client.chat.completions.create(
        model="gpt-4o-mini",
        messages=messages,
        temperature=0.2,
    )
    #print("reply, ", reply)
    return reply.choices[0].message.content.strip()

