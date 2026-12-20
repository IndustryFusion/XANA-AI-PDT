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
"""The token tests/platform_broker.sh signs for the platform's broker (#102): an RS256 JWT with the
roles of a XANA operator, whose signature the key pair the broker trusts verifies."""

import base64
import json
import shutil
import subprocess
import time
from pathlib import Path

import pytest

SCRIPT = Path(__file__).parent / "platform_broker.sh"

pytestmark = pytest.mark.skipif(not shutil.which("openssl"), reason="openssl not installed")


def run(*args: str, check: bool = True) -> subprocess.CompletedProcess:
    """openssl or the script, with fixed arguments of this test"""
    return subprocess.run(list(args), check=check, capture_output=True)  # noqa: S603, S607


def part(text: str) -> bytes:
    return base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))


@pytest.fixture
def keydir(tmp_path: Path) -> Path:
    run("openssl", "genrsa", "-out", str(tmp_path / "key.pem"), "2048")
    return tmp_path


def token(keydir: Path) -> str:
    return run("bash", str(SCRIPT), "token", str(keydir)).stdout.decode().strip()


def test_the_token_is_an_rs256_jwt_with_the_roles_the_tests_need(keydir):
    header, claims, _ = token(keydir).split(".")
    assert json.loads(part(header)) == {"alg": "RS256", "typ": "JWT"}
    body = json.loads(part(claims))
    assert "Factory-Admin" in body["realm_access"]["roles"]
    assert {"Factory-Admin", "Factory-Reader", "Subscriber"} <= set(body["resource_access"]["scorpio"]["roles"])
    assert body["iat"] <= time.time() < body["exp"]


def test_the_key_pair_verifies_the_signature_and_another_key_does_not(keydir, tmp_path_factory):
    header, claims, signature = token(keydir).split(".")
    (keydir / "pub.pem").write_bytes(run("openssl", "rsa", "-in", str(keydir / "key.pem"), "-pubout").stdout)
    (keydir / "sig").write_bytes(part(signature))
    (keydir / "signed").write_bytes(f"{header}.{claims}".encode())

    def verify(pub: Path) -> int:
        signed = str(keydir / "signed")
        return run(
            "openssl", "dgst", "-sha256", "-verify", str(pub), "-signature", str(keydir / "sig"), signed, check=False
        ).returncode

    assert verify(keydir / "pub.pem") == 0
    other = tmp_path_factory.mktemp("other")
    run("openssl", "genrsa", "-out", str(other / "key.pem"), "2048")
    (other / "pub.pem").write_bytes(run("openssl", "rsa", "-in", str(other / "key.pem"), "-pubout").stdout)
    assert verify(other / "pub.pem") != 0
