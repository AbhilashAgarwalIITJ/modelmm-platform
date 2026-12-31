"""A supervised team of agents over shared, scoped evidence.

A router picks the specialists a question needs. They investigate in parallel,
each with the bounded tool-calling loop and its own tool subset. A critic records
agreement and disagreement, and the supervisor writes a verdict that never hides a
dissent. Every claim keeps the agent and evidence ids behind it.
"""
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
import re
from typing import Callable

import modelmm as core

from .agent import Agent


@dataclass(frozen=True)
class Specialist:
    name: str
    remit: str
    tools: tuple          # Tool names this specialist may use, a subset of the shared registry.
    triggers: tuple = ()  # Lowercase keywords that route a question to this specialist.
    always: bool = False  # Consulted on every question.


@dataclass
class Board:
    models: tuple
    registry: dict        # name -> AgentTool
    specialists: tuple
    limits: object = None
    max_specialists: int = 4

    def __post_init__(self):
        names = [item.name for item in self.specialists]
        core.require(len(names) == len(set(names)) and names, "Specialists need unique names")
        for item in self.specialists:
            core.require(set(item.tools) <= self.registry.keys() and item.tools,
                         f"{item.name} lists an unregistered tool")

    def select(self, question):
        """Pick the specialists a question needs. Always-on ones are included first."""
        words = set(re.findall(r"[a-z0-9]+", question.lower()))
        chosen = [item for item in self.specialists if item.always]
        for item in self.specialists:
            if item not in chosen and (set(item.triggers) & words):
                chosen.append(item)
        if not chosen:
            chosen = list(self.specialists)
        return chosen[:self.max_specialists]

    def agent_for(self, specialist):
        tools = {name: self.registry[name] for name in specialist.tools}
        from .agent import Limits
        limits = self.limits or Limits()
        return Agent(self.models, tools, limits)

    def investigate(self, question, request, *, token_budget=None):
        chosen = self.select(question)
        prompts = {item.name: f"{question}\n\nYou are the {item.name} specialist. {item.remit}" for item in chosen}

        def consult(item):
            outcome = self.agent_for(item).run(prompts[item.name], request, token_budget=token_budget)
            return item.name, outcome

        with ThreadPoolExecutor(max_workers=len(chosen)) as pool:
            findings = dict(pool.map(consult, chosen))
        return decide(chosen, findings)


def position(outcome):
    if outcome["status"] == "answered":
        return "answered"
    if outcome["status"] == "abstained":
        return "abstained"
    return "inconclusive"


def decide(chosen, findings):
    """Combine specialist findings into a verdict that keeps every dissent."""
    reports, answered, abstained, inconclusive = [], [], [], []
    usage = {"input_tokens": 0, "output_tokens": 0, "cost_microusd": 0}
    for item in chosen:
        outcome = findings[item.name]
        stance = position(outcome)
        {"answered": answered, "abstained": abstained, "inconclusive": inconclusive}[stance].append(item.name)
        for key in usage:
            usage[key] += outcome["usage"][key]
        reports.append({"specialist": item.name, "stance": stance, "answer": outcome["answer"],
                        "status": outcome["status"], "sources": outcome["sources"],
                        "evidence": outcome["evidence"]})
    disagreement = bool(answered) and bool(abstained)
    if not answered:
        verdict, confidence = "No specialist could answer from the available tools.", "none"
    elif disagreement or inconclusive:
        verdict = (f"{', '.join(answered)} answered; {', '.join(abstained + inconclusive)} could not. "
                   "Review the dissent before acting.")
        confidence = "contested"
    else:
        verdict, confidence = "All consulted specialists agree.", "agreed"
    return {"question_specialists": [item.name for item in chosen], "verdict": verdict, "confidence": confidence,
            "disagreement": disagreement, "answered": answered, "dissenting": abstained + inconclusive,
            "reports": reports, "usage": usage}
