from collections import defaultdict

#  All global state
program2actions = defaultdict(list)
seq2actions = defaultdict(list)
fallback2components = defaultdict(list)
fallbackSet2fallback = defaultdict(list)
concurrent2actions = defaultdict(list)
action2param = defaultdict(str)
action2fallbackSet = defaultdict(str)

battery20Warning = False
battery5Warning = False
chargePending = False

sensorErrorSignalActive = False
personblockErrorSignalActive = False
heavyErrorSignalActive = False
cartblockErrorSignalActive = False
packageblockErrorSignalActive = False

true_src_id = None
src_name = None
dst_id = None
dst_idx_to_mother = None
last_program_data = None

accum_battery20_flips = dict()
accum_battery5_flips = dict()
accum_sensor_flips = dict()
accum_person_block_flips = dict()

accum_person_block_len = dict()