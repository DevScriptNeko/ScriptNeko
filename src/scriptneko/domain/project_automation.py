"""Finite, explicit policies for experimental whole-project automation."""
from copy import deepcopy
from scriptneko.domain.ai_team import digest, integer, operation, identity
from scriptneko.services.edits import EditError

PRESETS = {"economy": ("translator",), "balanced": ("translator", "proofreader"),
           "thorough": ("translator", "proofreader", "lore", "coordinator")}
TERMINAL = frozenset({"completed", "completed_with_issues", "failed"})
ACTIVE = frozenset({"running", "pausing", "stopping", "paused", "needs_input", "budget_exhausted", "uncertain"})
DEFAULTS = dict(preset="balanced", max_turns=1000, max_tokens=2000000,
    max_cost_micros=10000000, max_seconds=86400, max_output_tokens=8192,
    max_input_bytes=262144, cost_per_turn_micros=100000, include_graphics=True,
    create_patch=True, allow_partial=False, enrich=True, provider="", model="", strict_cost=True)

def plan(value):
    if type(value) is not dict or set(value) != set(DEFAULTS):
        raise EditError("invalid", "Supply the complete Madman plan")
    if type(value["preset"]) is not str or value["preset"] not in PRESETS:
        raise EditError("invalid", "Unknown Madman preset")
    for key, maximum in {"max_turns":100000, "max_tokens":1000000000,
        "max_cost_micros":1000000000000, "max_seconds":604800,
        "max_output_tokens":32768, "max_input_bytes":524288,
        "cost_per_turn_micros":1000000000}.items():
        integer(value[key], 1, maximum)
    if value["max_cost_micros"] < value["cost_per_turn_micros"]:
        raise EditError("budget", "The run cannot admit even one configured request-cost ceiling")
    for key in ("include_graphics", "create_patch", "allow_partial", "enrich", "strict_cost"):
        if type(value[key]) is not bool:
            raise EditError("invalid", "Madman switches must be boolean")
    for key, limit in (("provider",64),("model",200)):
        if type(value[key]) is not str or len(value[key]) > limit or any(ord(c)<32 or 0xD800<=ord(c)<=0xDFFF for c in value[key]):
            raise EditError("invalid", "Invalid Madman provider/model")
    return deepcopy(value)

def child_operation(run_id, step_id, action="start"):
    from uuid import NAMESPACE_URL, uuid5
    return uuid5(NAMESPACE_URL, "madman:"+run_id+":"+step_id+":"+action).hex

def public_run(row):
    return {key: deepcopy(row[key]) for key in ("id","project_id","actor_id","state","revision",
        "plan","turns_used","tokens_reserved","tokens_used","cost_reserved_micros","cost_committed_micros",
        "created_at","updated_at","active_seconds","error_code","stage","steps_done","steps_total","result")}
