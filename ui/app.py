import os

import chainlit as cl
import httpx

GATEWAY_URL = os.getenv("AGENT_GATEWAY_URL") or (
    f"http://{os.getenv('AGENT_GATEWAY_HOST', '127.0.0.1')}:{os.getenv('AGENT_GATEWAY_PORT', '8100')}"
)
DEMO_CUSTOMERS = ["marco.bianchi@example.com", "giulia.rossi@example.com", "luca.verdi@example.com"]


async def new_client(customer_id: str) -> tuple[httpx.AsyncClient, str]:
    """Fresh cookie jar (gateway session) authenticated with a token obtained from /login."""
    client = httpx.AsyncClient(base_url=GATEWAY_URL, timeout=120)
    resp = await client.post("/login", json={"customer_id": customer_id})
    resp.raise_for_status()
    token = resp.json()["auth_token"]
    client.headers["Authorization"] = f"Bearer {token}"
    return client, token


@cl.on_chat_start
async def on_chat_start():
    settings = await cl.ChatSettings(
        [cl.input_widget.Select(id="customer_id", label="Customer", values=DEMO_CUSTOMERS, initial_index=0)]
    ).send()

    # One cookie jar per chat: the gateway session id lives in the sessionId cookie
    client, token = await new_client(settings["customer_id"])
    cl.user_session.set("client", client)

    await cl.Message(content=f"Connected to the agent gateway at {GATEWAY_URL} as **{settings['customer_id']}**.\n\nAuth token (POC): `{token}`").send()


@cl.on_settings_update
async def on_settings_update(settings):
    """Switching customer must start a fresh gateway session, since sessions are bound to a customer."""
    await cl.user_session.get("client").aclose()
    client, token = await new_client(settings["customer_id"])
    cl.user_session.set("client", client)
    await cl.Message(
        content=f"Customer changed to **{settings['customer_id']}**. New session started.\n\nAuth token (POC): `{token}`"
    ).send()


@cl.on_chat_end
async def on_chat_end():
    client = cl.user_session.get("client")
    if client:
        await client.aclose()


@cl.on_message
async def on_message(message: cl.Message):
    client: httpx.AsyncClient = cl.user_session.get("client")

    try:
        resp = await client.post(
            "/inference",
            json={"message": message.content},
        )
    except httpx.HTTPError as e:
        await cl.Message(content=f"Gateway unreachable: {e}").send()
        return

    if resp.status_code != 200:
        detail = resp.json().get("detail", resp.text) if resp.headers.get("content-type", "").startswith("application/json") else resp.text
        await cl.Message(content=f"Error {resp.status_code}: {detail}").send()
        return

    data = resp.json()
    footer = f"\n\n---\n*confidence: {data['confidence']}/10 · sources: {data['sources']}*"
    if data.get("needs_humans"):
        footer += "\n\n⚠️ **A human operator is needed.**"

    await cl.Message(content=data["answer"] + footer).send()

