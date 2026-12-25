# Zero-budget provider review

Checked 23 December 2026, Pakistan time. No purchase, paid upgrade, card entry, number rental or outbound call was performed. Prices and eligibility can change. Check remaining allowances before each live test.

## LiveKit

[Phone numbers](https://docs.livekit.io/telephony/start/phone-numbers/) describes inbound US local and toll-free inventory. The free Build allowance includes **one US local number and 50 incoming local minutes**. That allowance has zero incremental inbound cost when available. Do not assume a toll-free number, extra numbers, an outbound route or an unlimited line are included. The [Build quotas](https://docs.livekit.io/deploy/admin/quotas-and-limits/) describe a shared hard limit for free projects, with requests failing once exhausted. Agent time, third-party SIP time, project concurrency, media, inference and number minutes are separate meters. Check the [current pricing calculator](https://livekit.io/pricing) for other plans. Do not accept a paid quote. A free allocation is not a lifetime guarantee.

The [billing guide](https://docs.livekit.io/deploy/admin/billing/) and [provider discussion](https://community.livekit.io/t/buld-plan-what-happens-after-1-000-sip-minutes-self-hosted-agents/2187) support Build usage without automatic paid overages. Public documentation did not establish blanket Pakistani residency eligibility, a universal no-card guarantee at rental, or a complete country-by-country identity verification policy. A US inventory location does not specify who can enroll. Use the provider's normal sign-in and verification. Stop at a restriction, payment method or charge prompt. Mubashir reports an existing free-plan number. Project API authentication and successful individual-room rule creation have been verified. Assignment and actual inbound service require separate tests.

[Individual dispatch rules](https://docs.livekit.io/telephony/accepting-calls/dispatch-rule/) isolate callers in separate rooms. The agent is named `medicare`. The room prefix is `medicare-`. Even with caller identity hiding enabled, room names, provider billing and logs can include phone numbers. Use synthetic details. Never share raw logs or route real patient traffic through this local setup. The [number assignment API](https://docs.livekit.io/reference/api/projects/phone-numbers/) uses different Cloud session credentials. Use the dashboard's **Assign dispatch rule** menu with the existing number.

## Cost to a caller

The inbound allowance does not pay a mobile carrier for an international call. A Pakistani SIM dialing a US +1 number may need IDD access or credit. [Jazz prepaid international rates](https://jazz.com.pk/prepaid/international-calling-rates) distinguish US landline, mobile and other destinations. [Jazz IDD destinations](https://jazz.com.pk/international-roaming/idd-call-destinations) also shows a separate US rate. Actual tax, plan, destination classification, FX and minimum increments depend on the caller. No specific personal tariff was verified. For this zero-budget project only test a normal mobile call if the caller has confirmed zero additional cost. Use the browser console otherwise. A browser or SIP-only simulation does not satisfy public telephone acceptance.

## Deepgram Voice Agent

Telephone mode uses a managed Deepgram session and consumes account credit alongside LiveKit usage. Check the [Deepgram console](https://console.deepgram.com/) and [current pricing](https://deepgram.com/pricing) before testing. Verify free credit remains and automatic paid top-ups are disabled. Stop the worker before credit runs out. The local authentication check does not establish a remaining balance or enforce a spending limit. This integration does not change plan or billing settings. Keep calls short and use fictional details. The browser route does not start a Deepgram session.

## Groq for optional wording and legacy telephone mode

The [billing FAQ](https://console.groq.com/docs/billing-faqs) describes a free tier with a payment method required to upgrade to Developer. Do not upgrade. The [privacy policy](https://groq.com/privacy-policy) describes possible identity checks. No definitive Pakistan eligibility list or blanket phone verification exemption was found. The supplied account authenticated from this environment and its read-only models endpoint returned both configured model IDs. This establishes account access only. Billing tier, quota remaining and inference quality require separate verification.

The public [limits table](https://console.groq.com/docs/rate-limits) showed these values at review. Its surrounding wording also refers to Developer limits, so treat the signed-in free organization's [Limits page](https://console.groq.com/settings/organization/limits) as authoritative.

| Model | Requests per minute | Requests per day | Additional caps |
| --- | ---: | ---: | --- |
| whisper-large-v3-turbo | 10 | 100 | 1,800 audio seconds per hour, 7,200 per day |
| openai/gpt-oss-20b | 10 | 100 | 8,000 tokens per minute, 200,000 per day |

A call can generate many speech requests. Respect HTTP 429 and stop before the cap. [Supported models](https://console.groq.com/docs/models) and [retirements](https://console.groq.com/docs/deprecations) were checked. The free/developer Llama 3.1 8B Instant ID is retired. Whisper handles telephone audio. With `GROQ_REPLIES=true` the backend can also issue one [Groq text generation](https://console.groq.com/docs/text-chat) request for a conversational turn. A rate-limit response pauses generation and uses local wording. The signed-in account's remaining allowance and billing status have not been verified. Keep real patient details out of these services. Browser dictation may use another speech provider.

## Local components

[LiveKit Groq plugin](https://docs.livekit.io/agents/models/stt/groq/), [pipeline control](https://docs.livekit.io/agents/logic/nodes/) and [Piper](https://github.com/OHF-Voice/piper1-gpl) informed the implementation. Local Silero VAD, Piper synthesis and scikit-learn use CPU. Review the [Lessac voice model card](https://huggingface.co/rhasspy/piper-voices/tree/main/en/en_US/lessac/low) and applicable software licenses before redistributing any model or binary. No voice weights are tracked in Git.

## Emergency wording

The receptionist gives immediate generic emergency directions. The [Punjab Emergency Service](https://www.rescue.gov.pk/) identifies Rescue 1122 in Punjab. A caller's location cannot be inferred from the clinic address, a phone country code or a US number. The local emergency number setting therefore stays blank by default. Only configure a location-specific number for a verified service area. No human dispatch or clinical triage is performed.
