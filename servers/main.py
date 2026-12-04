"""실행: 프로젝트 루트에서 python -m servers.main

제공 FastAPI 서버의 5개 API를 유지하고, 설정·검색을 모듈로 분리했습니다.
"""
import logging
import mimetypes
import os
import re
import tempfile
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Literal

from fastapi import FastAPI, File, HTTPException, Query, Request, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, ConfigDict, Field
from starlette.concurrency import run_in_threadpool

from .engine import ALLOWED, Engine
from .settings import BASE_DIR, Settings


class Turn(BaseModel):
    role: Literal["user", "assistant"]
    content: str = Field(min_length=1, max_length=8000)


class ChatReq(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)
    message: str = Field(min_length=1, max_length=2000)
    history: list[Turn] = Field(default_factory=list, max_length=8)
    source: str | None = Field(default=None, max_length=120)


def safe_filename(name):
    if (not name or len(name) > 120 or name != name.strip() or
        not re.fullmatch(r"[\w가-힣 .()\-]+", name) or name.startswith(".") or
        name.endswith(".") or "/" in name or "\\" in name or
        name.split(".")[0].upper() in {"CON", "PRN", "AUX", "NUL", *[f"COM{i}" for i in range(1,10)], *[f"LPT{i}" for i in range(1,10)]}):
        raise HTTPException(400, "파일 이름에는 한글·영문·숫자·공백·밑줄·괄호·하이픈을 사용하세요.")
    if Path(name).suffix.lower() not in ALLOWED:
        raise HTTPException(400, ".txt, .md, .pdf 파일만 업로드할 수 있습니다.")
    return name


def create_app(settings=None):
    config = settings or Settings()
    # Windows 레지스트리에 .js=text/plain으로 등록된 환경에서도 스크립트를 실행합니다.
    mimetypes.add_type("text/javascript", ".js")
    mimetypes.add_type("text/css", ".css")

    @asynccontextmanager
    async def lifespan(app):
        engine = Engine(config)
        await run_in_threadpool(engine.load)
        app.state.engine = engine
        yield
        if engine.client:
            engine.client.close()

    app = FastAPI(title="팀플메이트 API", version="1.0.0", lifespan=lifespan)
    app.add_middleware(CORSMiddleware,
        allow_origins=["http://127.0.0.1:5500", "http://localhost:5500"],
        allow_methods=["GET", "POST", "DELETE"], allow_headers=["Content-Type"])

    @app.middleware("http")
    async def local_origin_guard(request: Request, call_next):
        # 로컬 도구의 업로드를 외부 웹사이트가 임의 실행하지 못하게 합니다.
        origin = request.headers.get("origin")
        allowed = {str(request.base_url).rstrip("/"), "http://127.0.0.1:5500", "http://localhost:5500"}
        if request.method in {"POST", "DELETE"} and origin and origin not in allowed:
            return JSONResponse({"detail": "허용되지 않은 요청 출처입니다."}, status_code=403)
        response = await call_next(request)
        response.headers["X-Content-Type-Options"] = "nosniff"
        return response

    @app.exception_handler(Exception)
    async def unexpected(request, exc):
        logging.getLogger(__name__).exception("Unexpected server error", exc_info=exc)
        return JSONResponse({"detail": "서버 처리 중 오류가 발생했습니다. 서버 터미널을 확인하세요."}, status_code=500)

    def engine():
        return app.state.engine

    @app.get("/health")
    def health():
        return {"status": "ok", "mode": config.mode, "ai_enabled": config.mode == "live",
                "model": config.model if config.mode == "live" else None,
                "embedding": config.embedding_model if config.mode == "live" else "로컬 문자 n-gram (의미 임베딩 아님)",
                "threshold": config.threshold, "warnings": engine().warnings}

    @app.get("/documents")
    def documents():
        docs = engine().documents()
        return {"documents": docs, "total_chunks": sum(doc["chunks"] for doc in docs)}

    def pick(req, top_k, threshold, numpy=False):
        if req.source and req.source not in {doc["source"] for doc in engine().documents()}:
            raise HTTPException(404, "선택한 문서를 찾을 수 없습니다. 문서 목록을 새로고침하세요.")
        candidates, query = engine().retrieve(req.message, req.history, top_k, req.source, numpy=numpy)
        references = [dict(item, id=i+1) for i, item in enumerate(candidates) if item["similarity"] >= threshold]
        return candidates, references, query

    @app.post("/chat")
    def chat(req: ChatReq):
        if config.mode == "demo":
            answer = "현재는 데모 모드로, 생성형 AI를 호출하지 않습니다. ‘문서 기반 답변’ 또는 ‘문서 검색’에서 예시 팀 기록을 찾아보세요. 일반 AI 대화는 servers/.env에 APP_MODE=live와 GMS_KEY를 설정한 뒤 사용할 수 있습니다."
        else:
            answer = engine().generate(req.message, req.history, [])
        return {"answer": answer, "mode": config.mode, "rag_used": False,
                "references": [], "label": "일반 AI · 문서 미참고" if config.mode == "live" else "데모 안내 · AI 미사용"}

    @app.post("/search")
    def search(req: ChatReq, top_k: int = Query(4, ge=1, le=8),
               threshold: float = Query(config.threshold, ge=0, le=1)):
        candidates, references, query = pick(req, top_k, threshold, numpy=True)
        return {"answer": "관련 문서 원문을 찾았습니다." if references else "기준을 넘는 문서를 찾지 못했습니다. 핵심 단어나 문서 선택을 바꿔 보세요.",
                "mode": config.mode, "rag_used": bool(references), "references": references,
                "results": candidates, "threshold": threshold, "label": "검색 결과 · AI 생성 없음",
                "contextual_query": query}

    @app.post("/integrated-chat")
    def integrated_chat(req: ChatReq, n_results: int = Query(4, ge=1, le=8),
                        threshold: float = Query(config.threshold, ge=0, le=1)):
        candidates, references, query = pick(req, n_results, threshold)
        if config.mode == "demo":
            answer = ("문서에서 찾은 원문입니다. 데모 모드이므로 AI가 요약한 답변이 아닙니다.\n\n" +
                      "\n\n".join(f"[{ref['id']}] {ref['text']}" for ref in references[:3]) if references else
                      "관련 근거를 찾지 못했습니다. 담당자나 일정을 추측하지 않겠습니다. 질문에 구체적인 단어를 넣거나 관련 문서를 업로드해 주세요.")
            label = "데모 · 원문 발췌" if references else "데모 · 근거 없음"
        else:
            answer = engine().generate(req.message, req.history, references)
            label = "문서 기반 AI 답변" if references else "일반 AI · 문서 미참고"
        return {"answer": answer, "mode": config.mode, "rag_used": bool(references),
                "references": references, "candidates": candidates, "threshold": threshold, "label": label,
                "contextual_query": query}

    @app.post("/upload")
    async def upload(file: UploadFile = File(...), replace: bool = False):
        try:
            name = safe_filename(file.filename)
            content = await file.read(config.max_upload_bytes + 1)
        finally:
            await file.close()
        if len(content) > config.max_upload_bytes:
            raise HTTPException(413, "파일은 5MB 이하여야 합니다.")

        def save():
            with engine().lock:
                target = config.data_dir / name
                if target.exists() and not replace:
                    raise HTTPException(409, "같은 이름의 문서가 있습니다. 교체 옵션을 선택하세요.")
                prepared = engine().prepare(name, content)
                # 임베딩 실패 시 원본 파일은 보존됩니다.
                with tempfile.NamedTemporaryFile(dir=config.data_dir, suffix=".tmp", delete=False) as temp:
                    temp.write(content)
                    temp_path = Path(temp.name)
                try:
                    count = engine().index(name, content, prepared)
                    os.replace(temp_path, target)
                finally:
                    temp_path.unlink(missing_ok=True)
                return {"success": True, "filename": name, "chunks_added": count,
                        "message": f"{name} · {count}개 청크를 검색에 추가했습니다."}
        return await run_in_threadpool(save)

    @app.delete("/documents/{name}")
    def delete_document(name: str):
        name = safe_filename(name)
        with engine().lock:
            target = config.data_dir / name
            if not target.is_file():
                raise HTTPException(404, "삭제할 문서를 찾을 수 없습니다. 문서 목록을 새로고침하세요.")
            # 파일을 먼저 지웁니다. 청크 삭제가 실패해도 재시작 시 파일 기준으로 정리됩니다.
            target.unlink()
            engine().collection.delete(where={"source": name})
        return {"success": True, "filename": name, "message": f"{name} 문서를 검색에서 제외하고 삭제했습니다."}

    @app.get("/")
    def home():
        return FileResponse(BASE_DIR.parent / "front" / "index.html")

    app.mount("/assets", StaticFiles(directory=BASE_DIR.parent / "front"), name="assets")
    return app


app = create_app()

if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="127.0.0.1", port=int(os.getenv("PORT", "8000")))
