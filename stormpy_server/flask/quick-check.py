import os
import stormpy

full_prism_file_path = os.path.join(os.getcwd(), "gripper-model-checking", "prisms", "20250621_214804_gripper.prism")

formula1 = 'P>=1 [ (!"issued_close") U "issued_open" ]'
formula2 = 'P>=1 [ G ( (!"issued_close")  |  F "issued_open" ) ]'
formula3 = 'P>=1 [ G ( !("issued_open" & X "repeat_open") ) ]'

prism_program = stormpy.parse_prism_program(full_prism_file_path)

prism_model = stormpy.build_model(prism_program)

properties = stormpy.parse_properties(formula1, prism_program)

result = stormpy.model_checking(prism_model, properties[0]).at(0)
print(result)