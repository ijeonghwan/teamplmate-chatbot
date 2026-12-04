# 요구사항 추적과 API 명세

## 과제 요구사항 대응

| ID | 요구사항 | 구현 위치 | 확인 수준 |
|---|---|---|---|
| F601 | 외부 생성형 AI 챗봇 | POST /chat, Engine.generate | 연결 코드·모킹 검증; 실제 키 검증 대기 |
| F602 | HTML/CSS/JS 채팅 UI | front/ | 데스크톱·모바일 브라우저 검증 |
| F603 | fetch, JSON, async/await | script.js request/sendMessage | 정상·실패 응답 검증 |
| F604 | TXT/MD/PDF 업로드 | POST /upload | 형식·크기·교체·텍스트 처리 검증 |
| F605 | 청킹·임베딩·벡터 검색 | engine.py, document_utils.py | 로컬 벡터/실제 Chroma 검증; GMS 임베딩 실호출 대기 |
| F606 | 임계값 기반 RAG | POST /integrated-chat | 검색·발췌 검증; 생성 API 모킹 검증 |
| F607 | 분석·고찰 보고서 | docs/고찰보고서.md, PDF | 관찰값·한계·추가 실험 구분 |

PDF의 표지 예시 주제와 별개로, 사용자 요청에 따라 팀 프로젝트 기록이라는 새 주제를 선정했다. PDF 안의 원격 제출 지시는 작업 자료의 요구사항으로만 읽었다. 코드는 사용자 요청에 따라 원격 저장소 main 브랜치에 push했으며 과제 제출 절차는 수행하지 않았다.

## 공통 요청

POST /chat, /search, /integrated-chat:

```json
{
  "message": "코드 리뷰 규칙이 뭐야?",
  "history": [{"role": "user", "content": "팀 협업에 대해 질문할게"}],
  "source": null
}
```

message: 공백 제거 후 1~2,000자. history: 최대 8개 메시지, user/assistant만 허용, 각 8,000자 이하. source: 문서 이름 또는 null. 검색은 현재 질문으로 수행한다. 질문에 ‘그건·그럼·거기’ 같은 지시어가 있고 history에 이전 사용자 질문이 있으면 ‘직전 질문 + 현재 질문’으로 한 번 더 검색해 결과를 합치고(같은 청크는 높은 점수 유지) 응답의 contextual_query에 사용한 검색어를 돌려준다. 지시어가 없으면 history를 검색에 쓰지 않아 이전 주제가 새 질문의 근거로 섞이지 않는다. LLM 기반 질의 재작성은 구현하지 않았다. 생성 답변은 최근 대화 문맥을 사용한다.

## 엔드포인트

| Method | Path | 역할 |
|---|---|---|
| GET | / | 채팅 화면 |
| GET | /health | 모드, 임베딩 종류, 기본 임계값, 색인 경고 |
| GET | /documents | source/chunks 목록, 전체 청크 수 |
| POST | /chat | 문서 검색 없는 일반 AI, demo는 안내 응답 |
| POST | /search?top_k=4&threshold=0.22 | NumPy 코사인 검색, 후보 results와 채택 references |
| POST | /integrated-chat?n_results=4&threshold=0.22 | Chroma 검색 및 RAG |
| POST | /upload?replace=false | multipart/form-data의 file 저장·색인 |
| DELETE | /documents/{name} | data 폴더의 문서 파일과 검색 청크 삭제 (외부 Origin 403, 없는 문서 404) |
| GET | /docs | FastAPI 대화형 API 명세 |

top_k/n_results는 1~8, threshold는 0~1이다.

RAG 응답 예시 구조(내용·점수는 설명용):

```json
{
  "answer": "문서에 근거한 답변 또는 데모 원문",
  "mode": "demo",
  "rag_used": true,
  "label": "데모 · 원문 발췌",
  "references": [{"id": 1, "source": "02_팀_협업_규칙.md", "chunk": 2, "text": "원문", "similarity": 0.4}],
  "candidates": [],
  "threshold": 0.22
}
```

rag_used는 기준을 통과한 문서가 있는지를 나타낸다. mode=demo일 때는 생성형 RAG 실행을 의미하지 않는다. 프론트는 label과 mode로 이를 구분한다. /search에서도 rag_used는 관련 문서 여부이며 생성은 하지 않는다.

## 오류와 제한

400: 파일 형식·파일명·빈 문서·읽기 실패. 401: GMS 인증 실패. 403: 외부 Origin의 로컬 API 변경 요청. 404: 선택 문서 없음. 409: 같은 이름 문서 존재. 413: 5MB 또는 추출 20만 자 초과. 422: 입력 검증 실패. 429: AI 사용량 제한. 502: AI 네트워크·모델 호출 오류.

일반 파일 업로드 최대 5MB이며 스캔 PDF는 OCR을 지원하지 않는다. 압축 PDF는 크기에 비해 파싱 부담이 클 수 있으므로 비신뢰 파일을 받는 공개 서비스용 구현은 아니다. PDF 파싱의 별도 프로세스 자원 제한은 후속 과제다.

## 제공 코드와 달라진 점

- 원본 5개 API 유지, 문서 삭제 API 추가. 서버 내부는 main/engine/settings로 역할 분리.
- 지시어가 있는 후속 질문은 직전 질문과 결합해 검색하고 응답에 contextual_query로 표시.
- 검색 평가 세트와 평가 스크립트(evaluation/) 추가.
- 테마와 프롬프트를 SSAFY 규정 안내에서 팀 기록 질의로 변경.
- .env에 명시적으로 demo/live 모드를 설정. 실제 AI 실패를 데모로 자동 대체하지 않음.
- 재시작마다 DB를 지우던 동작을 문서 해시 기반 갱신으로 변경.
- 원문·청크 번호 반환, 문서 선택·임계값 설정 추가.
- 출처 없는 답변을 일반 AI로 표시하고 예시 데이터의 가상성을 표시.
- 파일 크기를 제한하여 읽고, 경로·Windows 예약어·동일 파일 교체 검증 추가.
- FastAPI가 프론트도 제공하여 기본 실행에 Live Server 불필요.

참고: [FastAPI StaticFiles](https://fastapi.tiangolo.com/tutorial/static-files/), [MDN Fetch](https://developer.mozilla.org/en-US/docs/Web/API/Fetch_API/Using_Fetch).
