"""The local WebSocket loop with text turns and a scripted extractor (fixture)."""

import json
from dataclasses import dataclass

from fastapi.testclient import TestClient

from mdrkit.planner import DISCLAIMER, ESCALATION, NO_ADVICE
from voice_intake.ws import create_app


@dataclass
class R:
    text: str


def nothing(messages, schema):
    return R(json.dumps({"value": None, "quote": ""}))


def test_call_opens_with_the_disclaimer_and_escalates_on_an_emergency():
    client = TestClient(create_app(nothing))
    with client.websocket_connect("/call") as ws:
        ws.send_json({"type": "start"})
        first = ws.receive_json()
        assert first["lines"][0] == DISCLAIMER and not first["done"]
        ws.send_json({"type": "text", "text": "What should I do? She is unconscious."})
        reply = ws.receive_json()
        assert reply["done"] and reply["lines"] == [ESCALATION]
        summary = ws.receive_json()
        assert summary["type"] == "summary" and summary["escalated"] is True
        assert summary["grounded_facts"]["event.ongoing_emergency"] is True


def test_advice_request_and_audio_off():
    client = TestClient(create_app(nothing))
    with client.websocket_connect("/call") as ws:
        ws.send_json({"type": "start"})
        ws.receive_json()
        ws.send_json({"type": "audio", "wav_b64": ""})
        assert ws.receive_json()["error"] == "audio input is off"
        ws.send_json({"type": "text", "text": "No. What should I do about the pump?"})
        reply = ws.receive_json()
        assert reply["lines"][0] == NO_ADVICE and not reply["done"]
