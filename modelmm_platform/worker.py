"""Execute approved actions in a process separate from the review UI."""
import json
import time

import modelmm as core

from . import service


def work(path, provider=None, *, once=False, poll=2):
    while True:
        with service.session(path) as db:
            action = core.next_step(db)
        if action["status"] == "ready":
            try:
                result = service.advance(path, provider, expected_action=action["action"])
            except ValueError:
                # The action can go stale between polling and the transactional
                # claim. Surface a policy error for an unchanged approval.
                with service.session(path) as db:
                    if core.next_step(db) == action:
                        raise
                result = {"status": "approval_changed"}
            if once:
                return result
            print(json.dumps(result), flush=True)
        elif once:
            return action
        time.sleep(poll)
