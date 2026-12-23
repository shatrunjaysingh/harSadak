"""The list of server messages the Hindi screens translate is up to date."""

from __future__ import annotations

import json

from scripts import export_messages


def test_the_message_list_matches_the_code():
    # Fails after adding or changing an error message: run python -m scripts.export_messages,
    # then add its Hindi to frontend/src/lib/hi-server.ts (npm run check:hi says which).
    assert json.loads(export_messages.OUT.read_text()) == export_messages.collect()


def test_values_and_health_details_are_whole_sentences():
    msgs = export_messages.collect()
    assert "{} GB free ({})" in msgs and "last finished {}" in msgs and "never" in msgs
    assert not [m for m in msgs if m[:1] in " ,."]
