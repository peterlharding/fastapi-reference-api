from datetime import timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.auth import passkeys
from app.models import ApplicationUser, Passkey
from tests.authenticator import PRESENT, Authenticator
from tests.helpers import FROM_APP, PASSWORD, Api, sign_in


def add(user: Api, device: Authenticator, name: str = "Laptop"):
    made = user("POST", "/auth/passkeys/options", {"current_password": PASSWORD}).json()
    return user("POST", "/auth/passkeys", {"challenge_id": made["challenge_id"], "name": name,
                                           "credential": device.create(made["options"])})


def ask(client: TestClient) -> dict:
    return client.post("/api/v1/auth/passkey/options").json()


def answer(client: TestClient, asked: dict, credential: dict):
    return client.post("/api/v1/auth/passkey/authenticate", headers=FROM_APP, json={
        "challenge_id": asked["challenge_id"], "credential": credential})


def use(client: TestClient, device: Authenticator):
    asked = ask(client)
    return answer(client, asked, device.get(asked["options"]))


@pytest.fixture
def device(editor: Api) -> Authenticator:
    device = Authenticator()
    assert add(editor, device).status_code == 201
    return device


def test_a_passkey_signs_in_until_it_is_removed(client: TestClient, editor: Api, device: Authenticator) -> None:
    response = use(client, device)
    assert response.status_code == 200
    assert response.json()["user"]["username"] == "editor"
    assert Api(client, response.json())("GET", "/auth/me").status_code == 200
    listed = editor("GET", "/auth/passkeys").json()
    assert [(p["name"], p["last_used"] is None) for p in listed] == [("Laptop", False)]
    assert editor("DELETE", f"/auth/passkeys/{listed[0]['id']}").status_code == 204
    assert editor("GET", "/auth/passkeys").json() == []
    assert use(client, device).status_code == 401


def test_the_options_ask_for_what_the_contract_says(client: TestClient, editor: Api) -> None:
    options = ask(client)["options"]
    assert (options["rpId"], options["userVerification"], options["allowCredentials"]) == (
        "app.example.com", "required", [])
    options = editor("POST", "/auth/passkeys/options", {"current_password": PASSWORD}).json()["options"]
    assert options["authenticatorSelection"]["residentKey"] == "required"
    assert options["authenticatorSelection"]["userVerification"] == "required"


def test_adding_one_needs_the_password(editor: Api) -> None:
    response = editor("POST", "/auth/passkeys/options", {"current_password": "a guess"})
    assert response.status_code == 403


def refusals(client: TestClient, device: Authenticator, db: Session) -> dict:
    asked = ask(client)
    stale, other_site, unverified, forged = ask(client), ask(client), ask(client), ask(client)
    first = device.get(asked["options"])
    assert answer(client, asked, first).status_code == 200
    found = {"used twice": answer(client, asked, first),
             "for another challenge": answer(client, stale, first)}
    device.origin = "https://app.example.com.evil.test"
    found["for another site"] = answer(client, other_site, device.get(other_site["options"]))
    device.origin = "https://app.example.com"
    db.execute(update(passkeys.throttle.LoginAttempt).values(failure_count=0))
    db.commit()
    device.flags = PRESENT
    found["the user not verified"] = answer(client, unverified, device.get(unverified["options"]))
    stranger = Authenticator()
    stranger.id, stranger.user, stranger.count = device.id, device.user, 100
    found["signed by another key"] = answer(client, forged, stranger.get(forged["options"]))
    found["nonsense"] = answer(client, ask(client), {"rawId": 7})
    return found


def test_every_refusal_is_the_same(client: TestClient, device: Authenticator, db: Session) -> None:
    for why, response in refusals(client, device, db).items():
        assert (response.status_code, response.json()) == (401, {"detail": "The passkey was not accepted"}), why


def test_an_answer_works_once_though_the_device_does_not_count(client: TestClient, editor: Api) -> None:
    device = Authenticator(counts=False)
    add(editor, device)
    asked = ask(client)
    credential = device.get(asked["options"])
    assert answer(client, asked, credential).status_code == 200
    assert answer(client, asked, credential).status_code == 401
    assert use(client, device).status_code == 200


def test_a_copy_of_a_device_is_noticed_by_its_counter(client: TestClient, device: Authenticator) -> None:
    assert use(client, device).status_code == 200
    device.count = 0
    assert use(client, device).status_code == 401


def test_guesses_are_slowed_down(client: TestClient, device: Authenticator) -> None:
    for _ in range(4):
        assert use(client, Authenticator()).status_code == 401
    assert use(client, device).status_code == 429


def test_an_inactive_users_is_refused(client: TestClient, device: Authenticator, db: Session) -> None:
    db.execute(update(ApplicationUser).where(ApplicationUser.username == "editor").values(is_active=False))
    db.commit()
    assert use(client, device).status_code == 401


def test_a_challenge_expires(client: TestClient, device: Authenticator, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(passkeys, "LIFETIME", timedelta(seconds=-1))
    assert use(client, device).status_code == 401


def test_a_challenge_is_for_the_user_who_asked(client: TestClient, editor: Api) -> None:
    viewer = sign_in(client, "viewer")
    made = editor("POST", "/auth/passkeys/options", {"current_password": PASSWORD}).json()
    body = {"challenge_id": made["challenge_id"], "name": "Mine", "credential": Authenticator().create(made["options"])}
    response = viewer("POST", "/auth/passkeys", body)
    assert (response.status_code, response.json()) == (400, {"detail": "That took too long. Please try again"})
    asked = ask(client)
    assert editor("POST", "/auth/passkeys", body | {"challenge_id": asked["challenge_id"]}).status_code == 400


def test_one_device_is_added_once_and_only_its_owner_removes_it(
        client: TestClient, editor: Api, device: Authenticator, db: Session) -> None:
    viewer = sign_in(client, "viewer")
    assert add(viewer, device).status_code == 409
    passkey = db.scalars(select(Passkey)).one()
    assert viewer("DELETE", f"/auth/passkeys/{passkey.id}").status_code == 404
    assert add(editor, Authenticator(flags=PRESENT)).status_code == 400
