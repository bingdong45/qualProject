from pathlib import Path
from datetime import datetime
import os

from constants import *
from store import *

from prism_writer import write_prism_for_program

import stormpy

from openai import OpenAI

def model_check_program(prism_actions, program_id, battery20_flips, battery5_flips):
    global battery20Warning, battery5Warning, chargePending

    ts_folder = Path.cwd() / "grab-model-checking" / "prisms"
    ts_folder.mkdir(exist_ok=True)

    file_ts = datetime.now(CHI).strftime("%m%d%H%M%S")
    outfile = write_prism_for_program(
        prism_actions, program_id, ts_folder, file_ts,
        battery20_flips, battery5_flips)

    ltl_file = Path.cwd() / "grab-model-checking" / "ltls.txt"
    ltl_lines = [
        f for f in ltl_file.read_text().splitlines()
    ]
    #print("ltl_lines, ",ltl_lines)

    violations = []
    prism = stormpy.parse_prism_program(str(outfile))
    model = stormpy.build_model(prism)

    active_labels = set()
    formulas = set()
    keyword_set = set()

    for state in model.states:
        active_labels.update(model.labeling.get_labels_of_state(state))

        print("active_labels, ", active_labels)

        keyword_set |= {label.lower() for label in active_labels}

    #print("battery20Warning, ", battery20Warning)




    for label in prism_actions:
        if isinstance(label, list):  # for concurrent groups
            keyword_set.update(label)
        else:
            keyword_set.add(label)


    keyword_set = {kw.lower() for kw in keyword_set if kw}


    for f in ltl_lines:
        if "battery5Warning" in f:
            if "battery5Warning" in active_labels:
                formulas.add(f)
        elif "battery20Warning" in f:
            if "battery20Warning" in active_labels:
                formulas.add(f)
        # else:
        #     # Default keyword matching for non-contextual properties
        #     if sum(1 for kw in keyword_set if kw in f) >= 2:
        #         formulas.append(f)
        else:
            # for f in ltl_lines:
            #     quoted_tokens = set(re.findall(r'"([^"]+)"', f.lower()))
            #     print("FORMULA:", f)
            #     print("QUOTED TOKENS:", quoted_tokens)
            #     print("KEYWORD SET:", keyword_set)
            #     if keyword_set & quoted_tokens:
            #         print("MATCHED")
            #         formulas.append(f)
            #     else:
            #         print("NOT MATCHED")

            for kw in keyword_set:
                for f in ltl_lines:
                    if kw in f:
                        formulas.add(f)

    print("keyword_set, ", keyword_set)
    print("formulas, ", formulas)
            

    for f in formulas:
        ok = stormpy.model_checking(model,
                                    stormpy.parse_properties(f, prism)[0]).at(0)
        
        print("f, ok, ", f, ok)
        if not ok:
            violations.append(f)



    clean = not violations
    if clean and chargePending:
        battery20Warning = battery5Warning = chargePending = False

    # Explanation (per formula, with context-aware trace if applicable)
    if clean:
        return {
            "violations": [],
            "clean": True,
            "charge_pending": chargePending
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
            "charge_pending": chargePending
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
    print("reply, ", reply)
    return reply.choices[0].message.content.strip()

