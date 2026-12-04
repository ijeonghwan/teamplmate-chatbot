"""실제 Chroma + FastAPI를 연결하고 외부 AI는 명시적으로 모킹합니다."""
from pathlib import Path
from types import SimpleNamespace
import shutil

import httpx
import numpy as np
import pytest
from fastapi.testclient import TestClient
from openai import AuthenticationError

from servers.document_utils import make_chunks
from servers.engine import Engine, local_vectors
from servers.main import ChatReq, create_app
from servers.settings import Settings


@pytest.fixture
def client(tmp_path):
    data = tmp_path / "data"
    data.mkdir()
    for source in (Path(__file__).parents[1] / "servers" / "data").glob("0[1-5]_*.md"):
        shutil.copy2(source, data / source.name)
    settings = Settings(data_dir=data, db_dir=tmp_path / "chroma", mode="demo")
    with TestClient(create_app(settings)) as test_client:
        yield test_client


def test_health_and_static(client):
    assert client.get("/health").json()["mode"] == "demo"
    assert client.get("/").status_code == 200
    assert client.get("/assets/script.js").status_code == 200
    assert client.get("/assets/script.js").headers["content-type"].startswith("text/javascript")
    assert len(client.get("/documents").json()["documents"]) == 5
    assert client.get("/assets/../servers/.env").status_code == 404


@pytest.mark.parametrize("message", ["", "   ", "가" * 2001])
def test_invalid_input(client, message):
    assert client.post("/chat", json={"message": message}).status_code == 422


def test_demo_never_claims_generation(client):
    result = client.post("/chat", json={"message": "안녕"}).json()
    assert "AI 미사용" in result["label"]
    assert result["rag_used"] is False


def test_rag_retrieves_real_excerpt(client):
    result = client.post("/integrated-chat", json={"message": "코드 리뷰 PR 머지 규칙"}).json()
    assert result["rag_used"]
    assert result["references"][0]["source"] == "02_팀_협업_규칙.md"
    assert "1명의 승인" in result["answer"]
    assert "AI가 요약한 답변이 아닙니다" in result["answer"]


def test_numpy_and_chroma_agree(client):
    message = {"message": "발표 자료와 시연 준비 담당자"}
    a = client.post("/search", json=message).json()
    b = client.post("/integrated-chat", json=message).json()
    assert a["references"][0]["source"] == b["references"][0]["source"]
    assert abs(a["references"][0]["similarity"] - b["references"][0]["similarity"]) < .001


def test_missing_evidence(client):
    result = client.post("/integrated-chat", json={"message": "zzzzqxxvv"}).json()
    assert result["references"] == []
    assert result["rag_used"] is False
    assert "추측하지" in result["answer"]


def test_filter_and_threshold(client):
    body = {"message": "코드 리뷰 PR 머지 규칙", "source": "02_팀_협업_규칙.md"}
    refs = client.post("/search?threshold=0", json=body).json()["references"]
    assert refs and all(r["source"] == body["source"] for r in refs)
    assert client.post("/search?threshold=1.5", json=body).status_code == 422
    assert client.post("/search", json={"message": "질문", "source": "missing.md"}).status_code == 404


def test_upload_replace_and_restart(client, monkeypatch):
    files = {"file": ("추가일정.md", "# 리허설\n리허설은 11월 2일 오후 3시입니다.".encode(), "text/markdown")}
    assert client.post("/upload", files=files).status_code == 200
    assert client.post("/upload", files=files).status_code == 409
    replacement = {"file": ("추가일정.md", "# 리허설\n리허설은 11월 5일 오전 10시로 변경되었습니다.".encode(), "text/markdown")}
    assert client.post("/upload?replace=true", files=replacement).status_code == 200
    result = client.post("/search?threshold=0", json={"message": "리허설", "source": "추가일정.md"}).json()
    assert "11월 5일" in result["references"][0]["text"]
    assert "11월 2일" not in str(result)
    engine = client.app.state.engine
    reloaded = Engine(engine.settings)
    monkeypatch.setattr(reloaded, "embed", lambda _: pytest.fail("변경 없는 문서는 다시 임베딩하면 안 됨"))
    reloaded.load()
    assert len(reloaded.documents()) == 6


@pytest.mark.parametrize("filename,content,status", [
    ("../escape.md", b"body", 400), ("CON.txt", b"body", 400),
    ("bad.exe", b"body", 400), ("empty.txt", b"", 400),
    ("broken.pdf", b"not a pdf", 400), ("huge.txt", b"a" * (5*1024*1024+1), 413),
])
def test_upload_validation(client, filename, content, status):
    assert client.post("/upload", files={"file": (filename, content)}).status_code == status


def test_upload_pdf_and_cp949(client):
    # 텍스트 없는 PDF는 거절, CP949 문서는 한국어를 복구합니다.
    from io import BytesIO
    from pypdf import PdfWriter
    writer = PdfWriter(); writer.add_blank_page(300, 300)
    buffer = BytesIO(); writer.write(buffer)
    assert client.post("/upload", files={"file": ("blank.pdf", buffer.getvalue())}).status_code == 400
    assert client.post("/upload", files={"file": ("한글.txt", "검색 가능한 한글 문서입니다".encode("cp949"))}).status_code == 200


def test_text_pdf_upload(client):
    from io import BytesIO
    from pypdf import PdfWriter
    from pypdf.generic import NameObject, DictionaryObject, DecodedStreamObject
    writer = PdfWriter()
    page = writer.add_blank_page(300, 300)
    font = DictionaryObject({NameObject("/Type"): NameObject("/Font"),
                             NameObject("/Subtype"): NameObject("/Type1"),
                             NameObject("/BaseFont"): NameObject("/Helvetica")})
    page[NameObject("/Resources")] = DictionaryObject({NameObject("/Font"): DictionaryObject({NameObject("/F1"): writer._add_object(font)})})
    stream = DecodedStreamObject()
    stream.set_data(b"BT /F1 12 Tf 30 250 Td (Project rehearsal is Monday at three.) Tj ET")
    page[NameObject("/Contents")] = writer._add_object(stream)
    buffer = BytesIO(); writer.write(buffer)
    assert client.post("/upload", files={"file": ("notes.pdf", buffer.getvalue())}).status_code == 200
    result = client.post("/search?threshold=0", json={"message": "rehearsal", "source": "notes.pdf"}).json()
    assert "Monday" in result["references"][0]["text"]


def test_live_routes_with_mock_provider(tmp_path, monkeypatch):
    from servers import engine as engine_module
    captured = []
    def fake_response(**kwargs):
        captured.append(kwargs)
        return SimpleNamespace(output_text="모의 AI 답변 [1]")
    def fake_embedding(**kwargs):
        return SimpleNamespace(data=[SimpleNamespace(index=i, embedding=v) for i, v in enumerate(local_vectors(kwargs["input"]))])
    monkeypatch.setattr(engine_module, "OpenAI", lambda **kwargs: SimpleNamespace(
        responses=SimpleNamespace(create=fake_response), embeddings=SimpleNamespace(create=fake_embedding), close=lambda: None))
    data = tmp_path / "data"; data.mkdir()
    (data / "rules.md").write_text("# 코드 리뷰\n코드 리뷰는 팀원 1명이 승인해야 합니다.", encoding="utf-8")
    settings = Settings(data_dir=data, db_dir=tmp_path/"db", mode="live", api_key="test-key-not-real")
    with TestClient(create_app(settings)) as api:
        plain = api.post("/chat", json={"message": "협업 조언"}).json()
        assert plain["mode"] == "live" and plain["rag_used"] is False
        rag = api.post("/integrated-chat", json={"message": "코드 리뷰"}).json()
        assert rag["rag_used"] is True
        assert rag["label"] == "문서 기반 AI 답변"
        fallback = api.post("/integrated-chat", json={"message": "zzzzqqqqvv"}).json()
        assert fallback["rag_used"] is False
        assert fallback["label"] == "일반 AI · 문서 미참고"
    assert len(captured) == 3
    assert "rules.md" in captured[1]["instructions"]


def test_external_origin_rejected(client):
    assert client.post("/upload", headers={"Origin": "https://untrusted.example"},
                       files={"file": ("test.txt", b"text")}).status_code == 403


def test_chunking_long_line():
    chunks = make_chunks("# 제목\n" + "가나다" * 800, size=600, overlap=80)
    assert len(chunks) > 1
    assert all(len(c) < 650 and "제목" in c for c in chunks)


def test_local_vectors_are_stable_and_normalized():
    a, b = local_vectors(["코드 리뷰", "코드 리뷰"])
    assert a == b
    assert abs(np.linalg.norm(a) - 1) < 1e-6


def test_live_generation_contract(client):
    engine = client.app.state.engine
    captured = {}
    def fake_response(**kwargs):
        captured.update(kwargs)
        return SimpleNamespace(output_text="리뷰 승인 1명이 필요합니다. [1]")
    engine.client = SimpleNamespace(responses=SimpleNamespace(create=fake_response), close=lambda: None)
    req = ChatReq(message="리뷰 규칙?", history=[{"role": "user", "content": "팀 규칙 알려줘"}])
    result = engine.generate(req.message, req.history, [{"id": 1, "text": "승인 1명", "source": "rules.md"}])
    assert "[1]" in result
    assert "rules.md" in captured["instructions"]
    assert captured["input"][-1]["content"] == "리뷰 규칙?"
    assert "GMS_KEY" not in str(captured)


def test_api_auth_error_does_not_expose_secret(client):
    engine = client.app.state.engine
    def fail():
        raise AuthenticationError("secret-token", response=httpx.Response(401, request=httpx.Request("POST", "https://example.com")), body={})
    with pytest.raises(Exception) as exc:
        engine.call(fail)
    assert exc.value.status_code == 401
    assert "secret-token" not in str(exc.value)


def test_follow_up_question_uses_previous_question(client):
    history = [{"role": "user", "content": "코드 리뷰와 PR 머지 규칙 알려줘"}]
    alone = client.post("/integrated-chat", json={"message": "그건 누가 승인해?"}).json()
    follow = client.post("/integrated-chat", json={"message": "그건 누가 승인해?", "history": history}).json()
    assert alone["contextual_query"] is None and alone["references"] == []
    assert "코드 리뷰" in follow["contextual_query"]
    assert follow["references"][0]["source"] == "02_팀_협업_규칙.md"


def test_independent_question_ignores_history(client):
    history = [{"role": "user", "content": "코드 리뷰와 PR 머지 규칙 알려줘"}]
    result = client.post("/search", json={"message": "점심 메뉴는 뭐로 정했어?", "history": history}).json()
    assert result["contextual_query"] is None
    assert result["references"] == []


def test_delete_document(client):
    client.post("/upload", files={"file": ("임시회의.md", "# 회식\n회식 장소는 학교 앞 분식집입니다.".encode())})
    assert client.post("/search?threshold=0", json={"message": "회식 장소", "source": "임시회의.md"}).json()["references"]
    assert client.delete("/documents/임시회의.md", headers={"Origin": "https://untrusted.example"}).status_code == 403
    assert client.delete("/documents/임시회의.md").status_code == 200
    assert "임시회의.md" not in str(client.get("/documents").json())
    assert not (client.app.state.engine.settings.data_dir / "임시회의.md").exists()
    assert client.delete("/documents/임시회의.md").status_code == 404
    assert client.delete("/documents/CON.md").status_code == 400


def test_retrieval_evaluation_runs(tmp_path):
    from evaluation.run_eval import evaluate
    result = evaluate(Settings(data_dir=Path(__file__).parents[1] / "servers" / "data",
                               db_dir=tmp_path / "unused", mode="demo"))
    default = next(r for r in result["results"] if r["threshold"] == result["default_threshold"])
    # 데모 n-gram 기준선. 검색 로직 변경으로 품질이 떨어지면 실패합니다.
    assert default["hit@1"] >= 0.5 and default["reject"] == 1.0
    assert all(d["ok"] for d in default["details"] if d["id"] in {"F01", "F02"})
