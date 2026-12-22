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
"""What every promptfoo provider of the backend shares: the language model, as the backend builds it.

A provider entry's `config` may name another model (`llm_provider`, `llm_model`, `ollama_url`), so that one run
compares models; without it, the backend's own settings (.env or the environment) apply.
"""

from __future__ import annotations

import sys
from pathlib import Path
from typing import Any

BACKEND = Path(__file__).resolve().parents[2]
if str(BACKEND) not in sys.path:
    sys.path.insert(0, str(BACKEND))

from app.config import get_llm, load_settings  # noqa: E402

OVERRIDES = ("llm_provider", "llm_model", "ollama_url", "openai_base_url", "llm_num_ctx", "llm_timeout_s")


def model(options: dict[str, Any]) -> Any:
    config = options.get("config") or {}
    return get_llm(load_settings(**{k: config[k] for k in OVERRIDES if config.get(k) not in (None, "")}))


def label(options: dict[str, Any]) -> str:
    config = options.get("config") or {}
    return f"{config.get('llm_provider', 'configured')}:{config.get('llm_model', 'configured')}"
