import json
import sys
from pathlib import Path

from tools.fusion_mcp import _post

sid, _, _ = _post(
    {
        "jsonrpc": "2.0",
        "id": 1,
        "method": "initialize",
        "params": {
            "protocolVersion": "2024-11-05",
            "capabilities": {},
            "clientInfo": {"name": "Codex", "version": "1"},
        },
    }
)
_post({"jsonrpc": "2.0", "method": "notifications/initialized"}, sid)
script = Path(sys.argv[1]).read_text(encoding="utf-8-sig")
payload = {
    "jsonrpc": "2.0",
    "id": 3,
    "method": "tools/call",
    "params": {
        "name": "fusion_mcp_execute",
        "arguments": {
            "featureType": "script",
            "object": {"script": script, "readOnly": len(sys.argv) > 2},
        },
    },
}
print(ascii(json.loads(_post(payload, sid)[1])))
