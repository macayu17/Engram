import json

import asyncpg

from api.services.retrieval import get_retrieval_query


async def attach_source_quotes(
    entries: list[dict[str, object]], user_id: object, org_id: object,
    db: asyncpg.Connection, restrict_personal: bool = False,
) -> list[dict[str, object]]:
    conversation_ids = list({entry["source_conversation_id"] for entry in entries if entry.get("source_conversation_id")})
    sources: dict[tuple[object, str], str] = {}
    if conversation_ids:
        rows = await db.fetch(
            """
            SELECT id, namespace, raw_exchange->'request' AS request
            FROM conversations
            WHERE user_id=$1 AND org_id=$2 AND id=ANY($3::uuid[])
            """, user_id, org_id, conversation_ids,
        )
        for row in rows:
            request = json.loads(row["request"]) if isinstance(row["request"], str) else row["request"]
            if not isinstance(request, dict) or (restrict_personal and request.get("engram_include_personal")):
                continue
            sources[(row["id"], row["namespace"])] = get_retrieval_query(request, max_user_messages=1)[:1000]
    return [
        {**entry, "source_quote": sources.get((entry.get("source_conversation_id"), str(entry["namespace"]))) or None}
        for entry in entries
    ]
