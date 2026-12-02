"""Politica estructural de las peticiones sincronas de sfb-cat-ai. Solo dato.

Se valida con ``sanitize.validate_line`` envolviendo el cuerpo como
``{"custom_id": <id>, "params": <cuerpo>}``: asi las rutas son las mismas que en
el proxy por lotes (``$.params.messages[]...``) y el validador no cambia.

Deny-by-default. Las rutas salen de lo que manda sfb (model_client._params,
loop.py, tools.py) y de lo que Anthropic devuelve y sfb re-envia en los turnos
de ``assistant``:

- system[]: bloques ``text`` con ``cache_control``.
- tools[]: ``name``, ``description``, ``input_schema`` (JSON Schema, libre).
- messages[].content: texto o lista de bloques ``text``, ``thinking``,
  ``redacted_thinking``, ``tool_use`` (con ``caller`` ``{type: direct}``) y
  ``tool_result`` (con ``content`` texto).
- thinking ``{type: adaptive}`` y output_config ``{effort}``.
- stream (lo agrega el SDK en ``messages.stream``).

Que tipo de bloque puede llevar cada rol lo decide ``envoltorio.py``: la
allowlist solo ve rutas, no valores.
"""
from __future__ import annotations

from policy import Policy

_CACHE = ("cache_control", "cache_control.type", "cache_control.ttl")


def _con_prefijo(prefijo: str, hojas: tuple) -> set:
    return {f"{prefijo}.{h}" for h in hojas}


_RUTAS: set = {
    "$.custom_id",
    "$.params",
    "$.params.model",
    "$.params.max_tokens",
    "$.params.stream",
    "$.params.system",
    "$.params.system[]",
    "$.params.tools",
    "$.params.tools[]",
    "$.params.messages",
    "$.params.messages[]",
    "$.params.messages[].role",
    "$.params.messages[].content",
    "$.params.messages[].content[]",
    "$.params.thinking",
    "$.params.thinking.type",
    "$.params.output_config",
    "$.params.output_config.effort",
}

_RUTAS |= _con_prefijo("$.params.system[]", ("type", "text") + _CACHE)

_RUTAS |= _con_prefijo("$.params.tools[]", ("name", "description", "input_schema") + _CACHE)

_RUTAS |= _con_prefijo("$.params.messages[].content[]", (
    "type",
    "text",
    # thinking / redacted_thinking (solo assistant; lo controla envoltorio.py)
    "thinking",
    "signature",
    "data",
    # tool_use (assistant). caller: lo agrega el API a cada tool_use (anthropic
    # >= 1.x) y sfb lo re-envia; envoltorio.py exige {"type": "direct"}.
    "id",
    "name",
    "input",
    "caller",
    "caller.type",
    # tool_result (user): content es texto en sfb; una lista es SCHEMA
    "tool_use_id",
    "content",
    "is_error",
) + _CACHE)

ALLOWED_PATHS_SINCRONA: frozenset = frozenset(_RUTAS)

#: estructura libre: un JSON Schema y la entrada de una tool. Sus cadenas se
#: escanean igual y sus claves pasan igual por la capa 2.
EXEMPT_SUBTREES_SINCRONA: frozenset = frozenset({
    "$.params.tools[].input_schema",
    "$.params.messages[].content[].input",
})

POLICY_SINCRONA = Policy(
    allowed_paths=ALLOWED_PATHS_SINCRONA,
    exempt_subtrees=EXEMPT_SUBTREES_SINCRONA,
    allow_content_blocks=True,
)

#: Rutas HTTP que existen. El resto es 404.
RUTA_MENSAJES = "/v1/messages"
RUTA_CONTAR = "/v1/messages/count_tokens"

#: Tipos de bloque admitidos por rol. Lo demas (image, document, search_result,
#: server_tool_use, container_upload...) se bloquea.
BLOQUES_POR_ROL = {
    "user": frozenset({"text", "tool_result"}),
    "assistant": frozenset({"text", "thinking", "redacted_thinking", "tool_use"}),
}

#: Tipos de bloque de system.
BLOQUES_SYSTEM = frozenset({"text"})

#: Valores admitidos en los campos de tipo cerrado.
THINKING_TIPOS = frozenset({"adaptive", "disabled"})
EFFORTS = frozenset({"low", "medium", "high", "xhigh", "max"})  # budgets.EFFORTS de sfb
CACHE_TIPOS = frozenset({"ephemeral"})
CACHE_TTL = frozenset({"5m", "1h"})
#: tool_use.caller: solo llamadas directas del modelo. Las de un server tool
#: (code_execution_*) traen tool_id y vienen con bloques server_tool_use, que
#: ya se bloquean.
CALLER_TIPOS = frozenset({"direct"})
