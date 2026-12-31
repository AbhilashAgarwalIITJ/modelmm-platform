"""Specialized agents exchange typed recommendations through the supervisor."""
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass

from .providers import ProviderError, validate_advice


@dataclass(frozen=True)
class Finding:
    agent: str
    decision: str
    note: str
    evidence: tuple[str, ...]
    source: str = "policy"


def outcome(agent, ok, good, blocked, *evidence):
    return Finding(agent, "support" if ok else "hold", good if ok else blocked, evidence)


def data_agent(context):
    stage, checks = context["stage"], context["checks"]
    if stage in {"generate", "validate"}:
        return outcome("data", True, "Restrict this tool to registered training families.", "",
                       "policy:train_scope")
    if stage == "train":
        return outcome("data", context["validated"] and checks["rights"] and checks["leakage"],
                       "Validated dataset with rights and leakage checks attested.",
                       "Record dataset rights and leakage checks before training.",
                       "tool:validation", "evidence:rights", "evidence:leakage")
    return outcome("data", True, "Use only the registered evaluation partition.", "",
                   "policy:evaluation_scope")


def training_agent(context):
    if context["stage"] != "train":
        return outcome("training", True, "This proposal does not consume a training slot.", "",
                       "policy:stage")
    return outcome("training", context["checks"]["recipe"] and context["slots_remaining"] > 0,
                   "The approved recipe is recorded and a training slot remains.",
                   "Record the training recipe and confirm that a training slot remains.",
                   "evidence:recipe", "ledger:training_slots")


def evaluator_agent(context):
    stage, checks = context["stage"], context["checks"]
    if stage == "development":
        return outcome("evaluation", checks["oracle"], "Evaluation protocol was attested.",
                       "Record oracle verification before comparing models.", "evidence:oracle")
    if stage == "sealed":
        return outcome("evaluation", checks["oracle"] and checks["holdout"] and checks["gates"]
                       and context["development_passed"] and context["development_adequate"],
                       "The screened checkpoint, holdout and release gates are ready.",
                       "Verify the oracle, sealed independence and frozen gates, and obtain "
                       "an adequate development pass.",
                       "evidence:oracle", "evidence:holdout", "evidence:gates", "tool:development")
    return outcome("evaluation", True, "Evaluation gates remain fixed for this scenario.", "",
                   "policy:gates")


def resources_agent(context):
    cost, remaining = context["cost"], context["remaining"]
    return outcome("resources", cost <= remaining, f"Reserve {cost} of {remaining} remaining units.",
                   "The proposed action exceeds the remaining budget.", "ledger:budget")


ROLES = {
    "data": (data_agent, "Review provenance, validation and split separation."),
    "training": (training_agent, "Review whether this action justifies using a training slot."),
    "evaluation": (evaluator_agent, "Review the oracle, development evidence and release gates."),
    "resources": (resources_agent, "Review whether the registered cost fits the budget."),
}


def consult(role, remit, context, provider, facts=None):
    try:
        answer = validate_advice(provider.advise(role, remit, facts if facts is not None else context))
    except ProviderError as exc:
        return Finding(role, "hold", str(exc), ("provider:error",), "llm")
    return Finding(role, answer["decision"], answer["note"], ("context:aggregate",), "llm")


def deliberate(context, provider=None):
    # Only aggregate policy facts enter this context. Tool output, notes, family
    # identifiers, credentials, commands and sealed samples stay in the runner.
    def run(item):
        role, (policy, remit) = item
        result = policy(context)
        advice = consult(role, remit, context, provider) if provider and result.decision == "support" else None
        return (result, advice) if advice else (result,)

    with ThreadPoolExecutor(max_workers=len(ROLES)) as pool:
        findings = [finding for batch in pool.map(run, ROLES.items()) for finding in batch]
    holds = [item.agent for item in findings if item.decision == "hold"]
    critic = outcome("critic", not holds, "Independent reviews support the proposed action.",
                     "Resolve objections from " + ", ".join(dict.fromkeys(holds)) + ".",
                     *(f"agent:{item.agent}" for item in findings if item.source == "policy"))
    findings.append(critic)
    if provider and critic.decision == "support":
        votes = [{"role": item.agent, "decision": item.decision, "source": item.source}
                 for item in findings[:-1]]
        findings.append(consult("critic", "Challenge the proposed action and specialist votes.",
                                context, provider, {**context, "votes": votes}))
    return findings
