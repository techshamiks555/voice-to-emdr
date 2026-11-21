"""A minimal local WebSocket loop for one live call at a time (127.0.0.1 only).

Protocol (JSON text frames). The client sends ``{"type": "start"}``, then for each caller
turn either ``{"type": "text", "text": ...}`` or ``{"type": "audio", "wav_b64": ...}``
(16-bit PCM WAV). The server answers every frame with ``{"type": "agent", "lines": [...],
"done": bool}``, adding ``"wav_b64"`` per line when speech output is on, and a final
``{"type": "summary", ...}`` with the grounded facts when the call ends. There is no
telephony here: a phone adapter is an owner step and no public endpoint is opened.
"""

from __future__ import annotations

import base64
import datetime as dt
import uuid
from collections.abc import Callable
from typing import Any

from fastapi import FastAPI, WebSocket, WebSocketDisconnect

from mdrkit.case import fact_specs, get_fact
from voice_intake.dialogue import Extract, Session
from voice_intake.speech import Listener, Speaker, heard_utterance


def summary(session: Session) -> dict[str, Any]:
    facts = {}
    for path in fact_specs():
        g = get_fact(session.call.case, path)
        if g.status == "grounded":
            facts[path] = g.value.isoformat() if isinstance(g.value, dt.date) else g.value
    return {
        "type": "summary",
        "escalated": session.call.escalated,
        "grounded_facts": facts,
        "synthetic": True,
    }


def create_app(
    extract: Extract,
    listener: Listener | None = None,
    speaker: Speaker | None = None,
    clock: Callable[[], dt.datetime] = lambda: dt.datetime.now(dt.UTC),
) -> FastAPI:
    app = FastAPI(title="voice-intake local call loop (demonstration)")

    def speak(lines: list[str]) -> list[str] | None:
        if speaker is None:
            return None
        return [base64.b64encode(speaker.say(line).wav).decode() for line in lines]

    @app.websocket("/call")
    async def call(ws: WebSocket) -> None:
        await ws.accept()
        session: Session | None = None
        try:
            while True:
                msg = await ws.receive_json()
                kind = msg.get("type")
                if kind == "start" and session is None:
                    session = Session(f"live-{uuid.uuid4().hex[:8]}", clock(), extract)
                    lines = session.open()
                elif session is not None and kind in ("text", "audio") and not session.done:
                    if kind == "text":
                        reply = session.hear(str(msg.get("text", "")))
                    else:
                        if listener is None:
                            await ws.send_json({"type": "error", "error": "audio input is off"})
                            continue
                        heard = listener.hear(base64.b64decode(msg["wav_b64"]), session.call.clock)
                        reply = heard_utterance(
                            f"u{len(session.call.utterances) + 1:03d}", heard, session.call.clock
                        )
                        session.call.utterances.append(reply)
                        session.call.clock = reply.end_ms + 700
                    lines = session.answer(reply)
                else:
                    await ws.send_json({"type": "error", "error": "unexpected message"})
                    continue
                out: dict[str, Any] = {"type": "agent", "lines": lines, "done": session.done}
                audio = speak(lines)
                if audio is not None:
                    out["wav_b64"] = audio
                await ws.send_json(out)
                if session.done:
                    await ws.send_json(summary(session))
                    await ws.close()
                    return
        except WebSocketDisconnect:
            return

    return app
