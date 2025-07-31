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

# def set_sensor_signal_flag(val):
#     global sensorErrorSignalActive
#     sensorErrorSignalActive = val

