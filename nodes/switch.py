from comfy_execution.graph_utils import ExecutionBlocker


class AnyType(str):
    def __ne__(self, other):
        return False


ANY = AnyType("*")


class Switch:
    SEARCH_ALIASES = ["elvax"]
    CATEGORY = "Elvax Nodes/Utilities"
    FUNCTION = "pick"
    RETURN_TYPES = (ANY,)
    RETURN_NAMES = ("output",)
    DESCRIPTION = "Choose the input to pass through. Only the selected branch runs. Click a label to rename it."

    @classmethod
    def INPUT_TYPES(cls):
        return {
            "required": {"active_input": ("INT", {"default": 1, "min": 1, "max": 32})},
            "optional": {f"input_{i}": (ANY, {"lazy": True, "forceInput": True}) for i in range(1, 33)},
        }

    def check_lazy_status(self, active_input=1, **kwargs):
        key = f"input_{active_input}"
        return [key] if key in kwargs and kwargs[key] is None else []

    def pick(self, active_input=1, **kwargs):
        key = f"input_{active_input}"
        if key not in kwargs:
            raise ValueError("Switch: connect an input and select its toggle.")
        return (kwargs[key],)


class ReverseSwitch:
    SEARCH_ALIASES = ["elvax"]
    CATEGORY = "Elvax Nodes/Utilities"
    FUNCTION = "route"
    RETURN_TYPES = (ANY,) * 32
    RETURN_NAMES = tuple(f"output_{i}" for i in range(1, 33))
    DESCRIPTION = "Send the input to the selected output. Other outputs block execution. Double-click a label to rename it."

    @classmethod
    def INPUT_TYPES(cls):
        return {"required": {
            "value": (ANY, {"forceInput": True}),
            "active_output": ("INT", {"default": 1, "min": 1, "max": 32}),
        }}

    def route(self, value, active_output=1):
        blocked = ExecutionBlocker(None)
        return tuple(value if index == active_output else blocked for index in range(1, 33))
