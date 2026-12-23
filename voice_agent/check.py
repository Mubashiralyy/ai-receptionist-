"""Read-only provisioning checks. No phone numbers, keys or provider payloads in output."""

import asyncio
from pathlib import Path
from urllib.parse import urlparse
import os
from dotenv import load_dotenv
import httpx
from livekit import api

load_dotenv(Path(__file__).parent / ".env", interpolate=False)


async def main():
    url = os.getenv("LIVEKIT_URL", "")
    parsed = urlparse(url)
    if parsed.scheme != "wss" or not (parsed.hostname or "").endswith(".livekit.cloud"):
        print("Check LIVEKIT_URL. Expected a wss LiveKit Cloud project URL.")
    elif all(os.getenv(k) for k in ("LIVEKIT_API_KEY", "LIVEKIT_API_SECRET")):
        try:
            async with api.LiveKitAPI() as client:
                rules = await asyncio.wait_for(
                    client.sip.list_dispatch_rule(api.ListSIPDispatchRuleRequest()),
                    timeout=15,
                )
                print("LiveKit authenticated. Dispatch rules:", len(rules.items))
                for r in rules.items:
                    print(
                        "Individual:",
                        r.rule.HasField("dispatch_rule_individual"),
                        "medicare routed:",
                        any(a.agent_name == "medicare" for a in r.room_config.agents),
                        "agents:",
                        len(r.room_config.agents),
                    )
        except Exception as exc:
            print(
                "LiveKit check failed", type(exc).__name__, getattr(exc, "status", None)
            )
    if os.getenv("GROQ_API_KEY"):
        try:
            async with httpx.AsyncClient(timeout=15) as client:
                response = await client.get(
                    "https://api.groq.com/openai/v1/models",
                    headers={"Authorization": "Bearer " + os.environ["GROQ_API_KEY"]},
                )
                print("Groq models HTTP", response.status_code)
                response.raise_for_status()
                available = {m["id"] for m in response.json()["data"]}
                for m in ["whisper-large-v3-turbo", "openai/gpt-oss-20b"]:
                    print(m, m in available)
        except Exception as exc:
            print("Groq check failed", type(exc).__name__)


if __name__ == "__main__":
    asyncio.run(main())
