#
# Copyright (c) 2026 IndustryFusion Foundation
#
# Licensed under the Apache License, Version 2.0 (the "License");
# you may not use this file except in compliance with the License.
# You may obtain a copy of the License at
#
#   http://www.apache.org/licenses/LICENSE-2.0
#
# Unless required by applicable law or agreed to in writing, software
# distributed under the License is distributed on an "AS IS" BASIS,
# WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
# See the License for the specific language governing permissions and
# limitations under the License.
#
import asyncio
import io
import json
import zipfile
from dataclasses import replace
from datetime import timedelta
from pathlib import Path
from typing import Any

import pytest
from langchain_core.messages import AIMessage
from langchain_core.runnables import RunnableLambda

from app.runs.conversation import exchange
from tests.dataspace_support import BUILDER
from tests.runs_support import MACHINE, Script, eventually, rows, running, to_confirmation
from tests.space_support import Space, connect, space_app
from xana_agent.conversation import AgentAction, MessagePlan
from xana_agent.scripted import ScriptedChatModel
from xana_agent.steps import StepFailed

pytestmark = pytest.mark.db


@pytest.fixture
def url(fresh_database):
    return fresh_database()


class Scene:
    """A connected backend with an escalated run. `space` is the dataspace; `app` the application."""

    def __init__(self, app, space, client, run_id, conversation):
        self.app, self.space, self.client, self.run_id, self.conversation = app, space, client, run_id, conversation

    async def poll(self) -> int:
        return await self.app.state.inbox.poll_once()

    async def run(self) -> dict[str, Any]:
        return (await self.client.get(f"/api/agent/status/{self.run_id}")).json()

    async def act(self, act: str, **body: Any):
        return await self.client.post(f"/api/agent/conversation-act/{self.run_id}", json={"act": act, **body})

    def messages(self, run: dict[str, Any]) -> list[dict[str, Any]]:
        return [s["output"] for s in run["steps"] if s["node"] == "message"]

    def sent_acts(self) -> list[str]:
        return [m.get("performative") or m["kind"] for m in self.space.sent[2:]]


async def scene(client, app, space) -> Scene:
    await connect(client)
    run_id = await to_confirmation(client, MACHINE)
    answer = await client.post(f"/api/agent/escalate/{run_id}")
    assert answer.status_code == 200, answer.text
    return Scene(app, space, client, run_id, space.sent[0]["conversation_id"])


def make(url, space=None, **settings):
    space = space or Space()
    return space_app(url, space, data_sharing_policy=settings.pop("tier", "minimal"), **settings), space


# ── Each performative received ──────────────────────────────────────────────


async def test_request_naming_a_capability_waits_for_the_operator_and_sends_nothing(url):
    app, space = make(url)
    async with running(app) as client:
        s = await scene(client, app, space)
        mid = space.deliver("request", s.conversation, capability="twin:history", payload={"text": "Need history"})
        assert await s.poll() == 1
        run = await s.run()
    assert run["status"] == "awaiting_operator_approval"
    assert run["data"]["request_id"] == mid and run["data"]["text"] == "Need history"
    assert run["data"]["needs_approval"][0]["category"] == "twin:history" and run["data"]["within_tier"] == []
    assert s.sent_acts() == [] and space.acks == [mid]


async def test_request_within_the_tier_waits_too(url):
    app, space = make(url)
    async with running(app) as client:
        s = await scene(client, app, space)
        space.deliver("request", s.conversation, capability="twin:direct")
        await s.poll()
        run = await s.run()
    assert run["status"] == "awaiting_operator_approval"
    assert run["data"]["within_tier"][0]["category"] == "twin:direct" and run["data"]["needs_approval"] == []
    assert s.sent_acts() == []


async def test_free_text_request_keeps_waiting_and_can_only_be_answered_with_inform(url):
    app, space = make(url)
    async with running(app) as client:
        s = await scene(client, app, space)
        mid = space.deliver("request", s.conversation, payload={"text": "What firmware?"})
        await s.poll()
        run = await s.run()
        assert run["status"] == "awaiting_machine_builder"
        message = s.messages(run)[-1]
        assert message["free_text"] is True and message["text"] == "What firmware?"
        assert (await s.act("grant")).status_code == 422
        assert (await s.act("inform", text="1.2.3")).status_code == 200
    assert space.sent[-1]["in_reply_to"] == mid


@pytest.mark.parametrize(
    ("payload", "summary", "actions"),
    [
        ({"recommendation": "Replace the filter"}, "Replace the filter", ["Replace the filter"]),
        ({"recommendation": {"summary": "Worn", "actions": ["A", "B"]}}, "Worn", ["A", "B"]),
        ({"recommendation": {"summary": "Worn"}}, "Worn", ["Worn"]),
    ],
)
async def test_inform_with_a_recommendation(url, payload, summary, actions):
    app, space = make(url)
    async with running(app) as client:
        s = await scene(client, app, space)
        space.deliver("inform", s.conversation, payload=payload)
        await s.poll()
        run = await s.run()
    assert run["status"] == "awaiting_recommendation_review"
    assert run["data"]["summary"] == summary and run["data"]["actions"] == actions


async def test_plain_inform_keeps_waiting(url):
    app, space = make(url)
    async with running(app) as client:
        s = await scene(client, app, space)
        space.deliver("inform", s.conversation, payload={"text": "Looking into it"})
        await s.poll()
        run = await s.run()
    assert run["status"] == "awaiting_machine_builder" and s.messages(run)[-1]["text"] == "Looking into it"
    assert s.messages(run)[-1]["sender"] == "machine_builder" and s.messages(run)[-1]["act"] == "inform"


@pytest.mark.parametrize("act", ["grant", "deny"])
async def test_grant_and_deny_received(url, act):
    app, space = make(url)
    async with running(app) as client:
        s = await scene(client, app, space)
        await s.act("request", text="May we have your manual?")
        space.deliver(act, s.conversation, capability="mb:confidential", in_reply_to="m-3")
        await s.poll()
        run = await s.run()
    last = s.messages(run)[-1]
    assert (
        last["act"] == act and last["capability"] == "mb:confidential" and run["status"] == "awaiting_machine_builder"
    )


async def test_cancel_withdraws_the_request_it_names(url):
    app, space = make(url)
    async with running(app) as client:
        s = await scene(client, app, space)
        mid = space.deliver("request", s.conversation, capability="twin:history")
        await s.poll()
        assert (await s.run())["status"] == "awaiting_operator_approval"
        space.deliver("cancel", s.conversation, in_reply_to=mid)
        await s.poll()
        assert (await s.run())["status"] == "awaiting_machine_builder"


@pytest.mark.parametrize(("outcome", "reopenable"), [("resolved", True), ("escalated", False), ("superseded", False)])
async def test_close_received(url, outcome, reopenable):
    app, space = make(url)
    async with running(app) as client:
        s = await scene(client, app, space)
        space.deliver("close", s.conversation, outcome=outcome, payload={"reason": "Done here"})
        await s.poll()
        run = await s.run()
    assert run["status"] == "mb_closed" and run["reopenable"] is reopenable
    assert run["data"] == {
        "outcome": outcome,
        "reason": "Done here",
        "reopenable": reopenable,
        "recorded_by": "machine_builder",
    }
    assert s.messages(run)[-1]["conv_state"] == "closed"


async def test_escalate_and_deescalate_received(url):
    app, space = make(url)
    async with running(app) as client:
        s = await scene(client, app, space)
        space.deliver("escalate", s.conversation)
        await s.poll()
        assert s.messages(await s.run())[-1]["conv_state"] == "direct_contact_machine_builder"
        space.deliver("deescalate", s.conversation)
        await s.poll()
        assert s.messages(await s.run())[-1]["conv_state"] == "open"


async def test_while_the_machine_builder_has_escalated_the_operator_cannot_deescalate(url):
    """Refused by the backend itself, before the gateway; allowed again once the machine builder de-escalates."""
    app, space = make(url)
    async with running(app) as client:
        s = await scene(client, app, space)
        space.deliver("escalate", s.conversation)
        await s.poll()
        sent = len(space.sent)
        answer = await s.act("deescalate", text="We can handle it ourselves.")
        assert answer.status_code == 409
        assert answer.json()["error"]["message"] == (
            "The machine builder has escalated this conversation, so only it can end the direct contact."
        )
        assert len(space.sent) == sent  # nothing reached the gateway
        assert s.messages(await s.run())[-1]["conv_state"] == "direct_contact_machine_builder"
        space.deliver("deescalate", s.conversation)
        await s.poll()
        assert (await s.act("escalate")).status_code == 200
        assert (await s.act("deescalate", text="Solved on site.")).status_code == 200
        assert s.sent_acts()[-2:] == ["escalate", "deescalate"]


async def test_reopen_received_on_a_closed_run(url):
    app, space = make(url)
    async with running(app) as client:
        s = await scene(client, app, space)
        space.deliver("close", s.conversation, outcome="resolved")
        await s.poll()
        space.deliver("reopen", s.conversation)
        await s.poll()
        run = await s.run()
    assert run["status"] == "awaiting_machine_builder" and s.messages(run)[-1]["conv_state"] == "open"


# ── Safe receiving ──────────────────────────────────────────────────────────


@pytest.mark.parametrize("route", ["GET /conversations/{c}", "GET /inbox/messages/{m}/download"])
async def test_a_failure_before_storing_keeps_the_message_for_the_next_poll(url, route):
    app, space = make(url)
    async with running(app) as client:
        s = await scene(client, app, space)
        mid = space.deliver("inform", s.conversation, payload={"text": "x"}, has_files=True)
        space.downloads[mid] = b"zip"
        key = route.format(c=s.conversation, m=mid)
        space.status_for[key] = 503
        assert await s.poll() == 0
        assert space.acks == [] and len(s.messages(await s.run())) == 0
        del space.status_for[key]
        assert await s.poll() == 1
        assert space.acks == [mid] and len(s.messages(await s.run())) == 1


async def test_the_database_failing_keeps_the_message(url):
    app, space = make(url)
    async with running(app) as client:
        s = await scene(client, app, space)
        mid = space.deliver("inform", s.conversation, payload={"text": "x"})
        store = app.state.runs._store
        original = store.save

        async def broken(*args, **kwargs):
            from app.memory.store import StoreUnavailable

            raise StoreUnavailable("gone")

        store.save = broken
        assert await s.poll() == 0
        assert space.acks == []
        store.save = original
        assert await s.poll() == 1
        assert space.acks == [mid]


async def test_an_ack_failing_does_not_handle_it_twice(url):
    app, space = make(url)
    async with running(app) as client:
        s = await scene(client, app, space)
        mid = space.deliver("inform", s.conversation, payload={"text": "only once"})
        space.status_for[f"POST /inbox/messages/{mid}/ack"] = 503
        await s.poll()
        await s.poll()
        del space.status_for[f"POST /inbox/messages/{mid}/ack"]
        await s.poll()
        run = await s.run()
    assert [m["text"] for m in s.messages(run)] == ["only once"] and space.acks == [mid]


async def test_stored_and_stopped_before_the_ack_appears_once_after_a_restart(url):
    space = Space()
    app, _ = make(url, space)
    async with running(app) as client:
        s = await scene(client, app, space)
        mid = space.deliver("inform", s.conversation, payload={"text": "once"})
        space.status_for[f"POST /inbox/messages/{mid}/ack"] = 503
        await s.poll()
    del space.status_for[f"POST /inbox/messages/{mid}/ack"]
    app2, _ = make(url, space)
    async with running(app2) as client:
        await connect(client)
        await app2.state.inbox.poll_once()
        run = (await client.get(f"/api/agent/status/{s.run_id}")).json()
    assert [st["output"]["text"] for st in run["steps"] if st["node"] == "message"] == ["once"]
    assert space.acks == [mid]
    assert rows(url, "SELECT count(*) FROM processed_inbox")[0][0] == 1


async def test_a_message_stored_before_archiving_is_not_added_again(url):
    app, space = make(url)
    async with running(app) as client:
        s = await scene(client, app, space)
        mid = space.deliver("inform", s.conversation, payload={"text": "only once"})
        space.status_for[f"POST /inbox/messages/{mid}/ack"] = 503
        await s.poll()
        await client.post(f"/api/agent/stop/{s.run_id}", json={})
        await client.post(f"/api/agent/archive/{s.run_id}")
        del space.status_for[f"POST /inbox/messages/{mid}/ack"]
        await s.poll()
        incident = (await client.get("/api/incidents")).json()[0]
        detail = (await client.get(f"/api/incidents/{incident['id']}")).json()
    assert [m["text"] for m in detail["conversation"]].count("only once") == 1 and space.acks == [mid]


async def test_polls_at_once_handle_a_message_once(url):
    app, space = make(url)
    async with running(app) as client:
        s = await scene(client, app, space)
        for n in range(5):
            space.deliver("inform", s.conversation, payload={"text": f"t{n}"})
        await asyncio.gather(*(s.poll() for _ in range(4)))
        run = await s.run()
    assert sorted(m["text"] for m in s.messages(run)) == [f"t{n}" for n in range(5)]
    assert len(space.acks) == 5


async def test_messages_arrive_oldest_first_whatever_the_list_order(url):
    app, space = make(url)
    async with running(app) as client:
        s = await scene(client, app, space)
        for n in range(3):
            space.deliver("inform", s.conversation, payload={"text": f"t{n}"})
        space.inbox.reverse()
        await s.poll()
        run = await s.run()
    assert [m["text"] for m in s.messages(run)] == ["t0", "t1", "t2"]


async def test_an_unknown_conversation_stays_and_others_go_on(url):
    app, space = make(url)
    async with running(app) as client:
        s = await scene(client, app, space)
        stray = space.deliver("request", "c-nobody", payload={"text": "hello"})
        ok = space.deliver("inform", s.conversation, payload={"text": "x"})
        assert await s.poll() == 1
        assert await s.poll() == 0
    assert space.acks == [ok] and stray not in space.acks


async def test_a_late_message_joins_the_archived_incident(url):
    app, space = make(url)
    async with running(app) as client:
        s = await scene(client, app, space)
        await client.post(f"/api/agent/stop/{s.run_id}", json={})
        await client.post(f"/api/agent/archive/{s.run_id}")
        mid = space.deliver("inform", s.conversation, payload={"text": "Too late?"})
        assert await s.poll() == 1
        incident = (await client.get("/api/incidents")).json()[0]
        detail = (await client.get(f"/api/incidents/{incident['id']}")).json()
    assert space.acks == [mid]
    assert detail["conversation"][-1]["text"] == "Too late?"


async def test_received_files_are_stored_and_can_be_fetched(url):
    app, space = make(url)
    async with running(app) as client:
        s = await scene(client, app, space)
        mid = space.deliver("inform", s.conversation, has_files=True, payload={"_bundle": True})
        space.downloads[mid] = b"the zip"
        await s.poll()
        message = s.messages(await s.run())[-1]
        assert message["files_url"].endswith(mid)
        del space.downloads[mid]  # retention took it: what is stored stays
        answer = await client.get(message["files_url"])
        assert answer.status_code == 200 and answer.content == b"the zip"
        assert (await client.get(f"/api/agent/message-files/{s.run_id}/nope")).status_code == 404


async def test_files_gone_for_good_do_not_hold_the_message_forever(url):
    app, space = make(url)
    async with running(app) as client:
        s = await scene(client, app, space)
        space.deliver("inform", s.conversation, has_files=True, payload={"_bundle": True})
        for _ in range(4):
            assert await s.poll() == 0
        assert await s.poll() == 1
        assert s.messages(await s.run())[-1]["files_unavailable"] is True


# ── Sending ─────────────────────────────────────────────────────────────────


@pytest.mark.parametrize(
    ("act", "state"), [("inform", "open"), ("request", "open"), ("escalate", "direct_contact_operator")]
)
async def test_acts_are_sent_shown_and_delivered(url, act, state):
    app, space = make(url)
    async with running(app) as client:
        s = await scene(client, app, space)
        answer = await s.act(act, text="Hello")
        assert answer.status_code == 200 and answer.json()["conv_state"] == state
        run = await s.run()
        last = s.messages(run)[-1]
        assert last["act"] == act and last["sender"] == "operator" and last["conv_state"] == state
        assert run["outbox"][-1] == {"message_id": last["message_id"], "status": "pending", "kind": "message"}
        space.message_status[last["message_id"]] = "notified"
        await app.state.runs.check_outbox()
        assert (await s.run())["outbox"][-1]["status"] == "delivered"
    assert space.sent[-1]["performative"] == act and space.sent[-1]["conversation_id"] == s.conversation


async def test_a_refused_act_stores_nothing_and_says_why(url):
    app, space = make(url)
    async with running(app) as client:
        s = await scene(client, app, space)
        before = len((await s.run())["steps"])
        space.status_for["POST /outbox/messages"] = 409
        refused = await s.act("inform", text="x")
        assert refused.status_code == 409
        space.status_for["POST /outbox/messages"] = 422
        assert (await s.act("inform", text="x")).status_code == 422
        space.status_for["POST /outbox/messages"] = 503
        assert (await s.act("inform", text="x")).status_code == 502
        run = await s.run()
    assert len(run["steps"]) == before and run["status"] == "awaiting_machine_builder"


async def test_invalid_acts_are_refused_before_sending(url):
    app, space = make(url)
    async with running(app) as client:
        s = await scene(client, app, space)
        before = len(space.sent)
        assert (await s.act("nonsense")).status_code == 422
        assert (await s.act("inform", text="  ")).status_code == 422
        assert (await s.act("close", outcome="maybe")).status_code == 422
    assert len(space.sent) == before


@pytest.mark.parametrize(
    ("given", "sent", "reopenable"),
    [
        ("resolved", "resolved", True),
        ("withdrawn", "withdrawn", True),
        ("failed", "failed", True),
        ("rejected", "rejected", True),
        ("timed_out", "timed_out", True),
        ("not_resolved", "failed", True),  # what earlier versions offered
    ],
)
async def test_close_with_an_outcome_stops_the_run(url, given, sent, reopenable):
    app, space = make(url)
    async with running(app) as client:
        s = await scene(client, app, space)
        answer = await s.act("close", outcome=given)
        run = await s.run()
    assert answer.json() == {"status": "stopped", "conv_state": "closed"}
    assert space.sent[-1]["outcome"] == sent and run["status"] == "stopped" and run["reopenable"] is reopenable
    assert run["data"]["outcome"] == sent


async def test_superseded_is_not_the_operators_to_choose(url):
    app, space = make(url)
    async with running(app) as client:
        s = await scene(client, app, space)
        answer = await s.act("close", outcome="superseded")
    assert answer.status_code == 422


async def test_cancel_withdraws_an_open_request_and_the_conversation_goes_on(url):
    """The protocol's cancel withdraws one earlier message; it does not close the conversation."""
    app, space = make(url)
    async with running(app) as client:
        s = await scene(client, app, space)
        asked = await s.act("request", text="Please check the cooler fan.")
        assert asked.status_code == 200
        request_id = space.sent[-1]["message_id"] if "message_id" in space.sent[-1] else None
        run = await s.run()
        own = [m for m in s.messages(run) if m["sender"] == "operator" and m["act"] == "request"]
        wrong = await s.act("cancel", in_reply_to="no-such-message")
        answer = await s.act("cancel", text="Not needed any more.", in_reply_to=own[-1]["message_id"])
        run = await s.run()
    assert wrong.status_code == 422
    assert answer.status_code == 200 and answer.json()["conv_state"] == "open"
    assert space.sent[-1]["performative"] == "cancel"
    assert space.sent[-1]["in_reply_to"] == own[-1]["message_id"] and request_id in (None, own[-1]["message_id"])
    assert run["status"] != "stopped"


async def test_cancel_without_an_open_request_is_refused(url):
    app, space = make(url)
    async with running(app) as client:
        s = await scene(client, app, space)
        run = await s.run()
        for m in [m for m in s.messages(run) if m["sender"] == "operator" and m["act"] == "request"]:
            await s.act("cancel", in_reply_to=m["message_id"])
        answer = await s.act("cancel")
    assert answer.status_code == 422 and "no open request" in answer.text


def own_requests(s: Scene, run: dict[str, Any]) -> list[str]:
    return [m["message_id"] for m in s.messages(run) if m["sender"] == "operator" and m["act"] == "request"]


async def test_cancel_without_naming_withdraws_the_only_open_request(url):
    app, space = make(url)
    async with running(app) as client:
        s = await scene(client, app, space)
        await s.act("request", text="Please check the cooler fan.")
        (request_id,) = own_requests(s, await s.run())
        answer = await s.act("cancel")
        run = await s.run()
    assert answer.status_code == 200 and answer.json()["conv_state"] == "open"
    assert space.sent[-1]["performative"] == "cancel" and space.sent[-1]["in_reply_to"] == request_id
    assert run["status"] == "awaiting_machine_builder"


async def test_cancel_without_naming_one_of_several_open_requests_is_refused(url):
    app, space = make(url)
    async with running(app) as client:
        s = await scene(client, app, space)
        await s.act("request", text="Please check the cooler fan.")
        await s.act("request", text="Please send the wiring diagram.")
        assert len(own_requests(s, await s.run())) == 2
        before = len(space.sent)
        answer = await s.act("cancel")
    assert answer.status_code == 422 and "Choose which of your open requests to withdraw." in answer.text
    assert len(space.sent) == before


async def test_cancel_naming_the_support_request_is_refused(url):
    app, space = make(url)
    async with running(app) as client:
        s = await scene(client, app, space)
        support_request = next(st for st in (await s.run())["steps"] if st["node"] == "escalate")["output"]
        await s.act("request", text="Please check the cooler fan.")
        before = len(space.sent)
        answer = await s.act("cancel", in_reply_to=support_request["message_id"])
    assert support_request["message_id"] == space.sent[1]["message_id"]
    assert answer.status_code == 422 and len(space.sent) == before


async def test_cancel_naming_an_answered_or_withdrawn_request_is_refused(url):
    app, space = make(url)
    async with running(app) as client:
        s = await scene(client, app, space)
        await s.act("request", text="Please check the cooler fan.")
        await s.act("request", text="Please send the wiring diagram.")
        await s.act("request", text="Please name the spare part.")  # still open: the refusals are about the target
        answered, withdrawn, _ = own_requests(s, await s.run())
        space.deliver("inform", s.conversation, in_reply_to=answered, payload={"text": "The fan is fine."})
        assert await s.poll() == 1
        assert (await s.act("cancel", in_reply_to=withdrawn)).status_code == 200
        before = len(space.sent)
        refused = [await s.act("cancel", in_reply_to=target) for target in (answered, withdrawn)]
    assert [answer.status_code for answer in refused] == [422, 422]
    assert len(space.sent) == before


async def test_cancel_while_the_machine_builder_escalated_is_sent_and_it_stays_escalated(url):
    app, space = make(url)
    async with running(app) as client:
        s = await scene(client, app, space)
        await s.act("request", text="Please check the cooler fan.")
        (request_id,) = own_requests(s, await s.run())
        space.deliver("escalate", s.conversation)
        await s.poll()
        answer = await s.act("cancel", in_reply_to=request_id)
        run = await s.run()
    assert answer.status_code == 200 and answer.json()["conv_state"] == "direct_contact_machine_builder"
    assert space.sent[-1]["performative"] == "cancel" and space.sent[-1]["in_reply_to"] == request_id
    assert s.messages(run)[-1]["conv_state"] == "direct_contact_machine_builder"


async def test_two_sends_at_once_one_is_refused(url):
    app, space = make(url)
    async with running(app) as client:
        s = await scene(client, app, space)
        before = len(space.sent)
        answers = await asyncio.gather(*(s.act("inform", text=f"t{n}") for n in range(4)))
        assert sorted(a.status_code for a in answers) == [200, 409, 409, 409]
    assert len(space.sent) == before + 1


async def test_a_message_arriving_during_a_send_loses_neither(url):
    app, space = make(url)
    gate = asyncio.Event()
    space.holds["POST /outbox/messages"] = gate
    async with running(app) as client:
        await connect(client)
        run_id = await to_confirmation(client, MACHINE)
        del space.holds["POST /outbox/messages"]
        answer = await client.post(f"/api/agent/escalate/{run_id}")
        assert answer.status_code == 200
        s = Scene(app, space, client, run_id, space.sent[0]["conversation_id"])
        space.holds["POST /outbox/messages"] = gate
        sending = asyncio.create_task(s.act("inform", text="ours"))
        await eventually(lambda: space.reached.get("POST /outbox/messages", 0) >= 2)
        space.deliver("request", s.conversation, capability="twin:history", payload={"text": "theirs"})
        await s.poll()
        gate.set()
        assert (await sending).status_code == 200
        run = await s.run()
    assert {m["text"] for m in s.messages(run)} >= {"ours", "theirs"}
    assert run["status"] == "awaiting_operator_approval"


# ── Grant and deny ──────────────────────────────────────────────────────────


async def requested(s, capability="twin:adjacents"):
    mid = s.space.deliver("request", s.conversation, capability=capability, payload={"text": "More please"})
    await s.poll()
    return mid


async def decide(s, approved, note=""):
    return await s.client.post(f"/api/agent/approve-data-request/{s.run_id}", json={"approved": approved, "note": note})


async def test_grant_sends_the_grant_and_only_that_data(url):
    app, space = make(url)
    async with running(app) as client:
        s = await scene(client, app, space)
        mid = await requested(s)
        answer = await decide(s, True, "For this case")
        run = await s.run()
    assert answer.json() == {"status": "awaiting_machine_builder"}
    grant, bundle = space.sent[2], space.sent[3]
    assert grant["performative"] == "grant" and grant["capability"] == "twin:adjacents" and grant["in_reply_to"] == mid
    assert grant["authorization"]["scope"] == "conversation" and grant["authorization"]["expires_at"]
    assert bundle["in_reply_to"] == mid and set(bundle["files"]) == {"related-entities.json"}
    assert space.policies == [{"consumer_id": BUILDER, "capability": "twin:adjacents", "action": "approve"}]
    check = [st for st in run["steps"] if st["node"] == "policy_check"][-1]["output"]
    assert check["request_id"] == mid and check["files"] == ["related-entities.json"]
    assert check["entities"] == [item["entity"]["id"] for item in bundle["files"]["related-entities.json"]]
    assert check["entities"] and f"{len(check['entities'])} related entities" in check["decision"]


async def test_the_entities_to_be_shared_are_named_before_the_decision(url):
    app, space = make(url)
    async with running(app) as client:
        s = await scene(client, app, space)
        await requested(s)
        before = len(space.sent)
        named = (await client.get(f"/api/agent/related-entities/{s.run_id}")).json()["entities"]
        assert len(space.sent) == before
        await decide(s, True)
        unknown = await client.get("/api/agent/related-entities/nope")
    assert named == [item["entity"]["id"] for item in space.sent[-1]["files"]["related-entities.json"]]
    assert unknown.status_code == 404


async def test_a_grant_with_no_related_entity_says_the_file_is_empty(url, monkeypatch):
    async def none(self, entity, limit):
        return []

    monkeypatch.setattr("xana_agent.testing.FakeContextSource.related", none)
    app, space = make(url)
    async with running(app) as client:
        s = await scene(client, app, space)
        await requested(s)
        await decide(s, True)
        run = await s.run()
    check = [st for st in run["steps"] if st["node"] == "policy_check"][-1]["output"]
    assert check["entities"] == [] and "file sent is empty" in check["decision"]


async def test_the_agent_sees_the_request_what_was_sent_and_its_delivery(url):
    script = ReviewScript()
    app, space = make(url, script=script)
    async with running(app) as client:
        s = await scene(client, app, space)
        mid = await requested(s)
        await decide(s, True)
        messages = exchange(app.state.runs.record(s.run_id).state)
    acts = [m["act"] for m in messages if not m.get("internal")]
    assert acts == ["support_request", "request", "grant", "data_sent"]
    sent = messages[-1]
    assert sent["in_reply_to"] == mid and sent["files"] == ["related-entities.json"] and sent["entities"]
    assert messages[0]["message_id"] == space.sent[1]["message_id"] and messages[0]["delivery"]


async def test_grant_failing_after_the_message_sends_only_the_files_again(url):
    app, space = make(url)
    async with running(app) as client:
        s = await scene(client, app, space)
        await requested(s)
        space.status_for["POST /outbox/files"] = 503
        assert (await decide(s, True)).status_code == 502
        run = await s.run()
        assert run["status"] == "awaiting_operator_approval"
        assert any(st["node"] == "grant_failed" for st in run["steps"])
        del space.status_for["POST /outbox/files"]
        assert (await decide(s, True)).status_code == 200
    assert [m.get("performative") or m["kind"] for m in space.sent[2:]] == ["grant", "files"]


async def test_policy_failing_sends_no_grant(url):
    app, space = make(url)
    async with running(app) as client:
        s = await scene(client, app, space)
        await requested(s)
        space.status_for["POST /capabilities/policy"] = 503
        assert (await decide(s, True)).status_code == 502
    assert s.sent_acts() == []


async def test_deny_sends_no_data(url):
    app, space = make(url)
    async with running(app) as client:
        s = await scene(client, app, space)
        mid = await requested(s)
        assert (await decide(s, False, "Not now")).json() == {"status": "awaiting_machine_builder"}
    assert s.sent_acts() == ["deny"] and space.sent[-1]["in_reply_to"] == mid and space.policies == []
    assert space.sent[-1]["capability"] == "twin:adjacents"


async def test_two_requests_are_decided_in_turn(url):
    app, space = make(url)
    async with running(app) as client:
        s = await scene(client, app, space)
        first = await requested(s, "twin:adjacents")
        second = await requested(s, "twin:history")
        assert (await s.run())["data"]["request_id"] == first
        await decide(s, False)
        run = await s.run()
        assert run["status"] == "awaiting_operator_approval" and run["data"]["request_id"] == second


async def test_deciding_without_a_request_is_a_conflict(url):
    app, space = make(url)
    async with running(app) as client:
        s = await scene(client, app, space)
        assert (await decide(s, True)).status_code == 409


# ── Recommendations ─────────────────────────────────────────────────────────


async def recommended(s):
    s.space.deliver("inform", s.conversation, payload={"recommendation": {"summary": "Worn", "actions": ["Replace"]}})
    await s.poll()


async def reply(s, action, message=""):
    return await s.client.post(
        f"/api/agent/recommendation-reply/{s.run_id}", json={"action": action, "message": message}
    )


async def test_resolved_closes_and_completes(url):
    app, space = make(url)
    async with running(app) as client:
        s = await scene(client, app, space)
        await recommended(s)
        assert (await reply(s, "resolved")).json() == {"status": "completed"}
        run = await s.run()
    assert space.sent[-1]["performative"] == "close" and space.sent[-1]["outcome"] == "resolved"
    assert run["status"] == "completed" and run["data"]["recommended_action"] == "Replace"
    assert run["data"]["resolved_by"] == "Builder GmbH"


@pytest.mark.parametrize(("action", "act"), [("still_failing", "inform"), ("escalate", "escalate")])
async def test_other_answers_send_and_wait(url, action, act):
    app, space = make(url)
    async with running(app) as client:
        s = await scene(client, app, space)
        await recommended(s)
        assert (await reply(s, action)).json() == {"status": "awaiting_machine_builder"}
    assert space.sent[-1]["performative"] == act


async def test_an_unknown_answer_and_no_recommendation(url):
    app, space = make(url)
    async with running(app) as client:
        s = await scene(client, app, space)
        assert (await reply(s, "resolved")).status_code == 409
        await recommended(s)
        assert (await reply(s, "shrug")).status_code == 422
    assert s.sent_acts() == []


# ── Status and closing ──────────────────────────────────────────────────────


async def test_checking_finds_it_closed(url):
    app, space = make(url)
    async with running(app) as client:
        s = await scene(client, app, space)
        space.conversations[s.conversation] = {"state": "CLOSED_RESOLVED", "outcome": "resolved"}
        answer = await client.post(f"/api/agent/refresh-conversation/{s.run_id}")
        run = await s.run()
    assert answer.json() == {"status": "mb_closed"} and run["data"]["outcome"] == "resolved"


async def test_recording_a_close_sends_nothing(url):
    app, space = make(url)
    async with running(app) as client:
        s = await scene(client, app, space)
        before = len(space.sent)
        body = {"outcome": "resolved", "reason": "They called"}
        assert (await client.post(f"/api/agent/record-close/{s.run_id}", json=body)).json() == {"status": "mb_closed"}
        run = await s.run()
        refused = await client.post(f"/api/agent/record-close/{s.run_id}", json=body)
    assert len(space.sent) == before and run["data"]["recorded_by"] == "operator"
    assert s.messages(run)[-1]["recorded_by_operator"] is True and refused.status_code == 409


async def test_recording_a_close_as_not_resolved_records_it_as_failed(url):
    app, space = make(url)
    async with running(app) as client:
        s = await scene(client, app, space)
        before = len(space.sent)
        body = {"outcome": "not_resolved", "reason": "They cannot fix it"}
        answer = await client.post(f"/api/agent/record-close/{s.run_id}", json=body)
        run = await s.run()
    assert answer.json() == {"status": "mb_closed"} and len(space.sent) == before
    assert run["data"]["outcome"] == "failed" and s.messages(run)[-1]["outcome"] == "failed"


async def test_a_send_accepted_and_not_stored_is_added_after_a_restart(url):
    space = Space()
    app, _ = make(url, space)
    async with running(app) as client:
        s = await scene(client, app, space)
        # Sent, as far as the gateway knows, without this backend having stored it.
        space.sent.append(
            {
                "message_id": "m-lost",
                "conversation_id": s.conversation,
                "performative": "inform",
                "payload": {"text": "Lost on the way"},
                "kind": "message",
            }
        )
        space.message_status["m-lost"] = "notified"
    app2, _ = make(url, space)
    async with running(app2) as client:
        await connect(client)
        await app2.state.inbox.poll_once()
        await app2.state.inbox.poll_once()
        run = (await client.get(f"/api/agent/status/{s.run_id}")).json()
    found = [st["output"] for st in run["steps"] if st["node"] == "message"]
    assert [m["text"] for m in found] == ["Lost on the way"]
    assert run["outbox"][-1]["message_id"] == "m-lost"


async def test_a_restart_in_mid_conversation_loses_nothing(url):
    space = Space()
    app, _ = make(url, space)
    async with running(app) as client:
        s = await scene(client, app, space)
        mid = space.deliver("request", s.conversation, capability="twin:history", payload={"text": "History?"})
        await s.poll()
        before = await s.run()
        later = space.deliver("inform", s.conversation, payload={"text": "While you were away"})
    app2, _ = make(url, space)
    async with running(app2) as client:
        await connect(client)
        await app2.state.inbox.poll_once()
        run = (await client.get(f"/api/agent/status/{s.run_id}")).json()
    assert run["status"] == before["status"] == "awaiting_operator_approval" and run["data"]["request_id"] == mid
    texts = [
        st["output"]["text"] for st in run["steps"] if st["node"] == "message" and st["output"]["sender"] != "agent"
    ]
    assert texts == ["History?", "While you were away"]
    assert later in space.acks


# ── Stop and reopen ─────────────────────────────────────────────────────────


async def test_stop_sends_close_withdrawn_and_can_be_reopened(url):
    app, space = make(url)
    async with running(app) as client:
        s = await scene(client, app, space)
        assert (await client.post(f"/api/agent/stop/{s.run_id}", json={"reason": "Fixed it"})).json() == {
            "status": "stopped"
        }
        run = await s.run()
        assert space.sent[-1]["performative"] == "close" and space.sent[-1]["outcome"] == "withdrawn"
        assert run["reopenable"] is True and run["data"]["outcome"] == "withdrawn"
        assert (await client.post(f"/api/agent/reopen/{s.run_id}")).json() == {"status": "awaiting_machine_builder"}
    assert space.sent[-1]["performative"] == "reopen"


async def test_stop_with_the_gateway_failing_stops_and_closes_later(url):
    app, space = make(url)
    async with running(app) as client:
        s = await scene(client, app, space)
        before = len(space.sent)
        space.status_for["POST /outbox/messages"] = 503
        assert (await client.post(f"/api/agent/stop/{s.run_id}", json={})).json() == {"status": "stopped"}
        run = await s.run()
        assert run["status"] == "stopped" and run["data"]["close_pending"] is True and run["data"]["close_problem"]
        assert len(space.sent) == before
        await s.poll()
        assert len(space.sent) == before
        del space.status_for["POST /outbox/messages"]
        await s.poll()
        assert len(space.sent) == before, "a failed repeat waits before the next"
        now = app.state.runs._now
        app.state.runs._now = lambda: now() + timedelta(seconds=61)
        await s.poll()
        run = await s.run()
        assert space.sent[-1]["outcome"] == "withdrawn" and "close_pending" not in run["data"]
        await s.poll()
    assert len(space.sent) == before + 1


async def test_stop_of_a_run_without_a_conversation_sends_nothing(url):
    app, space = make(url)
    async with running(app) as client:
        await connect(client)
        run_id = await to_confirmation(client, MACHINE)
        assert (await client.post(f"/api/agent/stop/{run_id}", json={})).status_code == 200
        assert (await client.post(f"/api/agent/reopen/{run_id}")).status_code == 409
    assert space.sent == []


@pytest.mark.parametrize("outcome", ["escalated", "superseded"])
async def test_not_reopenable_after_those_outcomes(url, outcome):
    app, space = make(url)
    async with running(app) as client:
        s = await scene(client, app, space)
        space.deliver("close", s.conversation, outcome=outcome)
        await s.poll()
        before = len(space.sent)
        assert (await client.post(f"/api/agent/reopen/{s.run_id}")).status_code == 409
        assert len(space.sent) == before


async def test_reopening_an_incident_continues_its_conversation(url):
    app, space = make(url)
    async with running(app) as client:
        s = await scene(client, app, space)
        space.deliver("inform", s.conversation, payload={"text": "From before"})
        await s.poll()
        await client.post(f"/api/agent/stop/{s.run_id}", json={})
        await client.post(f"/api/agent/archive/{s.run_id}")
        incident = (await client.get("/api/incidents")).json()[0]
        detail = (await client.get(f"/api/incidents/{incident['id']}")).json()
        assert [m["text"] for m in detail["conversation"]][0] == "From before"
        assert detail["conversation_state"] == "closed"
        new = (await client.post(f"/api/incidents/{incident['id']}/reopen")).json()["run_id"]
        run = (await client.get(f"/api/agent/status/{new}")).json()
        assert run["status"] == "awaiting_machine_builder" and run["escalation"]["ref"] == detail["escalation"]["ref"]
        assert space.sent[-1]["performative"] == "reopen" and space.sent[-1]["conversation_id"] == s.conversation
        assert any(st["output"].get("text") == "From before" for st in run["steps"] if st["node"] == "message")
        # What arrives now goes to the new run.
        space.deliver("inform", s.conversation, payload={"text": "After"})
        await s.poll()
        run = (await client.get(f"/api/agent/status/{new}")).json()
        assert [st["output"]["text"] for st in run["steps"] if st["node"] == "message"][-1] == "After"


@pytest.mark.parametrize("outcome", ["escalated", "superseded"])
async def test_an_incident_not_reopenable(url, outcome):
    app, space = make(url)
    async with running(app) as client:
        s = await scene(client, app, space)
        space.deliver("close", s.conversation, outcome=outcome)
        await s.poll()
        await client.post(f"/api/agent/archive/{s.run_id}")
        incident = (await client.get("/api/incidents")).json()[0]
        before = len(space.sent)
        refused = await client.post(f"/api/incidents/{incident['id']}/reopen")
        assert refused.status_code == 409 and f"closed as {outcome}" in refused.json()["error"]["message"]
        assert incident["outcome"] == "mb_closed"
    assert len(space.sent) == before


# ── The agent, through the service ──────────────────────────────────────────


class ReviewScript(Script):
    """Answers the agent's question from a list; `broken` makes it fail."""

    def __init__(self, actions=None):
        super().__init__()
        self.actions = list(actions or [])
        self.broken = False

    def answers(self):
        return super().answers() | {AgentAction: self.action}

    def action(self, prompt):
        if self.broken:
            raise StepFailed("conversation", "The model is away.")
        if self.actions:
            return self.actions.pop(0)
        return {"tool": "set_response", "arguments": {"text": "Noted."}}


PUMP = "urn:ngsi-ld:Component:press-01-pump"
NO_MESSAGE = {"asks": "", "inform": False, "request": False, "escalate": False, "deescalate": False, "close": "no"}


class ToolModel(ScriptedChatModel):
    """Once `native`, a model with tool calls of its own: answers a dialogue from `said`, tool calls as (name,
    arguments) or text. Before, the scripted model the diagnosis runs with."""

    said: list = []
    native: bool = False

    @property
    def _llm_type(self):
        return "anthropic-chat" if self.native else super()._llm_type

    def bind_tools(self, tools, **kwargs):
        def answer(thread):
            now = self.said.pop(0) if len(self.said) > 1 else self.said[0]
            if isinstance(now, str):
                return AIMessage(now)
            return AIMessage("", tool_calls=[{"name": now[0], "args": now[1], "id": "c0"}])

        return RunnableLambda(answer)


class NativeScript(Script):
    """The scripted diagnosis, and an incident agent model with tool calls whose first step decides `plan`."""

    def __init__(self, said, plan):
        super().__init__()
        self.said, self.message_plan = said, NO_MESSAGE | {"data": False, "show": "nothing"} | plan

    def model(self):
        answers = self.answers() | {MessagePlan: lambda prompt: self.message_plan}
        self.llm = ToolModel(answers=answers, said=list(self.said))
        return self.llm


def reviewed(app, run_id, message_id) -> bool:
    steps = app.state.runs.record(run_id).state.steps
    return any(st["output"].get("reviewed_for") == message_id for st in steps if st["node"] == "message")


async def test_asking_sends_nothing_and_is_kept(url):
    script = ReviewScript()
    app, space = make(url, script=script)
    async with running(app) as client:
        s = await scene(client, app, space)
        before = len(space.sent)
        answer = await client.post(f"/api/agent/ask/{s.run_id}", json={"message": "What now?"})
        run = await s.run()
    assert answer.json() == {"reply": "Noted.", "show_messages": None} and len(space.sent) == before
    assert [(m["sender"], m["act"], m["internal"]) for m in s.messages(run)] == [
        ("operator", "question", True),
        ("agent", "answer", True),
    ]


async def test_a_send_tool_only_suggests(url):
    script = ReviewScript(
        [
            {"tool": "send_inform", "arguments": {"text": "Draft"}},
            {"tool": "send_close", "arguments": {"outcome": "resolved", "text": "Bye"}},
            {"tool": "set_response", "arguments": {"text": "Prepared."}},
        ]
    )
    app, space = make(url, script=script)
    async with running(app) as client:
        s = await scene(client, app, space)
        before = len(space.sent)
        await client.post(f"/api/agent/ask/{s.run_id}", json={"message": "Draft something"})
        run = await s.run()
    assert len(space.sent) == before
    suggest = [st for st in run["steps"] if st["node"] == "suggest"][-1]["output"]["suggestions"]
    assert [item["act"] for item in suggest] == ["inform", "close"]


async def test_the_next_question_has_the_earlier_ones_after_a_restart(url):
    seen = []
    script = ReviewScript()
    original = script.action

    def watching(prompt):
        seen.append(str(prompt))
        return original(prompt)

    script.action = watching
    space = Space()
    app, _ = make(url, space, script=script)
    async with running(app) as client:
        s = await scene(client, app, space)
        await client.post(f"/api/agent/ask/{s.run_id}", json={"message": "The first question"})
    app2, _ = make(url, space, script=script)
    async with running(app2) as client:
        await connect(client)
        await client.post(f"/api/agent/ask/{s.run_id}", json={"message": "The second question"})
    assert "The first question" in seen[-1] and "Noted." in seen[-1]


async def test_a_model_failing_on_a_question_keeps_it(url):
    script = ReviewScript()
    script.broken = True
    app, space = make(url, script=script)
    async with running(app) as client:
        s = await scene(client, app, space)
        answer = await client.post(f"/api/agent/ask/{s.run_id}", json={"message": "Anyone?"})
        assert answer.status_code == 503
        assert s.messages(await s.run())[-1]["text"] == "Anyone?"
        script.broken = False
        assert (await client.post(f"/api/agent/ask/{s.run_id}", json={"message": "Now?"})).status_code == 200


async def test_questions_at_once_and_before_escalating(url):
    gate = asyncio.Event()
    script = ReviewScript()

    async def slow(prompt):
        await gate.wait()
        return {"tool": "set_response", "arguments": {"text": "Slowly."}}

    script.action = slow
    app, space = make(url, script=script)
    async with running(app) as client:
        await connect(client)
        early = await to_confirmation(client, MACHINE)
        assert (await client.post(f"/api/agent/ask/{early}", json={"message": "x"})).status_code == 409
        assert (await client.post(f"/api/agent/escalate/{early}")).status_code == 200
        first = asyncio.create_task(client.post(f"/api/agent/ask/{early}", json={"message": "one"}))
        await eventually(lambda: app.state.runs.record(early).asking)
        assert (await client.post(f"/api/agent/ask/{early}", json={"message": "two"})).status_code == 409
        gate.set()
        assert (await first).status_code == 200


async def test_a_review_follows_a_data_request_and_its_failure_changes_nothing(url):
    script = ReviewScript()
    app, space = make(url, script=script)
    async with running(app) as client:
        s = await scene(client, app, space)
        mid = await requested(s)
        await eventually(
            lambda: any(
                m.get("reviewed_for") == mid
                for m in s.app.state.runs.record(s.run_id).state.steps
                and [st["output"] for st in s.app.state.runs.record(s.run_id).state.steps if st["node"] == "message"]
            )
        )
        script.broken = True
        other = await requested(s, "twin:history")
        await asyncio.sleep(0.1)
        run = await s.run()
    assert run["status"] == "awaiting_operator_approval"
    assert not any(m.get("reviewed_for") == other for m in s.messages(run))
    assert other in {m["message_id"] for m in s.messages(run)}


async def test_a_review_missed_is_done_after_a_restart(url):
    script = ReviewScript()
    script.broken = True
    space = Space()
    app, _ = make(url, space, script=script)
    async with running(app) as client:
        s = await scene(client, app, space)
        mid = await requested(s)
    script.broken = False
    app2, _ = make(url, space, script=script)
    async with running(app2) as client:
        await connect(client)
        await app2.state.inbox.poll_once()
        await eventually(
            lambda: any(
                st["output"].get("reviewed_for") == mid
                for st in app2.state.runs.record(s.run_id).state.steps
                if st["node"] == "message"
            )
        )


# ── What stays out ──────────────────────────────────────────────────────────


def test_the_agent_package_has_no_way_to_the_gateway():
    package = Path(__file__).resolve().parents[1] / "agent" / "xana_agent"
    for path in package.rglob("*.py"):
        text = path.read_text()
        for word in ("/outbox", "GatewayClient", "app.dataspace", "send_message"):
            assert word not in text, f"{path} holds {word}"


def test_the_diagnostic_workflow_stays_read_only():
    package = Path(__file__).resolve().parents[1] / "agent" / "xana_agent"
    for name in ("workflow.py", "steps/observe.py", "steps/validate.py"):
        assert "conversation" not in (package / name).read_text()
    assert json.loads((package / "conversation" / "cases.json").read_text())


@pytest.mark.parametrize(("tool", "shown"), [("open_inbox", "inbox"), ("open_outbox", "outbox")])
async def test_the_agent_can_have_the_messages_shown(url, tool, shown):
    script = ReviewScript()
    app, space = make(url, script=script)
    async with running(app) as client:
        s = await scene(client, app, space)
        script.actions = [
            {"tool": tool, "arguments": {}},
            {"tool": "set_response", "arguments": {"text": "Here they are."}},
        ]
        answer = await client.post(f"/api/agent/ask/{s.run_id}", json={"message": "Show me the messages"})
    assert answer.json() == {"reply": "Here they are.", "show_messages": shown}


async def test_opening_both_shows_the_later_one(url):
    script = ReviewScript()
    app, space = make(url, script=script)
    async with running(app) as client:
        s = await scene(client, app, space)
        answers = []
        for first, then in (("open_outbox", "open_inbox"), ("open_inbox", "open_outbox")):
            script.actions = [
                {"tool": first, "arguments": {}},
                {"tool": then, "arguments": {}},
                {"tool": "set_response", "arguments": {"text": "Here they are."}},
            ]
            answers.append((await client.post(f"/api/agent/ask/{s.run_id}", json={"message": "Show both"})).json())
    assert [a["show_messages"] for a in answers] == ["inbox", "outbox"]


async def test_showing_the_outbox_decided_by_the_first_step_reaches_the_screen(url):
    script = NativeScript(["Two messages went out."], {"asks": "show what we sent", "show": "outbox"})
    app, space = make(url, script=script)
    async with running(app) as client:
        s = await scene(client, app, space)
        script.llm.native = True
        answer = await client.post(f"/api/agent/ask/{s.run_id}", json={"message": "Show me what we sent"})
    assert answer.json() == {"reply": "Two messages went out.", "show_messages": "outbox"}


# ── Data with a message ──────────────────────────────────────────────────────


async def act(s, **body):
    return await s.client.post(
        f"/api/agent/conversation-act/{s.run_id}", json={"act": "inform", "text": "Here.", **body}
    )


async def preview_of(s, **body) -> dict[str, Any]:
    """What a message with entities would send, as the backend answers it without the operator's confirmation."""
    answer = await act(s, **body)
    assert answer.status_code == 428, answer.text
    return answer.json()["error"]["details"]["preview"]


async def confirmed(s, carry_over=False, **body):
    """A message with entities, sent as the operator confirmed its preview."""
    preview = await preview_of(s, **body)
    return await act(s, confirmation={"digest": preview["digest"], "carry_over": carry_over}, **body)


def data_step(run: dict[str, Any]) -> dict[str, Any]:
    return [st for st in run["steps"] if st["node"] == "policy_check"][-1]["output"]


def on_request(space, capability="twin:direct", status="on-request"):
    space.access_here[BUILDER] = [{"capability": capability, "status": status}]


async def test_a_message_with_entities_sends_their_data_first_and_keeps_a_copy(url):
    app, space = make(url, tier="adjacent")
    async with running(app) as client:
        s = await scene(client, app, space)
        [first, *_] = (await client.get(f"/api/agent/related-entities/{s.run_id}")).json()["entities"]
        before = len(space.sent)
        assert (await confirmed(s, entities=[first, first])).status_code == 200
        run = await s.run()
        data, message = space.sent[before:]
        copy = await client.get(f"/api/agent/message-files/{s.run_id}/{data['message_id']}")
    assert data["capability"] == "twin:adjacents" and data["conversation_id"] == message["conversation_id"]
    [sent] = data["files"]["entities.json"]
    assert sent["entity"]["id"] == first and len(sent["entity"]) > 2 and "active_alerts" in sent
    assert message["performative"] == "inform" and message["payload"] == {"text": "Here."}
    assert space.policies == []  # the builder may have it already
    step = data_step(run)
    assert step["approval"] == "unchanged" and "access is unchanged" in step["decision"]
    assert step["entities"] == [first] and step["message_id"] == data["message_id"] and "1 entity" in step["decision"]
    assert run["steps"][-1]["output"]["entities"] == [first]
    assert {o["message_id"] for o in run["outbox"]} >= {data["message_id"], message["message_id"]}
    with zipfile.ZipFile(io.BytesIO(copy.content)) as archive:
        assert json.loads(archive.read("entities.json")) == [sent]


async def test_a_copy_above_the_stored_file_limit_is_not_kept_and_the_step_says_so(url, monkeypatch):
    monkeypatch.setattr("app.runs.conversation.MAX_STORED_FILE", 10)
    app, space = make(url, tier="adjacent")
    async with running(app) as client:
        s = await scene(client, app, space)
        [first, *_] = (await client.get(f"/api/agent/related-entities/{s.run_id}")).json()["entities"]
        before = len(space.sent)
        assert (await confirmed(s, entities=[first])).status_code == 200
        data, message = space.sent[before:]
        step = [st for st in (await s.run())["steps"] if st["node"] == "policy_check"][-1]["output"]
        copy = await client.get(f"/api/agent/message-files/{s.run_id}/{data['message_id']}")
    assert message["performative"] == "inform"  # the data and the message still went
    assert step["files"] and "files_url" not in step  # what went out is still listed
    assert step["copy_not_kept"] == "The copy of what was sent is larger than 0 MB and was not kept."
    assert copy.status_code == 404


async def test_a_text_that_names_an_entity_sends_no_data(url):
    app, space = make(url)
    async with running(app) as client:
        s = await scene(client, app, space)
        before = len(space.sent)
        await act(s, text="The adjacent machine is urn:ngsi-ld:Component:press-01-pump.")
        seen = exchange(app.state.runs.record(s.run_id).state)[-1]
    assert [m["kind"] for m in space.sent[before:]] == ["message"]
    assert seen["entity_data_attached"] == "none: the text only"


async def test_the_machines_own_data_goes_under_its_own_capability(url):
    app, space = make(url)
    async with running(app) as client:
        s = await scene(client, app, space)
        assert (await confirmed(s, entities=[MACHINE])).status_code == 200
    assert space.sent[-2]["capability"] == "twin:direct"


@pytest.mark.parametrize(
    ("body", "said"),
    [
        ({"entities": ["urn:ngsi-ld:Machine:lathe-07"]}, "linked to it can be sent"),
        ({"act": "escalate", "entities": [MACHINE]}, "Only an inform or a request"),
    ],
)
async def test_data_that_may_not_go_is_refused_before_anything_is_sent(url, body, said):
    app, space = make(url)
    async with running(app) as client:
        s = await scene(client, app, space)
        before = len(space.sent)
        answer = await act(s, **body)
    assert answer.status_code == 422 or answer.status_code == 400
    assert said in answer.text and len(space.sent) == before


async def test_a_text_failing_after_its_data_says_so_and_the_data_stays_recorded(url):
    app, space = make(url)
    async with running(app) as client:
        s = await scene(client, app, space)
        space.status_for["POST /outbox/messages"] = 503
        answer = await confirmed(s, entities=[MACHINE])
        run = await s.run()
    assert answer.status_code >= 500 and "The data was sent, but the text was not" in answer.text
    assert run["steps"][-1]["node"] == "policy_check" and run["steps"][-1]["output"]["entities"] == [MACHINE]


async def test_a_grant_keeps_a_copy_of_what_was_sent(url):
    app, space = make(url)
    async with running(app) as client:
        s = await scene(client, app, space)
        await requested(s)
        await decide(s, True)
        step = [st for st in (await s.run())["steps"] if st["node"] == "policy_check"][-1]["output"]
        copy = await client.get(step["files_url"])
    assert step["message_id"] == space.sent[-1]["message_id"]
    with zipfile.ZipFile(io.BytesIO(copy.content)) as archive:
        assert json.loads(archive.read("related-entities.json")) == space.sent[-1]["files"]["related-entities.json"]


async def test_data_the_builder_may_not_have_yet_is_approved_for_this_send_only_and_taken_back(url):
    app, space = make(url)
    async with running(app) as client:
        s = await scene(client, app, space)
        on_request(space)
        before = len(space.sent)
        assert (await confirmed(s, entities=[MACHINE])).status_code == 200
        step = data_step(await s.run())
    assert [m["kind"] for m in space.sent[before:]] == ["files", "message"]
    assert [(p["capability"], p["action"]) for p in space.policies] == [
        ("twin:direct", "approve"),
        ("twin:direct", "reset"),
    ]
    assert step["approval"] == "taken_back" and "taken back after it" in step["decision"]


async def test_with_carry_over_confirmed_the_approval_stays_for_later_requests(url):
    app, space = make(url)
    async with running(app) as client:
        s = await scene(client, app, space)
        on_request(space)
        assert (await confirmed(s, carry_over=True, entities=[MACHINE])).status_code == 200
        step = data_step(await s.run())
    assert space.policies == [{"consumer_id": BUILDER, "capability": "twin:direct", "action": "approve"}]
    assert step["approval"] == "kept" and "kept for later support requests to Builder GmbH" in step["decision"]


async def test_entity_data_without_the_operators_confirmation_is_refused_with_what_would_go(url):
    app, space = make(url, tier="adjacent")
    async with running(app) as client:
        s = await scene(client, app, space)
        [first, *_] = (await client.get(f"/api/agent/related-entities/{s.run_id}")).json()["entities"]
        on_request(space, "twin:adjacents")
        before = len(space.sent)
        answer = await act(s, entities=[first])
        steps = len((await s.run())["steps"])
        unchanged = len((await s.run())["steps"]) == steps
    assert answer.status_code == 428 and "Confirm which data goes to Builder GmbH first" in answer.text
    preview = answer.json()["error"]["details"]["preview"]
    assert preview["receiver"] == {"id": BUILDER, "name": "Builder GmbH"} and preview["entities"] == [first]
    assert preview["capability"] == "twin:adjacents" and preview["tier"] == "adjacent"
    assert preview["files"] == ["entities.json"] and preview["approval_needed"] is True and preview["digest"]
    assert len(space.sent) == before and space.policies == [] and unchanged


async def test_a_confirmation_that_does_not_match_what_would_go_is_refused(url):
    app, space = make(url, tier="adjacent")
    async with running(app) as client:
        s = await scene(client, app, space)
        [first, second, *_] = (await client.get(f"/api/agent/related-entities/{s.run_id}")).json()["entities"]
        other_data = await preview_of(s, entities=[first])
        before = len(space.sent)
        refusals = [await act(s, entities=[second], confirmation={"digest": other_data["digest"]})]
        rec = app.state.runs.record(s.run_id)
        mine = await preview_of(s, entities=[first])
        escalation = rec.state.escalation
        rec.state = replace(rec.state, escalation={**escalation, "recipient": {"id": "urn:other", "name": "Other"}})
        refusals.append(await act(s, entities=[first], confirmation={"digest": mine["digest"]}))
        rec.state = replace(rec.state, escalation=escalation)
        on_request(space, "twin:adjacents")  # the access changed since the preview: an approval would be needed
        refusals.append(await act(s, entities=[first], confirmation={"digest": mine["digest"]}))
    assert [r.status_code for r in refusals] == [409, 409, 409]
    assert all("The confirmation is for other data" in r.text for r in refusals)
    assert refusals[1].json()["error"]["details"]["preview"]["receiver"]["id"] == "urn:other"
    assert len(space.sent) == before and space.policies == []


async def test_an_explicit_denial_is_never_overridden_even_with_a_confirmation(url):
    app, space = make(url)
    async with running(app) as client:
        s = await scene(client, app, space)
        on_request(space)
        preview = await preview_of(s, entities=[MACHINE])
        on_request(space, status="denied")
        before = len(space.sent)
        unconfirmed = await act(s, entities=[MACHINE])
        answer = await act(s, entities=[MACHINE], confirmation={"digest": preview["digest"], "carry_over": True})
    for refused in (unconfirmed, answer):
        assert refused.status_code == 409 and "Builder GmbH is denied access to" in refused.text
        assert refused.json()["error"]["details"]["refused"] == "denied"
    assert len(space.sent) == before and space.policies == []


async def test_a_tier_that_excludes_the_data_refuses_it_naming_the_tier(url):
    app, space = make(url)  # minimal: the machine's own data only
    async with running(app) as client:
        s = await scene(client, app, space)
        [first, *_] = (await client.get(f"/api/agent/related-entities/{s.run_id}")).json()["entities"]
        before = len(space.sent)
        answers = [await act(s, entities=[first]), await act(s, entities=[first], confirmation={"digest": "x"})]
    for answer in answers:
        assert answer.status_code == 409 and "The data-sharing tier minimal doesn't include" in answer.text
        details = answer.json()["error"]["details"]
        assert details == {"refused": "tier", "tier": "minimal", "capability": "twin:adjacents"}
    assert len(space.sent) == before and space.policies == []


async def test_a_failing_file_send_takes_back_the_approval_it_set(url):
    app, space = make(url)
    async with running(app) as client:
        s = await scene(client, app, space)
        on_request(space)
        space.status_for["POST /outbox/files"] = 503
        before = len(space.sent)
        answer = await confirmed(s, carry_over=True, entities=[MACHINE])
    assert answer.status_code >= 500 and "The approval this send set was taken back." in answer.text
    assert len(space.sent) == before
    assert [p["action"] for p in space.policies] == ["approve", "reset"]


async def test_a_failing_text_takes_back_the_approval_it_set_also_with_carry_over(url):
    app, space = make(url)
    async with running(app) as client:
        s = await scene(client, app, space)
        on_request(space)
        space.status_for["POST /outbox/messages"] = 503
        answer = await confirmed(s, carry_over=True, entities=[MACHINE])
        step = data_step(await s.run())
    assert answer.status_code >= 500 and "The data was sent, but the text was not" in answer.text
    assert "The approval this send set was taken back." in answer.text and step["approval"] == "taken_back"
    assert [p["action"] for p in space.policies] == ["approve", "reset"]


@pytest.mark.parametrize("status", ["auto", "approved"])
@pytest.mark.parametrize("carry_over", [False, True])
async def test_auto_and_approved_access_is_left_untouched(url, status, carry_over):
    app, space = make(url)
    async with running(app) as client:
        s = await scene(client, app, space)
        on_request(space, status=status)
        assert (await confirmed(s, carry_over=carry_over, entities=[MACHINE])).status_code == 200
        space.status_for["POST /outbox/messages"] = 503
        assert (await confirmed(s, carry_over=carry_over, entities=[MACHINE])).status_code >= 500
    assert space.policies == []


async def test_the_agent_preparing_entity_data_only_suggests_and_the_suggestion_needs_the_operators_confirmation(url):
    script = NativeScript(
        [("send_inform", {"text": "The pump's data.", "attach_entities": [PUMP]}), "Prepared it."],
        {"asks": "send the pump's data", "inform": True, "data": True},
    )
    app, space = make(url, script=script, tier="adjacent")
    async with running(app) as client:
        s = await scene(client, app, space)
        script.llm.native = True
        before, gateway_calls = len(space.sent), len(space.requests)
        answer = await client.post(f"/api/agent/ask/{s.run_id}", json={"message": "Send them the pump's data"})
        run = await s.run()
        [suggested] = [st for st in run["steps"] if st["node"] == "suggest"][-1]["output"]["suggestions"]
        agent_left = [r for r in space.requests[gateway_calls:] if r.method != "GET"]
        sent = await act(s, act=suggested["act"], text=suggested["text"], entities=suggested["entities"])
    assert answer.status_code == 200 and suggested["entities"] == [PUMP]
    assert agent_left == [] and len(space.sent) == before and space.policies == []
    assert sent.status_code == 428 and sent.json()["error"]["details"]["preview"]["entities"] == [PUMP]
    assert len(space.sent) == before and space.policies == []
