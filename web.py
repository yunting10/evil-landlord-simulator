"""惡房東模擬器 — 網頁介面的後端（FastAPI）。

只負責頁面、API 與 session；遊戲規則都在 engine.py／scenario.py／scoring.py。
所有回應都經過 public_view()，只從白名單欄位組 JSON，不直接序列化遊戲狀態：
房東個性、風險版本、真相、評分細節在結算前都不會送到瀏覽器。

啟動：python web.py（預設 http://127.0.0.1:8000，可用 WEB_PORT 改埠）
示範模式（拍影片用）：.env 設 DEMO=1，或開 http://127.0.0.1:8000/?demo=1（?demo=0 關閉）

import 本模組不會讀 .env、不會建立模型 provider、也不會連網；
python web.py 啟動時才讀 .env 並建立 provider（測試直接呼叫 create_app(provider=None)）。
"""
import logging
import os
import threading
import time
import uuid
from pathlib import Path
from typing import Optional

from fastapi import FastAPI, Request
from fastapi.responses import FileResponse, JSONResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from display import split_messages
import engine
import viewing
from engine import (OBSERVE_PREFIX, accept, choose_slot, decline, end_viewing, finish, observe, reset, senior_help,
                    start_scheduling, status_text, submit)
from scenario import listing_info
from scoring import report_data, round_feedback

STATIC_DIR = Path(__file__).with_name("static")
COOKIE_NAME = "sid"
SESSION_TTL = 2 * 60 * 60          # 2 小時沒動作就清除
# 這些狀態代表這次動作沒有被接受（遊戲狀態不變）
REJECTED = {engine.MSG_EMPTY, engine.MSG_TOO_LONG, engine.MSG_FINISHED, engine.MSG_NOT_LISTING,
            engine.MSG_NOT_SCHEDULING, engine.MSG_BAD_SLOT, engine.MSG_NOT_VIEWING, engine.MSG_BAD_ACTION,
            engine.MSG_ACTION_DONE, engine.MSG_NEED_DOWNSTAIRS, engine.MSG_NOT_DECIDING, engine.MSG_BAD_QUICK, engine.MSG_NO_NOTE,
            engine.MSG_NO_EXCHANGE}
NO_TIME_HEAD = engine.MSG_NO_TIME.split("{")[0]
MSG_BUSY = "上一則訊息還在處理中，請稍等。"


class TextIn(BaseModel):
    text: str = ""


class NewIn(BaseModel):
    demo: Optional[bool] = None   # None：沿用這個瀏覽器目前的模式


class QuickIn(BaseModel):
    kind: str = ""


class SlotIn(BaseModel):
    index: int


class ActionIn(BaseModel):
    action: str


def rejected(status):
    return status in REJECTED or status.startswith(NO_TIME_HEAD)


class Session:
    """一個瀏覽器的遊戲：目前這間的 state，以及這一輪已結算的房屋報告。"""

    def __init__(self, demo=False):
        self.lock = threading.Lock()
        self.last_used = time.monotonic()
        self.demo = demo          # 示範模式：固定情境（拍影片用）
        self.new_round()

    def new_round(self):
        _, self.state, self.status, _ = reset(demo=self.demo)
        self.houses = []          # 已結算的房屋：{house_no, name, declined, report}

    def settle(self, state):
        """把結算完的這間存進報告清單（報告含真相，只從 /api/report 提供）。"""
        slot = state.get("slot")
        data = report_data(state, viewing.slot_label(slot) if slot else None)
        self.houses.append({**data, "name": listing_info(state)["name"],
                            "declined": data["decision"] == "decline"})


class SessionStore:
    def __init__(self, ttl=SESSION_TTL, demo=False):
        self.ttl = ttl
        self.demo = demo          # 新的瀏覽器預設是否為示範模式（.env 的 DEMO=1）
        self._sessions = {}
        self._lock = threading.Lock()

    def get(self, sid):
        """回傳 (sid, session, 是否新建)。找不到或過期就建一個新的。"""
        now = time.monotonic()
        with self._lock:
            for key in [k for k, s in self._sessions.items() if now - s.last_used > self.ttl]:
                del self._sessions[key]
            session = self._sessions.get(sid) if sid else None
            created = session is None
            if created:
                sid = uuid.uuid4().hex
                session = self._sessions[sid] = Session(demo=self.demo)
            session.last_used = now
            return sid, session, created

    def __len__(self):
        return len(self._sessions)


def _strip_progress(status, state):
    """遊戲中不顯示「已問到幾類」：拿掉 engine 狀態列裡的進度，只留警告（例如模型失敗）。"""
    progress = status_text(state)
    if status.startswith(progress):
        status = status[len(progress):].lstrip("｜")
    return status


def _bubbles(messages):
    """對話泡泡：role 為 user／assistant／observe（看屋觀察，旁白）。"""
    bubbles = []
    for m in messages:
        text = m.get("content")
        if not isinstance(text, str):
            continue
        if m["role"] == "assistant" and text.startswith(OBSERVE_PREFIX):
            bubbles.append({"role": "observe", "text": text[len(OBSERVE_PREFIX):]})
        else:
            bubbles.append({"role": m["role"], "text": text})
    return bubbles


def public_view(session, mode_text):
    """送到瀏覽器的唯一資料來源：只挑公開欄位。"""
    state = session.state
    chat, senior, _report = split_messages(state["messages"])   # 報告（含真相）不放進遊戲畫面
    last = session.houses[-1] if session.houses else None
    return {
        "mode": mode_text,
        "demo": session.demo,
        "status": session.status,
        "house_no": state.get("house_no", 1),
        "finished": bool(state.get("finished")),
        "listing": listing_info(state),
        "viewing": viewing.public_view(state),   # 看屋：時段文字、剩餘時間、動作清單、筆記本（白名單）
        "chat": _bubbles(chat),
        "senior": _bubbles(senior),
        "senior_quick": [] if state.get("finished") else engine.senior_quick_options(state),
        "settled_count": len(session.houses),
        "last_settled": ({"house_no": last["house_no"], "name": last["name"], "declined": last["declined"],
                          "summary": last["review"]["short"]} if last else None),
    }


def report_view(session):
    """報告頁資料：只有已結算的房屋（結算後才公開真相與評分）。"""
    return {"houses": [dict(h) for h in session.houses], "feedback": round_feedback(session.houses)}


def create_app(provider=None, mode_text="規則模式（不使用模型）", store=None, demo=False):
    """建立 FastAPI app。provider 為 None 時用規則模式（測試一律如此）；demo=True 時新的瀏覽器預設為示範模式。"""
    app = FastAPI(title="惡房東模擬器", docs_url=None, redoc_url=None, openapi_url=None)
    store = SessionStore(demo=demo) if store is None else store   # 空的 store 長度為 0，不能用 or
    app.state.store = store

    def respond(request, handler):
        sid, session, created = store.get(request.cookies.get(COOKIE_NAME))
        if not session.lock.acquire(blocking=False):
            response = JSONResponse({"error": MSG_BUSY}, status_code=429)
        else:
            try:
                error = handler(session)
                body = public_view(session, mode_text)
                if error:
                    body["error"] = error
                response = JSONResponse(body, status_code=400 if error else 200)
            finally:
                session.lock.release()
        if created:
            response.set_cookie(COOKIE_NAME, sid, httponly=True, samesite="lax", max_age=SESSION_TTL)
        return response

    @app.get("/")
    def index():
        return FileResponse(STATIC_DIR / "index.html")

    @app.get("/report")
    def report_page():
        """舊連結相容：報告已改成首頁內切換（#report）。"""
        return RedirectResponse("/#report")

    @app.get("/api/game/state")
    def game_state(request: Request):
        return respond(request, lambda s: None)

    @app.post("/api/game/new")
    def game_new(request: Request, body: Optional[NewIn] = None):
        def handler(session):
            if body is not None and body.demo is not None:   # 網址 ?demo=1／?demo=0 切換示範模式
                session.demo = body.demo
            session.new_round()
        return respond(request, handler)

    @app.post("/api/game/message")
    def game_message(body: TextIn, request: Request):
        def handler(session):
            _, state, status, _ = submit(body.text, session.state, provider)
            if rejected(status):
                return status
            session.state, session.status = state, _strip_progress(status, state)
        return respond(request, handler)

    @app.post("/api/senior")
    def senior(body: TextIn, request: Request):
        def handler(session):
            _, state, status = senior_help(session.state, body.text, provider)
            if rejected(status):
                return status
            session.state, session.status = state, status
        return respond(request, handler)

    @app.post("/api/senior/quick")
    def senior_quick(body: QuickIn, request: Request):
        """學長姐快速提問／分享物件卡：kind 為 share、reasonable、what_else、price、observed。"""
        def handler(session):
            _, state, status = engine.senior_quick(session.state, body.kind, provider)
            if rejected(status):
                return status
            session.state, session.status = state, status
        return respond(request, handler)

    @app.post("/api/game/decline")
    def game_decline(body: TextIn, request: Request):
        def handler(session):
            _, done, status = decline(session.state, body.text)
            if rejected(status):
                return status
            session.settle(done)
            n = done.get("house_no", 1)
            _, session.state, _, _ = reset(house_no=n + 1, demo=session.demo)
            session.status = f"已婉拒第 {n} 間，現在看第 {n + 1} 間。"
        return respond(request, handler)

    @app.post("/api/game/finish")
    def game_finish(request: Request):
        def handler(session):
            _, state, status = finish(session.state)
            if rejected(status):
                return status
            session.settle(state)
            session.state, session.status = state, "看屋結束，可以到報告頁看結果，或按「重新開始」再玩一輪。"
        return respond(request, handler)

    def simple(action):
        """不需要結算的看屋動作：成功時更新 state 與狀態列。"""
        def handler(session):
            _, state, status = action(session.state)
            if rejected(status):
                return status
            session.state, session.status = state, status
        return handler

    @app.post("/api/game/schedule")
    def game_schedule(request: Request):
        return respond(request, simple(start_scheduling))

    @app.post("/api/game/slot")
    def game_slot(body: SlotIn, request: Request):
        return respond(request, simple(lambda state: choose_slot(state, body.index)))

    @app.post("/api/game/observe")
    def game_observe(body: ActionIn, request: Request):
        return respond(request, simple(lambda state: observe(state, body.action, provider)))

    @app.post("/api/game/end-viewing")
    def game_end_viewing(request: Request):
        return respond(request, simple(end_viewing))

    @app.post("/api/game/accept")
    def game_accept(body: TextIn, request: Request):
        def handler(session):
            _, state, status = accept(session.state, body.text)
            if rejected(status):
                return status
            session.settle(state)
            session.state, session.status = state, "你決定租這間。到報告頁看看這間的結果，或按「重新開始」再玩一輪。"
        return respond(request, handler)

    @app.get("/api/report")
    def report(request: Request):
        sid, session, created = store.get(request.cookies.get(COOKIE_NAME))
        response = JSONResponse(report_view(session))
        if created:
            response.set_cookie(COOKIE_NAME, sid, httponly=True, samesite="lax", max_age=SESSION_TTL)
        return response

    app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")
    return app


def main():
    import uvicorn
    from config import load_dotenv
    from providers import create_provider

    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    logging.getLogger("httpx").setLevel(logging.WARNING)
    load_dotenv(Path(__file__).with_name(".env"))
    provider, mode_text = create_provider(os.environ)
    port = int(os.environ.get("WEB_PORT") or 8000)
    demo = os.environ.get("DEMO", "").strip().lower() in ("1", "true", "yes", "on")
    print(f"房東模式：{mode_text}")
    if demo:
        print("示範模式：開啟（DEMO=1，每次都是固定情境）")
    print(f"請開啟 http://127.0.0.1:{port}")
    uvicorn.run(create_app(provider, mode_text, demo=demo), host="127.0.0.1", port=port)


if __name__ == "__main__":
    main()
