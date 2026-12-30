"""Hermes Agent API client.

Primary path: POST /v1/runs + GET /v1/runs/{id}/events (SSE), which surfaces
approval.request events so the user can approve tool use by voice.
Fallback: POST /v1/chat/completions with X-Hermes-Session-Id.

Approval callback signature: async (description: str) -> bool
"""
from __future__ import annotations

import json
import logging
from collections.abc import Awaitable, Callable

import httpx

from .config import Config

log = logging.getLogger(__name__)

ApprovalCallback = Callable[[str], Awaitable[bool]]


class HermesError(RuntimeError):
    pass


class HermesClient:
    def __init__(self, cfg: Config,
                 transport: httpx.AsyncBaseTransport | None = None) -> None:
        self.cfg = cfg
        self._transport = transport

    def _headers(self, session_id: str) -> dict[str, str]:
        h = {"Content-Type": "application/json", "X-Hermes-Session-Id": session_id}
        if self.cfg.hermes_api_key:
            h["Authorization"] = f"Bearer {self.cfg.hermes_api_key}"
        return h

    def _client(self) -> httpx.AsyncClient:
        return httpx.AsyncClient(
            base_url=self.cfg.hermes_base_url,
            timeout=httpx.Timeout(self.cfg.hermes_timeout_s, connect=10.0),
            transport=self._transport,
        )

    async def ask(self, text: str, instructions: str, session_id: str,
                  approval_callback: ApprovalCallback | None = None) -> str:
        try:
            return await self._ask_runs(text, instructions, session_id, approval_callback)
        except (HermesError, httpx.HTTPError) as exc:
            log.warning("runs API unavailable (%s); falling back to chat/completions", exc)
            return await self._ask_chat(text, instructions, session_id)

    # -- runs API ---------------------------------------------------------
    async def _ask_runs(self, text: str, instructions: str, session_id: str,
                        approval_callback: ApprovalCallback | None) -> str:
        async with self._client() as client:
            resp = await client.post("/v1/runs", headers=self._headers(session_id), json={
                "input": text,
                "instructions": instructions,
                "session_id": session_id,
            })
            if resp.status_code not in (200, 201, 202):
                raise HermesError(f"POST /v1/runs -> {resp.status_code}")
            run_id = resp.json().get("run_id") or resp.json().get("id")
            if not run_id:
                raise HermesError("POST /v1/runs returned no run_id")
            log.info("hermes run started id=%s session=%s", run_id, session_id)
            return await self._consume_events(client, run_id, session_id, approval_callback)

    async def _consume_events(self, client: httpx.AsyncClient, run_id: str,
                              session_id: str,
                              approval_callback: ApprovalCallback | None) -> str:
        deltas: list[str] = []
        final_output: str | None = None
        async with client.stream("GET", f"/v1/runs/{run_id}/events",
                                 headers=self._headers(session_id)) as resp:
            if resp.status_code != 200:
                raise HermesError(f"GET events -> {resp.status_code}")
            async for line in resp.aiter_lines():
                if not line.startswith("data:"):
                    continue
                payload = line[5:].strip()
                if not payload or payload == "[DONE]":
                    continue
                try:
                    event = json.loads(payload)
                except json.JSONDecodeError:
                    continue
                etype = event.get("type") or event.get("event") or ""
                if etype in ("message.delta", "assistant.delta"):
                    deltas.append(event.get("delta") or event.get("text") or "")
                elif etype in ("approval.request", "approval_requested"):
                    await self._handle_approval(client, run_id, session_id,
                                                event, approval_callback)
                elif etype == "run.completed":
                    final_output = event.get("output") or event.get("text")
                    break
                elif etype in ("run.failed", "run.cancelled", "error"):
                    raise HermesError(f"run {etype}: {event.get('error', '')}")
        result = (final_output if final_output is not None else "".join(deltas)).strip()
        if not result:
            raise HermesError("run completed with empty output")
        return result

    async def _handle_approval(self, client: httpx.AsyncClient, run_id: str,
                               session_id: str, event: dict,
                               approval_callback: ApprovalCallback | None) -> None:
        description = (event.get("description") or event.get("preview")
                       or event.get("tool") or "執行一項操作")
        approved = False
        if approval_callback is not None:
            try:
                approved = await approval_callback(str(description))
            except Exception as exc:
                log.warning("approval callback failed (%s); denying", exc)
                approved = False
        log.info("approval for run %s: %s (%s)", run_id,
                 "approved" if approved else "denied", description)
        # NOTE: exact approval body schema to verify against live Hermes;
        # both common spellings are sent.
        await client.post(f"/v1/runs/{run_id}/approval",
                          headers=self._headers(session_id),
                          json={"approved": approved,
                                "decision": "approve" if approved else "deny"})

    # -- chat completions fallback ----------------------------------------
    async def _ask_chat(self, text: str, instructions: str, session_id: str) -> str:
        async with self._client() as client:
            resp = await client.post("/v1/chat/completions",
                                     headers=self._headers(session_id), json={
                                         "model": "hermes-agent",
                                         "messages": [
                                             {"role": "system", "content": instructions},
                                             {"role": "user", "content": text},
                                         ],
                                         "stream": False,
                                     })
            if resp.status_code != 200:
                raise HermesError(f"chat/completions -> {resp.status_code}: {resp.text[:200]}")
            data = resp.json()
            try:
                return data["choices"][0]["message"]["content"].strip()
            except (KeyError, IndexError, AttributeError) as exc:
                raise HermesError(f"unexpected chat response shape: {exc}") from exc
