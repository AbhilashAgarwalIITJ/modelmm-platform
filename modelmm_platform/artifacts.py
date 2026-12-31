"""Atomic, idempotent JSON artifact publication shared by reviewed write tools."""
import json
import os
import tempfile


def publish(directory, name, value):
    destination = directory / name
    data = json.dumps(value, indent=2, ensure_ascii=False)
    with tempfile.NamedTemporaryFile(mode="w", dir=directory, encoding="utf-8") as temp:
        temp.write(data)
        temp.flush()
        os.fsync(temp.fileno())
        try:
            os.link(temp.name, destination)
        except FileExistsError:
            if destination.read_text(encoding="utf-8") != data:
                raise ValueError("Idempotency key refers to a different artifact")
    return name
