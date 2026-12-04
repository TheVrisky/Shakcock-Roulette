"""Wire protocol for Shakcock Roulette LAN play.

Framing: newline-delimited JSON (UTF-8). Every message is a dict with a
"kind" field; the rest of the payload depends on the kind. All message
types are mirrored from the GameController contract so the frontend can
treat local and network matches identically.
"""

import json


MAX_MESSAGE_BYTES = 64 * 1024

# ----------------------------------------------------------------------
# Client -> server
# ----------------------------------------------------------------------
CLIENT_HELLO = "HELLO"      # {"name": str, "password": str|None,
                            #  "role": "player"|"spectator",
                            #  "resume_token": str|None, "avatar": str|None}
CLIENT_ACTION = "ACTION"    # {"action": str, ...args} (seat comes from the connection)
CLIENT_LEAVE = "LEAVE"      # {}

# ----------------------------------------------------------------------
# Server -> client
# ----------------------------------------------------------------------
SERVER_WELCOME = "WELCOME"  # {"seat": int|None, "role": str,
                            #  "lobby": {...}, "server": {...},
                            #  "resume_token": str|None}
SERVER_LOBBY = "LOBBY"      # {"lobby": {...}}
SERVER_STATE = "STATE"      # {"state": <public game state>}   (broadcast)
SERVER_RESULT = "RESULT"    # GameController-shaped response to the actor
SERVER_ERROR = "ERROR"      # {"code": str, "message": str}
SERVER_KICK = "KICK"        # {"reason": str}


class ProtocolError(Exception):
    """Raised when a raw message cannot be decoded or is malformed."""


def encode(message):
    """Serialize one message dict to newline-framed bytes."""
    return (json.dumps(message, ensure_ascii=False) + "\n").encode("utf-8")


def decode(raw):
    """Parse one JSON message dict, validating the "kind" field."""
    try:
        text = raw.decode("utf-8")
        message = json.loads(text)
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ProtocolError("undecodable message: " + str(exc)) from exc
    if not isinstance(message, dict) or "kind" not in message:
        raise ProtocolError("message must be an object with a 'kind' field")
    return message


class MessageBuffer:
    """Accumulates raw socket bytes and yields complete newline-framed
    messages, guarding against oversized payloads."""

    def __init__(self, max_bytes=MAX_MESSAGE_BYTES):
        self._data = b""
        self._max_bytes = max_bytes

    def feed(self, chunk):
        """Add a raw chunk; raises ProtocolError when the buffer overflows."""
        self._data += chunk
        if len(self._data) > self._max_bytes:
            raise ProtocolError("message too large")

    def pop_messages(self):
        """Return every complete message currently buffered, in order."""
        messages = []
        while b"\n" in self._data:
            raw, _, self._data = self._data.partition(b"\n")
            if raw.strip():
                messages.append(decode(raw))
        return messages
