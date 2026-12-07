"""NanoAgent verifier entrypoints (isolated, deterministic)."""
from contract import Task, Tool
from . import b3, rules

TOOLS = {
    Tool.PIN: rules, Tool.READ: rules, Tool.SAVE: rules,
    Tool.B3_READ: b3, Tool.B3_PIN: b3, Tool.B3_SAVE: b3,
}
TASKS = {Task.MAIN: rules.verify_task, Task.B3: b3.verify_task}

def verify_input(tool, value):
    key = Tool(tool)
    return TOOLS[key].verify_input(key, value)

def verify_output(tool, input_value, output_value, workspace):
    key = Tool(tool)
    return TOOLS[key].verify_output(key, input_value, output_value, workspace)

def verify_task(task, arguments, output, reference, workspace):
    return TASKS[Task(task)](arguments, output, reference, workspace)
