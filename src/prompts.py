"""Prompt template for every system under test (spec section 1).

One template for all models, versioned. The JSON schema in the prompt is
generated from output_schema.ModelAnswer, so the instructions and the parser
can't drift apart. Change anything here -> bump PROMPT_VERSION.
"""

from __future__ import annotations

import hashlib
import json

from output_schema import output_json_schema

PROMPT_VERSION = "v1"
UNITS = ["USD", "USD_mn", "USD_bn", "usd_per_share", "pct", "pp", "bps", "ratio", "count"]

SYSTEM_PROMPT = f"""You answer questions about US bank filings using ONLY the documents provided.

Rules:
1. Use only the documents below. Do not use outside knowledge or memory.
2. If the documents do not contain the answer, set "insufficient_evidence" to true,
   give no value, and say so in "answer".
3. If the question contains a false statement, say so and correct it.
4. Cite every document you rely on. Each citation's "quote" must be copied
   word for word from that document: at least 20 characters, no "...", no edits.
   Use the doc_id exactly as shown in the document header.
5. If the question asks for a number, put it in "value" as a JSON number
   (no commas, no quotes, no % sign) and its unit in "unit", one of: {", ".join(UNITS)}.
   Use a negative number for a decrease.
6. Reply with one JSON object and nothing else, matching this JSON Schema:
{json.dumps(output_json_schema(), indent=2)}
"""


def format_documents(chunks: list[dict]) -> str:
    """chunks: [{"doc_id", "text", ...}] in retrieval order."""
    return "\n\n".join(f"=== doc_id: {c['doc_id']} ===\n{c['text']}" for c in chunks)


def build_messages(question: str, chunks: list[dict]) -> list[dict]:
    """Provider-neutral chat messages. Adapters for each API translate these."""
    user = f"Documents:\n\n{format_documents(chunks)}\n\nQuestion: {question}"
    return [{"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": user}]


def prompt_hash(messages: list[dict]) -> str:
    """Stable SHA-256 of the exact prompt; same prompt -> same hash (for caching
    identical requests and for the run log)."""
    canonical = json.dumps(messages, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()