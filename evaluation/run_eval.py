"""검색 품질 평가. 실행: 프로젝트 루트에서 python -m evaluation.run_eval [--live] [--json 결과.json]

servers/data를 임시 폴더로 복사해 별도 Chroma DB에서 평가하므로 실제 색인을 바꾸지 않습니다.
기본은 demo(로컬 n-gram)입니다. --live를 주면 servers/.env의 GMS 임베딩을 호출하며 비용이 발생합니다.

지표 (임계값을 넘은 references 기준)
- hit@1: 첫 번째 근거가 기대 문서인 비율
- recall@k: 기대 문서가 근거 안에 있는 비율
- MRR: 기대 문서 순위의 역수 평균 (없으면 0)
- 원문 포함률: 근거 원문에 핵심 문구(must_contain)가 들어 있는 비율
- 근거 없음 정확도: 답이 없는 질문에서 근거를 하나도 채택하지 않은 비율
"""
import argparse
import json
import shutil
import tempfile
from pathlib import Path
from types import SimpleNamespace

from servers.engine import Engine
from servers.settings import BASE_DIR, Settings

QUESTIONS = Path(__file__).with_name("questions.json")
THRESHOLDS = (0.12, 0.17, 0.22, 0.27, 0.32)


def run_queries(engine, questions, top_k):
    """임계값과 무관한 후보 검색은 한 번만 수행합니다."""
    rows = []
    for item in questions:
        history = [SimpleNamespace(role="user", content=text) for text in item.get("history", [])]
        candidates, query = engine.retrieve(item["question"], history, top_k)
        rows.append({**item, "candidates": candidates, "contextual_query": query})
    return rows


def score(rows, threshold):
    answerable = [row for row in rows if row["expected_source"]]
    unanswerable = [row for row in rows if not row["expected_source"]]
    hit1 = recall = rr = contains = 0
    details = []
    for row in rows:
        refs = [c for c in row["candidates"] if c["similarity"] >= threshold]
        sources = [ref["source"] for ref in refs]
        rank = sources.index(row["expected_source"]) + 1 if row["expected_source"] in sources else 0
        found = any(row.get("must_contain", "\0") in ref["text"] for ref in refs)
        if row["expected_source"]:
            hit1 += rank == 1
            recall += rank > 0
            rr += 1 / rank if rank else 0
            contains += found
            ok = rank == 1
        else:
            ok = not refs
        details.append({"id": row["id"], "type": row["type"], "ok": ok, "rank": rank,
                        "top": f"{refs[0]['source']} ({refs[0]['similarity']:.3f})" if refs else "-"})
    n = max(len(answerable), 1)
    return {"threshold": threshold, "hit@1": hit1 / n, "recall@k": recall / n, "mrr": rr / n,
            "contains": contains / n,
            "reject": sum(d["ok"] for d in details if d["type"] == "unanswerable") / max(len(unanswerable), 1),
            "details": details}


def by_type(details, kind):
    picked = [d for d in details if d["type"] == kind]
    return f"{sum(d['ok'] for d in picked)}/{len(picked)}"


def evaluate(settings=None, top_k=4, questions=None):
    base = settings or Settings()
    questions = questions or json.loads(QUESTIONS.read_text(encoding="utf-8"))
    # Windows에서는 Chroma가 파일 잠금을 늦게 풀어 임시 폴더 정리 오류는 무시합니다.
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as temp:
        data = Path(temp) / "data"
        shutil.copytree(base.data_dir, data)
        engine = Engine(Settings(data_dir=data, db_dir=Path(temp) / "db", mode=base.mode,
                                 api_key=base.api_key, base_url=base.base_url,
                                 embedding_model=base.embedding_model, threshold=base.threshold))
        try:
            engine.load()
            rows = run_queries(engine, questions, top_k)
        finally:
            if engine.client:
                engine.client.close()
    thresholds = sorted({*THRESHOLDS, base.threshold})
    return {"mode": base.mode, "top_k": top_k, "default_threshold": base.threshold,
            "questions": len(questions), "results": [score(rows, t) for t in thresholds]}


def report(result):
    lines = [f"# 검색 평가 · mode={result['mode']} · 질문 {result['questions']}개 · top_k={result['top_k']}", "",
             "| 임계값 | hit@1 | recall@k | MRR | 원문 포함 | 근거 없음 정확도 | 일반 | 바꿔 말하기 | 후속 질문 |",
             "|---:|---:|---:|---:|---:|---:|---:|---:|---:|"]
    for r in result["results"]:
        mark = " (기본)" if r["threshold"] == result["default_threshold"] else ""
        lines.append(f"| {r['threshold']:.2f}{mark} | {r['hit@1']:.2f} | {r['recall@k']:.2f} | {r['mrr']:.2f} | "
                     f"{r['contains']:.2f} | {r['reject']:.2f} | {by_type(r['details'], 'answerable')} | "
                     f"{by_type(r['details'], 'paraphrase')} | {by_type(r['details'], 'follow_up')} |")
    default = next(r for r in result["results"] if r["threshold"] == result["default_threshold"])
    lines += ["", f"## 기본 임계값 {result['default_threshold']:.2f}의 문항별 결과", "",
              "| ID | 유형 | 판정 | 기대 문서 순위 | 1순위 근거 |", "|---|---|---|---:|---|"]
    lines += [f"| {d['id']} | {d['type']} | {'통과' if d['ok'] else '실패'} | {d['rank'] or '-'} | {d['top']} |"
              for d in default["details"]]
    return "\n".join(lines)


def main():
    parser = argparse.ArgumentParser(description="팀플메이트 검색 품질 평가")
    parser.add_argument("--top-k", type=int, default=4)
    parser.add_argument("--json", type=Path, help="결과를 JSON으로 저장할 경로")
    parser.add_argument("--live", action="store_true", help="servers/.env의 GMS 임베딩으로 평가 (API 비용 발생)")
    args = parser.parse_args()
    if args.live:
        settings = Settings(data_dir=BASE_DIR / "data", mode="live")
        print("live 모드: 문서와 질문을 GMS 임베딩 API로 전송합니다.\n")
    else:
        settings = Settings(data_dir=BASE_DIR / "data", mode="demo")
    result = evaluate(settings, args.top_k)
    print(report(result))
    if args.json:
        args.json.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")


if __name__ == "__main__":
    main()
