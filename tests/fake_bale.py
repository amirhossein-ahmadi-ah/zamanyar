"""A tiny fake Bale Bot API (aiohttp) so the whole bot can be tested end to end, offline."""

from __future__ import annotations

import asyncio
from typing import Any

from aiohttp import web


class FakeBale:
    def __init__(self) -> None:
        self.calls: list[tuple[str, str, dict[str, Any]]] = []      # (token, method, json body)
        self.bots: dict[str, dict[str, Any]] = {}                   # token -> {"id", "username"}
        self.queues: dict[str, asyncio.Queue] = {}
        self.titles: dict[int, str] = {}
        self.admins: dict[int, list[int]] = {}                      # chat_id -> admin user ids
        self.fail: dict[str, dict[str, Any]] = {}                   # method -> error body to return
        self._update_id = 0
        self._runner: web.AppRunner | None = None
        self.url = ""

    def add_bot(self, token: str, bot_id: int, username: str) -> None:
        self.bots[token] = {"id": bot_id, "username": username}
        self.queues[token] = asyncio.Queue()

    async def start(self) -> None:
        app = web.Application()
        app.router.add_post("/bot{token}/{method}", self._handle)
        app.router.add_get("/bot{token}/{method}", self._handle)
        self._runner = web.AppRunner(app)
        await self._runner.setup()
        site = web.TCPSite(self._runner, "127.0.0.1", 0)
        await site.start()
        port = self._runner.addresses[0][1]
        self.url = f"http://127.0.0.1:{port}"

    async def stop(self) -> None:
        if self._runner:
            await self._runner.cleanup()

    # -- driving the bot ---------------------------------------------------------------------------------------------
    def push(self, token: str, **update: Any) -> None:
        self._update_id += 1
        self.queues[token].put_nowait({"update_id": self._update_id, **update})

    @staticmethod
    def user(uid: int, name: str = "کاربر") -> dict[str, Any]:
        return {"id": uid, "is_bot": False, "first_name": name}

    def message(self, chat_id: int, uid: int, text: str | None = None, *, chat_type: str = "group", title: str = "گروه تست",
                **extra: Any) -> dict[str, Any]:
        chat = {"id": chat_id, "type": chat_type, **({"title": title} if chat_type != "private" else {})}
        msg = {"message_id": self._update_id + 100, "date": 1_700_000_000, "chat": chat, "from": self.user(uid), **extra}
        if text is not None:
            msg["text"] = text
        return msg

    def calls_of(self, method: str, token: str | None = None) -> list[dict[str, Any]]:
        return [b for tok, m, b in self.calls if m == method and (token is None or tok == token)]

    async def wait_for(self, method: str, *, count: int = 1, token: str | None = None, timeout: float = 5.0) -> list[dict[str, Any]]:
        loop = asyncio.get_running_loop()
        end = loop.time() + timeout
        while loop.time() < end:
            found = self.calls_of(method, token)
            if len(found) >= count:
                return found
            await asyncio.sleep(0.02)
        raise AssertionError(f"timed out waiting for {method} x{count}; got {self.calls_of(method, token)}")

    # -- the API -----------------------------------------------------------------------------------------------------
    async def _handle(self, request: web.Request) -> web.Response:
        token, method = request.match_info["token"], request.match_info["method"]
        try:
            body = await request.json() if request.can_read_body else {}
        except Exception:
            body = {}
        bot = self.bots.get(token)
        if bot is None:
            return web.json_response({"ok": False, "error_code": 401, "description": "Unauthorized"})
        if method == "getUpdates":
            q = self.queues[token]
            try:
                first = await asyncio.wait_for(q.get(), timeout=0.3)
            except asyncio.TimeoutError:
                return web.json_response({"ok": True, "result": []})
            out = [first]
            while not q.empty():
                out.append(q.get_nowait())
            return web.json_response({"ok": True, "result": out})
        self.calls.append((token, method, body))
        if method in self.fail:
            return web.json_response({"ok": False, **self.fail[method]})
        if method == "getMe":
            return web.json_response({"ok": True, "result": {"id": bot["id"], "is_bot": True, "first_name": bot["username"],
                                                              "username": bot["username"]}})
        if method == "getWebhookInfo":
            return web.json_response({"ok": True, "result": {"url": ""}})
        if method == "getChatAdministrators":
            admins = [{"status": "administrator", "user": self.user(u)} for u in self.admins.get(body.get("chat_id"), [])]
            return web.json_response({"ok": True, "result": admins})
        if method == "getChat":
            return web.json_response({"ok": True, "result": {
                "id": body.get("chat_id"), "type": "group", "title": self.titles.get(body.get("chat_id"), "گروه من")}})
        if method in ("sendMessage", "sendInvoice", "editMessageText"):
            return web.json_response({"ok": True, "result": {
                "message_id": len(self.calls) + 1000, "date": 1_700_000_000,
                "chat": {"id": body.get("chat_id"), "type": "group"}, "text": body.get("text", "")}})
        return web.json_response({"ok": True, "result": True})
