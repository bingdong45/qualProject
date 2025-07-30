from pathlib import Path
from datetime import datetime
import itertools
import re

from constants import *

def timestamp_name(folder: Path, stem: str = "gripper") -> Path:
    """Return a Path with timestamp; add _### suffix if needed."""
    ts = datetime.now().strftime("%Y%m%d_%H%M%S")
    candidate = folder / f"{ts}_{stem}.prism"
    for n in itertools.count(1):
        if not candidate.exists():
            return candidate
        candidate = folder / f"{ts}_{stem}_{n:03}.prism"
    return candidate

def starts_with_any(s, prefixes):
    return any(s.startswith(p) for p in prefixes)
def snake_case(s):
    return s.lower().replace(" ", "_")

def format_param_str(param_str):
    if not param_str:
        return ""
    parts = param_str.split("+")
    main = parts[0].replace(" ", "_").lower()
    return main  # You could add type info too if needed
       
def namify_entry(entry):
    if not entry:
        return ""
    
    if isinstance(entry, list):
        # Nested structure like [say, putAside]
        nested = [namify_entry(e) for e in entry]
        return "_".join(nested)
    
    if "_" in entry:
        action_part, param_part = entry.split("_", 1)
    else:
        action_part, param_part = entry, ""

    # Extract action type
    action_type_match = re.match(r"([a-zA-Z]+Type)", action_part)
    action_type = action_type_match.group(1) if action_type_match else None
    readable_name = ID2NAME.get(action_type, action_type or "Unknown")
    name_snake = snake_case(readable_name)
    
    if param_part:
        param_str = format_param_str(param_part)
        return f"{name_snake}_{param_str}"
    else:
        return name_snake

def namify(raw_list):
    result = []
    for item in raw_list:
        if not item:
            continue
        if isinstance(item, list):
            result.append(namify_entry(item))  # Join and flatten nested
        else:
            result.append(namify_entry(item))
    return result