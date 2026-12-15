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
"""One session per operator: the store of sessions, each with its own tokens and refresh."""

import asyncio
import logging
from collections import Counter

import pytest

from app.auth import MAX_SESSIONS, MAX_SESSIONS_PER_SUBJECT, SignInFailed, acting_as, current_operator
from tests.session_support import ADMIN, NOBODY, READER, Realm, sign_in, store, until, unverified


async def test_two_operators_are_signed_in_at_once():
    realm = Realm()
    s = store(realm)
    alice = await sign_in(s, "alice")
    bob = await sign_in(s, "bob")
    assert alice.id != bob.id
    assert s.resolve(alice.id) is alice and s.resolve(bob.id) is bob
    assert (alice.username, bob.username) == ("alice", "bob")
    assert (alice.subject, bob.subject) == ("id-alice", "id-bob")
    assert unverified(alice.token())["preferred_username"] == "alice"
    assert unverified(bob.token())["preferred_username"] == "bob"
    assert alice.status()["user"]["username"] == "alice" and bob.status()["user"]["username"] == "bob"
    assert realm.ended() == []
    await s.close()


async def test_the_id_is_random_and_long_enough():
    s = store(Realm())
    ids = {(await sign_in(s, "alice")).id for _ in range(5)}
    assert len(ids) == 5
    # 256 bits as URL-safe base64: 43 characters.
    assert all(len(i) >= 43 for i in ids)
    await s.close()


async def test_the_session_proxies_answer_for_the_current_operator():
    s = store(Realm())
    alice = await sign_in(s, "alice")
    bob = await sign_in(s, "bob")
    assert current_operator() is None
    assert s.token() is None and s.status()["valid"] is False and s.data_rights() is None
    with acting_as(alice):
        assert current_operator() is alice
        assert s.token() == alice.token()
        assert (s.may_write_data(), s.client_roles()) == (True, ["Factory-Admin"])
        assert s.status()["user"]["username"] == "alice"
    with acting_as(bob):
        assert s.token() == bob.token()
        assert (s.may_write_data(), s.client_roles()) == (False, ["Factory-Reader"])
        assert s.data_rights()["operator"] == "id-bob"
    assert current_operator() is None
    await s.close()


async def test_each_session_is_refreshed_on_its_own():
    realm = Realm(expires_in=61)  # refreshed about a second after it is issued
    s = store(realm)
    alice = await sign_in(s, "alice")
    bob = await sign_in(s, "bob")
    first_alice, first_bob = alice.token(), bob.token()
    await until(lambda: alice.token() != first_alice and bob.token() != first_bob)
    assert unverified(alice.token())["preferred_username"] == "alice"
    assert unverified(bob.token())["preferred_username"] == "bob"
    assert realm.refreshes("alice") >= 1 and realm.refreshes("bob") >= 1
    await s.close()


async def test_a_refused_refresh_ends_only_that_session(caplog):
    realm = Realm(expires_in=61)
    s = store(realm)
    alice = await sign_in(s, "alice")
    bob = await sign_in(s, "bob")
    realm.failing.add("bob")
    with caplog.at_level(logging.WARNING):
        await until(lambda: bob.token() is None, within=5)
    assert realm.refreshes("bob") == 1  # invalid_grant: no other try
    assert s.resolve(bob.id) is None
    assert bob.ended
    assert s.resolve(alice.id) is alice and alice.token() is not None
    assert "session ended" in caplog.text
    await s.close()


# Limits on sessions (decision 12) -----------------------------------------------------------------------------------


async def test_the_same_person_a_sixth_time_ends_their_own_least_recently_used_session():
    realm = Realm()
    s = store(realm)
    bob = await sign_in(s, "bob")
    alices = [await sign_in(s, "alice") for _ in range(MAX_SESSIONS_PER_SUBJECT)]
    # The first is used again, so the second is now alice's least recently used; bob's is older than all.
    assert s.resolve(alices[0].id) is alices[0]
    sixth = await sign_in(s, "alice")
    assert s.count == MAX_SESSIONS_PER_SUBJECT + 1
    assert s.resolve(alices[1].id) is None and alices[1].ended
    assert all(s.resolve(a.id) is a for a in [alices[0], *alices[2:], sixth])
    assert s.resolve(bob.id) is bob and not bob.ended
    assert realm.ended() == ["refresh-alice-3"]  # at the provider too
    await s.close()


async def _fill(s, accounts):
    """Signs in, five times each, as many accounts as it takes to hold every session."""
    sessions = []
    for name in accounts:
        for _ in range(MAX_SESSIONS_PER_SUBJECT):
            if s.count == MAX_SESSIONS:
                return sessions
            sessions.append(await sign_in(s, name))
    return sessions


async def test_all_sessions_taken_a_new_sign_in_is_refused_as_busy_and_nobody_is_pushed_out(caplog):
    accounts = [f"user{n}" for n in range(MAX_SESSIONS // MAX_SESSIONS_PER_SUBJECT)]
    realm = Realm(**{name: READER for name in [*accounts, "newcomer"]})
    s = store(realm)
    sessions = await _fill(s, accounts)
    assert s.count == MAX_SESSIONS == 200
    with caplog.at_level(logging.WARNING), pytest.raises(SignInFailed) as refused:
        await sign_in(s, "newcomer")
    assert refused.value.kind == "busy"
    assert s.count == MAX_SESSIONS
    assert all(s.resolve(session.id) is session for session in sessions)
    assert realm.ended() == []  # nobody's session ended, at the backend or the provider
    assert not any(session.username == "newcomer" for session in s._sessions.values())
    assert "limit of 200 sessions" in caplog.text and "newcomer" not in caplog.text
    await s.close()


async def test_all_sessions_taken_signing_in_again_in_a_browser_or_at_ones_own_limit_succeeds():
    accounts = [f"user{n}" for n in range(MAX_SESSIONS // MAX_SESSIONS_PER_SUBJECT)]
    s = store(Realm(**{name: READER for name in accounts}))
    sessions = await _fill(s, accounts)
    # A browser that holds one of them signs in again: replacing it.
    again = await sign_in(s, "user0", replacing=sessions[0].id)
    assert s.count == MAX_SESSIONS and sessions[0].ended and s.resolve(again.id) is again
    # An operator at their own limit signs in once more: their own least recently used session ends.
    sixth = await sign_in(s, "user1")
    assert s.count == MAX_SESSIONS and sessions[MAX_SESSIONS_PER_SUBJECT].ended and s.resolve(sixth.id) is sixth
    await s.close()


async def test_accounts_without_roles_hold_at_most_five_sessions_each():
    roleless = [f"nobody{n}" for n in range(45)]
    realm = Realm(alice=ADMIN, **{name: NOBODY for name in roleless})
    s = store(realm)
    alice = await sign_in(s, "alice")
    for name in roleless:
        for _ in range(MAX_SESSIONS_PER_SUBJECT + 2):
            try:
                await sign_in(s, name)
            except SignInFailed as refused:
                assert refused.kind == "busy"
    held = Counter(session.username for session in s._sessions.values())
    assert s.count == MAX_SESSIONS
    assert max(held.values()) == MAX_SESSIONS_PER_SUBJECT
    assert s.resolve(alice.id) is alice
    await s.close()


async def test_signing_in_again_in_one_browser_ends_the_earlier_session():
    realm = Realm()
    s = store(realm)
    first = await sign_in(s, "alice")
    other = await sign_in(s, "alice")  # alice in another browser
    again = await sign_in(s, "bob", replacing=first.id)
    assert s.resolve(first.id) is None and first.token() is None
    assert s.resolve(again.id) is again and again.username == "bob"
    assert s.resolve(other.id) is other
    assert realm.ended() == ["refresh-alice-1"]
    await s.close()


async def test_a_failed_sign_in_in_the_same_browser_keeps_the_earlier_session():
    realm = Realm()
    s = store(realm)
    first = await sign_in(s, "alice")
    with pytest.raises(SignInFailed) as refused:
        await sign_in(s, "nobody-known", replacing=first.id)
    assert refused.value.kind == "failed"
    assert s.resolve(first.id) is first
    assert realm.ended() == []
    await s.close()


async def test_replacing_an_unknown_session_is_a_plain_sign_in():
    s = store(Realm())
    signed_in = await sign_in(s, "alice", replacing="no-such-session")
    assert s.resolve(signed_in.id) is signed_in
    await s.close()


async def test_sign_out_ends_one_session_at_the_backend_and_the_provider():
    realm = Realm()
    s = store(realm)
    alice = await sign_in(s, "alice")
    bob = await sign_in(s, "bob")
    bobs_token = bob.token()
    await s.logout(alice)
    assert s.resolve(alice.id) is None and alice.token() is None and alice.ended
    assert realm.ended() == ["refresh-alice-1"]
    assert s.resolve(bob.id) is bob and bob.token() == bobs_token
    await s.logout(alice)  # twice is harmless
    assert realm.ended() == ["refresh-alice-1"]
    await s.close()


async def test_sign_out_ends_the_session_when_the_provider_is_down():
    realm = Realm()
    s = store(realm)
    alice = await sign_in(s, "alice")
    realm.down = True
    await s.logout(alice)
    assert s.resolve(alice.id) is None
    await s.close()


async def test_an_ended_session_is_signalled():
    s = store(Realm())
    alice = await sign_in(s, "alice")
    waiting = asyncio.create_task(alice.wait_no_longer_reading())
    await asyncio.sleep(0.01)
    assert not waiting.done()
    await s.logout(alice)
    await asyncio.wait_for(waiting, 1)
    await s.close()


async def test_close_ends_every_refresh_loop():
    s = store(Realm())
    before = set(asyncio.all_tasks())
    for name in ("alice", "bob"):
        await sign_in(s, name)
    loops = [t for t in asyncio.all_tasks() - before if t.get_coro().__qualname__.endswith("_keep_fresh")]
    assert len(loops) == 2
    await s.close()
    assert all(t.done() for t in loops)
    assert s.count == 0


async def test_a_session_shows_no_id_or_token_in_its_text():
    s = store(Realm())
    alice = await sign_in(s, "alice")
    shown = f"{alice!r} {alice!s}"
    assert alice.id not in shown and alice.token() not in shown
    await s.close()


async def test_sign_in_hooks_run_as_the_new_operator():
    s = store(Realm())
    seen = []

    async def hook():
        seen.append(s.status()["user"]["username"])

    s.on_sign_in.append(hook)
    await sign_in(s, "bob")
    assert seen == ["bob"]
    assert current_operator() is None
    await s.close()


async def test_the_company_is_the_requesting_operators_and_outside_a_request_the_latest_used_sessions():
    """The dataspace connection is shared: its client is a company of a signed-in operator."""
    realm = Realm(alice={"ifric_company_id": "urn:company:a"}, bob={}, carol={"ifric_company_id": "urn:company:c"})
    s = store(realm)
    assert s.company_id() is None
    alice = await sign_in(s, "alice")
    bob = await sign_in(s, "bob")
    with acting_as(bob):
        assert s.company_id() is None  # not alice's
    assert s.company_id() == "urn:company:a"  # outside a request
    carol = await sign_in(s, "carol")
    with acting_as(alice):
        assert s.company_id() == "urn:company:a"
    assert s.company_id() == "urn:company:c"
    await s.logout(carol)
    await s.logout(alice)
    assert s.company_id() is None
    await s.close()
