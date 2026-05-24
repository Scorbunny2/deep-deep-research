from __future__ import annotations

import argparse
from pathlib import Path
from typing import Any

import uvicorn
from dotenv import load_dotenv
from fastapi import FastAPI, Header, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, Response, StreamingResponse
from fastapi.staticfiles import StaticFiles

from .auth import AuthStore, AuthUser
from .auth_security import AuthRateLimiter, CaptchaStore
from .context import ConversationStore
from .conversation_summarizer import maybe_update_session_summary
from .jobs import JobManager
from .llm import LLM
from .server_logic import compose_chat_prompt as _compose_chat_prompt
from .server_logic import compose_research_query as _compose_research_query
from .server_logic import plan_preview_steps as _plan_preview_steps
from .server_logic import plan_research as _plan_research
from .server_logic import plan_research_with_clarification as _plan_research_with_clarification
from .server_logic import request_research_plan as _request_research_plan
from .server_logic import research_plan_from_decision as _research_plan_from_decision
from .server_models import AuthRequest, ChatRequest, ResearchRequest
from .server_utils import user_error_message

ROOT = Path(__file__).resolve().parent.parent
FRONTEND_DIR = ROOT / "frontend"
AUTH = AuthStore()
CAPTCHA = CaptchaStore()
LOGIN_LIMITER = AuthRateLimiter(max_attempts=5, window_seconds=600)
REGISTER_LIMITER = AuthRateLimiter(max_attempts=3, window_seconds=900)
CONVERSATIONS = ConversationStore()
JOBS = JobManager(CONVERSATIONS)


def create_app() -> FastAPI:
    load_dotenv()
    app = FastAPI(title="Deep Research Web")
    app.add_middleware(
        CORSMiddleware,
        allow_origins=["*"],
        allow_methods=["*"],
        allow_headers=["*"],
    )

    @app.get("/healthz")
    async def healthz() -> dict[str, str]:
        return {"status": "ok"}

    @app.get("/api/auth/captcha")
    async def captcha(http_request: Request) -> dict[str, str]:
        try:
            return CAPTCHA.create(client_key=_client_key(http_request))
        except ValueError as exc:
            raise HTTPException(status_code=429, detail=str(exc)) from exc

    @app.get("/api/auth/captcha/{captcha_id}")
    async def captcha_image(captcha_id: str) -> Response:
        image = CAPTCHA.image_png(captcha_id)
        if image is None:
            raise HTTPException(status_code=404, detail="验证码不存在或已过期。")
        return Response(
            content=image,
            media_type="image/png",
            headers={"Cache-Control": "no-store"},
        )

    @app.post("/api/auth/register")
    async def register(request: AuthRequest, http_request: Request) -> dict[str, Any]:
        limiter_key = _auth_limit_key(http_request, request.username, "register")
        REGISTER_LIMITER.check(limiter_key)
        _verify_captcha_for_request(request, http_request)
        try:
            user, token = AUTH.register(request.username, request.password)
        except ValueError as exc:
            REGISTER_LIMITER.record_failure(limiter_key)
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        REGISTER_LIMITER.clear(limiter_key)
        return _auth_response(user, token)

    @app.post("/api/auth/login")
    async def login(request: AuthRequest, http_request: Request) -> dict[str, Any]:
        limiter_key = _auth_limit_key(http_request, request.username, "login")
        LOGIN_LIMITER.check(limiter_key)
        _verify_captcha_for_request(request, http_request)
        try:
            user, token = AUTH.login(request.username, request.password)
        except ValueError as exc:
            LOGIN_LIMITER.record_failure(limiter_key)
            raise HTTPException(status_code=401, detail=str(exc)) from exc
        LOGIN_LIMITER.clear(limiter_key)
        return _auth_response(user, token)

    @app.get("/api/auth/me")
    async def me(authorization: str | None = Header(default=None)) -> dict[str, Any]:
        user = _require_user(authorization)
        return {"user": _user_payload(user)}

    @app.post("/api/auth/logout")
    async def logout(authorization: str | None = Header(default=None)) -> dict[str, str]:
        AUTH.logout(_bearer_token(authorization))
        return {"status": "ok"}

    @app.post("/api/research/jobs")
    async def create_research_job(
        request: ResearchRequest,
        authorization: str | None = Header(default=None),
    ) -> dict[str, Any]:
        user = _require_user(authorization)
        context = CONVERSATIONS.context_text(user_id=user.id, session_id=request.session_id)
        research_query = request.research_query or _compose_research_query(request.query, context)
        _append_user_if_new(user.id, request.session_id, request.query)
        plan = _request_research_plan(
            research_query,
            breadth=request.planned_breadth,
            depth=request.planned_depth,
            mode=request.planned_mode,
        )
        job = JOBS.create(
            user_id=user.id,
            session_id=request.session_id,
            query=request.query,
            research_query=research_query,
            plan=plan,
        )
        return {"job": job.public()}

    @app.post("/api/research/plan")
    async def preview_research_plan(
        request: ResearchRequest,
        authorization: str | None = Header(default=None),
    ) -> dict[str, Any]:
        user = _require_user(authorization)
        context = CONVERSATIONS.context_text(user_id=user.id, session_id=request.session_id)
        CONVERSATIONS.append(
            user_id=user.id,
            session_id=request.session_id,
            role="user",
            content=request.query,
        )
        decision = await _plan_research_with_clarification(request.query, context)
        if decision.needsClarification:
            message = "为了把研究范围定准，我需要先确认：\n" + "\n".join(
                f"{index}. {question}" for index, question in enumerate(decision.questions, start=1)
            )
            CONVERSATIONS.append(
                user_id=user.id,
                session_id=request.session_id,
                role="assistant",
                content=message,
            )
            return {
                "type": "clarification",
                "needsClarification": True,
                "questions": decision.questions,
            }
        research_query = decision.rewrittenQuery or _compose_research_query(request.query, context)
        plan = _research_plan_from_decision(decision, research_query)
        return {
            "type": "plan",
            "needsClarification": False,
            "plan": {
                "title": decision.planTitle,
                "summary": decision.planSummary,
                "breadth": plan.breadth,
                "depth": plan.depth,
                "mode": plan.mode,
                "rationale": plan.rationale,
                "steps": decision.steps or _plan_preview_steps(request.query, plan),
                "rewrittenQuery": decision.rewrittenQuery,
                "assumptions": decision.assumptions,
            }
        }

    @app.post("/api/chat")
    async def chat(
        request: ChatRequest,
        authorization: str | None = Header(default=None),
    ) -> dict[str, str]:
        user = _require_user(authorization)
        context = CONVERSATIONS.context_text(user_id=user.id, session_id=request.session_id)
        prompt = _compose_chat_prompt(request.query, context)
        CONVERSATIONS.append(
            user_id=user.id,
            session_id=request.session_id,
            role="user",
            content=request.query,
        )
        try:
            answer = await LLM().generate_text(prompt)
        except Exception as exc:
            CONVERSATIONS.append(
                user_id=user.id,
                session_id=request.session_id,
                role="assistant",
                content=f"普通回复没有完成：{user_error_message(exc)}",
            )
            await maybe_update_session_summary(
                CONVERSATIONS,
                user_id=user.id,
                session_id=request.session_id,
            )
            raise
        CONVERSATIONS.append(
            user_id=user.id,
            session_id=request.session_id,
            role="assistant",
            content=answer,
        )
        await maybe_update_session_summary(
            CONVERSATIONS,
            user_id=user.id,
            session_id=request.session_id,
        )
        return {"answer": answer}

    @app.get("/api/research/jobs/{job_id}")
    async def get_research_job(
        job_id: str,
        authorization: str | None = Header(default=None),
    ) -> dict[str, Any]:
        user = _require_user(authorization)
        job = JOBS.get(job_id, user_id=user.id)
        if job is None:
            raise HTTPException(status_code=404, detail="Job not found.")
        return {"job": job.public(), "events": job.events}

    @app.get("/api/research/jobs/{job_id}/stream")
    async def stream_research_job(
        job_id: str,
        cursor: int = 0,
        authorization: str | None = Header(default=None),
    ) -> StreamingResponse:
        user = _require_user(authorization)
        job = JOBS.get(job_id, user_id=user.id)
        if job is None:
            raise HTTPException(status_code=404, detail="Job not found.")
        return StreamingResponse(
            JOBS.stream(job, cursor=cursor),
            media_type="application/x-ndjson",
            headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
        )

    @app.post("/api/research/jobs/{job_id}/stop")
    async def stop_research_job(
        job_id: str,
        authorization: str | None = Header(default=None),
    ) -> dict[str, str]:
        user = _require_user(authorization)
        job = JOBS.get(job_id, user_id=user.id)
        if job is None:
            raise HTTPException(status_code=404, detail="Job not found.")
        await JOBS.stop(job)
        return {"status": "ok"}

    if FRONTEND_DIR.exists():
        @app.get("/assets/app.js")
        async def app_js() -> FileResponse:
            return FileResponse(
                FRONTEND_DIR / "app.js",
                media_type="application/javascript",
                headers={"Cache-Control": "no-store"},
            )

        @app.get("/assets/styles.css")
        async def styles_css() -> FileResponse:
            return FileResponse(
                FRONTEND_DIR / "styles.css",
                media_type="text/css",
                headers={"Cache-Control": "no-store"},
            )

        app.mount("/assets", StaticFiles(directory=FRONTEND_DIR), name="frontend-assets")

        @app.get("/")
        async def index() -> FileResponse:
            return FileResponse(FRONTEND_DIR / "index.html", headers={"Cache-Control": "no-store"})

    return app


def _bearer_token(authorization: str | None) -> str | None:
    if not authorization:
        return None
    scheme, _, token = authorization.partition(" ")
    if scheme.lower() != "bearer" or not token:
        return None
    return token.strip()


def _require_user(authorization: str | None) -> AuthUser:
    user = AUTH.user_for_token(_bearer_token(authorization))
    if user is None:
        raise HTTPException(status_code=401, detail="请先登录。")
    return user


def _user_payload(user: AuthUser) -> dict[str, Any]:
    return {"id": user.id, "username": user.username}


def _auth_response(user: AuthUser, token: str) -> dict[str, Any]:
    return {"token": token, "user": _user_payload(user)}


def _verify_captcha_for_request(request: AuthRequest, http_request: Request) -> None:
    if not CAPTCHA.verify(
        request.captcha_id,
        request.captcha_answer,
        client_key=_client_key(http_request),
    ):
        raise HTTPException(status_code=400, detail="验证码错误或已过期。")


def _auth_limit_key(request: Request, username: str, action: str) -> str:
    return f"{action}:{_client_key(request)}:{username.strip().lower()}"


def _client_key(request: Request) -> str:
    forwarded_for = request.headers.get("x-forwarded-for", "")
    client_ip = forwarded_for.split(",", 1)[0].strip()
    if not client_ip and request.client:
        client_ip = request.client.host
    return client_ip or "unknown"


def _append_user_if_new(user_id: int, session_id: str, content: str) -> None:
    recent = CONVERSATIONS.recent(user_id=user_id, session_id=session_id, limit=1)
    if recent and recent[-1].role == "user" and recent[-1].content == " ".join(content.split()):
        return
    CONVERSATIONS.append(user_id=user_id, session_id=session_id, role="user", content=content)


app = create_app()


def main() -> None:
    parser = argparse.ArgumentParser(description="Run the Deep Research FastAPI web app.")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8000)
    parser.add_argument("--reload", action="store_true")
    args = parser.parse_args()
    uvicorn.run(
        "deep_research.server:app",
        host=args.host,
        port=args.port,
        reload=args.reload,
    )


if __name__ == "__main__":
    main()
