"""Read-only provisioning checks. No phone numbers, keys or provider payloads in output."""

import asyncio
import os
from pathlib import Path
from urllib.parse import urlparse

import httpx
from aiohttp import ClientError
from dotenv import load_dotenv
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
        except (api.TwirpError, TimeoutError, OSError, ClientError, ValueError) as exc:
            print(
                "LiveKit check failed", type(exc).__name__, getattr(exc, "status", None)
            )
    provider = os.getenv("PHONE_PROVIDER") or (
        "deepgram" if os.getenv("DEEPGRAM_API_KEY") else "groq"
    )
    print(
        "Selected phone provider",
        "Deepgram" if provider == "deepgram" else "Groq and Piper",
    )
    if provider == "deepgram":
        if not os.getenv("DEEPGRAM_API_KEY"):
            print("Missing Deepgram configuration.")
            return
        try:
            async with httpx.AsyncClient(timeout=12, trust_env=False) as client:
                response = await client.get(
                    "https://api.deepgram.com/v1/auth/token",
                    headers={
                        "Authorization": "Token " + os.environ["DEEPGRAM_API_KEY"]
                    },
                )
                print("Deepgram authentication HTTP", response.status_code)
        except httpx.HTTPError as exc:
            print("Deepgram check failed", type(exc).__name__)
    elif os.getenv("GROQ_API_KEY"):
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
        except (httpx.HTTPError, ValueError, KeyError) as exc:
            print("Groq check failed", type(exc).__name__)


if __name__ == "__main__":
    asyncio.run(main())
