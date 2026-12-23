"""Prepare a free individual-room SIP rule in an otherwise empty project.
This never rents, updates or releases numbers. Bind the existing number in Cloud.
"""

import argparse, asyncio
from livekit import api
from dotenv import load_dotenv
from pathlib import Path

load_dotenv(Path(__file__).parent / ".env", interpolate=False)


async def prepare(create):
    async with api.LiveKitAPI() as client:
        rules = (
            await client.sip.list_dispatch_rule(api.ListSIPDispatchRuleRequest())
        ).items
        trunks = (
            await client.sip.list_inbound_trunk(api.ListSIPInboundTrunkRequest())
        ).items
        print("Inbound trunks:", len(trunks), "Existing rules:", len(rules))
        if rules or trunks or not create:
            for r in rules:
                if any(a.agent_name == "medicare" for a in r.room_config.agents):
                    print(
                        "MediCare rule found. Attached numbers reported by SIP:",
                        len(r.numbers),
                    )
            return
        config = api.SIPDispatchRuleInfo(
            name="MediCare reception",
            hide_phone_number=True,
            rule=api.SIPDispatchRule(
                dispatch_rule_individual=api.SIPDispatchRuleIndividual(
                    room_prefix="medicare-"
                )
            ),
            room_config=api.RoomConfiguration(
                agents=[api.RoomAgentDispatch(agent_name="medicare")]
            ),
        )
        rule = await client.sip.create_dispatch_rule(
            api.CreateSIPDispatchRuleRequest(dispatch_rule=config)
        )
        print("Created MediCare reception:", bool(rule.sip_dispatch_rule_id))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--create", action="store_true")
    try:
        asyncio.run(prepare(parser.parse_args().create))
    except Exception as e:
        print("Dispatch operation failed:", type(e).__name__, getattr(e, "code", ""))
