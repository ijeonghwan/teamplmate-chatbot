# 팀플메이트 | 우리 팀의 기억을 연결하다

회의록·팀 규칙·결정 기록에서 **누가, 무엇을, 왜 하기로 했는지** 찾아주는 팀 프로젝트 문서 챗봇입니다.

정환 · 하나 / ChatBot 프로젝트 / 2026-10-30

![팀플메이트 화면](docs/screenshots/01_home_desktop.png)

## 바로 실행하기

Windows에서 **`start.bat`를 더블클릭**한 뒤 브라우저에서 **http://127.0.0.1:8000**을 엽니다.

- Python 3.12 이상을 권장합니다. 첫 실행에서는 패키지를 설치하므로 인터넷과 시간이 필요합니다.
- 서버 실행 창을 열어 둡니다. 종료하려면 해당 창에서 `Ctrl+C`를 누릅니다.
- 기본값은 **데모 모드**입니다. 키 없이 문서 검색·업로드·원문 발췌가 동작합니다.
- **데모는 생성형 AI 답변이 아닙니다. F601과 실제 생성형 RAG 검증은 아래 live 설정이 필요합니다.**
- `front/index.html`을 파일로 직접 열지 말고 서버 주소로 접속하세요. 프론트와 API를 같은 서버가 제공합니다.

수동 실행:

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements-lock.txt
Copy-Item servers/.env.example servers/.env
.\.venv\Scripts\python.exe -m servers.main
```

`servers/.env`가 이미 있다면 복사 단계를 생략합니다. 가상환경 활성화가 필요 없어 PowerShell 실행 정책을 변경할 필요도 없습니다.

## 실제 GMS AI 연결

`servers/.env`를 다음처럼 수정하고 서버를 다시 실행합니다.

```dotenv
APP_MODE=live
GMS_KEY=발급받은_실제_키로_교체
GMS_BASE_URL=https://gms.ssafy.io/gmsapi/api.openai.com/v1
GPT_MODEL=gpt-5-nano
EMBEDDING_MODEL=text-embedding-3-small
SIMILARITY_THRESHOLD=0.22
PORT=8000
```

키와 모델 접근 권한은 사용자가 발급받은 GMS 계정에서 확인합니다. `.env`는 Git에 포함하지 않습니다. 키는 브라우저에 입력하거나 노출하지 않습니다. live 모드는 문서의 텍스트를 임베딩 API로, 질문·최근 대화·검색 문서를 생성 API로 전송하므로 공유 가능한 자료만 사용합니다.

**생성형 답변 API는 호출하지 않았습니다.** 다만 2026-10-30 검색 평가 스크립트를 만드는 중 live 설정이 적용되어 GMS 임베딩 API가 두 차례(예시 문서 5개 + 평가 질문 22개 분량) 호출되었습니다. 그 결과는 보고서 수치에 사용하지 않았고, 이후 평가 스크립트는 `--live`를 명시할 때만 API를 호출하도록 바꾸었습니다. API 요청 형식과 오류 처리는 모의 응답으로 검증했습니다. 실제 모델의 응답 품질·권한·요금·지연은 아직 검증하지 않았습니다. 인증 오류 시 데모 답변으로 몰래 대체하지 않고 오류를 표시합니다.

## 구현 기능

| 화면 기능 | 동작 |
|---|---|
| 문서 기반 답변 | Chroma 검색 → 유사도 필터 → live에서는 AI 생성, demo에서는 원문 발췌 |
| 문서 검색 | NumPy 코사인 유사도로 관련 원문과 점수 확인; AI 생성 없음 |
| 일반 AI | `/chat`으로 문서 검색 없는 AI 대화; demo에서는 연결 안내 |
| 문서 보관함 | TXT/MD/PDF 업로드, 문서 목록, 동일 파일 명시적 교체, 문서 삭제 |
| 후속 질문 검색 | ‘그건 누가 승인해?’처럼 지시어가 있으면 직전 질문과 합쳐 다시 검색하고 답변에 ‘이전 질문 맥락 반영’ 표시 |
| 근거 패널 | 파일 이름, 청크 번호, 실제 원문, 유사도 표시 |
| 검색 설정 | 특정 문서 필터, 유사도 기준 0~1 조정 |
| 대화 | 한글 IME 처리, 로딩, 오류, 최근 대화 복원, TXT 내보내기, 새 대화 |
| 반응형 UI | 데스크톱·모바일, 키보드 탐색, 레이블·상태 안내 |

대화는 같은 브라우저의 localStorage에 최근 40개 메시지를 저장합니다. 새 대화를 시작하면 저장 기록도 지워집니다. 서버의 업로드 문서는 별도로 남습니다. 현재는 단일 로컬 워크스페이스이며 로그인·사용자별 문서 격리를 제공하지 않습니다.

## 폴더 구조

```text
chatbot_pjt_jeonghwan_hana/
├─ start.bat                   # Windows 실행
├─ README.md
├─ requirements-lock.txt       # 실제 검증한 환경의 고정 버전
├─ requirements-dev.txt
├─ front/
│  ├─ index.html
│  ├─ style.css
│  └─ script.js
├─ servers/
│  ├─ main.py                  # 기존 5개 API + 문서 삭제 API + 프론트 정적 제공
│  ├─ engine.py                # 임베딩, 검색, AI 생성
│  ├─ settings.py
│  ├─ document_utils.py        # 제공 코드의 문서 읽기·청킹 활용
│  ├─ requirements.txt
│  ├─ .env.example
│  └─ data/                    # 직접 작성한 가상 팀 기록 5개
├─ examples/                   # 업로드 전후 비교용 추가 문서
├─ evaluation/                 # 검색 평가 세트(22문항)와 평가 스크립트
├─ tests/test_app.py
└─ docs/
   ├─ 기획서.md
   ├─ 요구사항_및_API.md
   ├─ 고찰보고서.md
   ├─ 발표_시연가이드.md
   ├─ 데이터_출처.md
   ├─ 검증결과.md
   ├─ 기획_및_고찰보고서.pdf     # report/report.html에서 생성
   ├─ report/                  # PDF 원본 HTML과 생성 스크립트
   ├─ retrieval-eval-demo.json # 검색 평가 결과
   └─ screenshots/
```

`.venv`, `servers/.env`, `servers/chroma_data`는 실행 시 생성되며 제출 ZIP과 Git에서 제외합니다. 업로드된 팀 문서는 `data`에 저장됩니다. Git에 추가할 때에는 해당 문서의 공유 가능 여부를 확인하세요.

## 설계의 핵심

```mermaid
flowchart LR
    U[질문 / 문서 업로드] --> F[HTML · CSS · JavaScript]
    F -->|fetch JSON / FormData| A[FastAPI]
    A --> C[문서 파싱 · 제목 기준 청킹]
    C --> E[demo: 로컬 n-gram / live: GMS 임베딩]
    E --> V[(ChromaDB)]
    A --> Q[질문 벡터]
    Q --> V
    V --> S[유사도 필터]
    S --> G[demo: 발췌 / live: GMS 답변]
    G --> R[답변 + 출처 + 원문]
    R --> F
```

- 제공 서버의 `/chat`, `/search`, `/integrated-chat`, `/upload`, `/documents`를 유지했습니다.
- 서버 재시작 시 문서 SHA-256을 비교하여 바뀐 자료만 다시 임베딩합니다.
- demo/live 및 임베딩 모델 설정이 다른 컬렉션은 분리합니다.
- 유사도는 정답 확률이 아닙니다. 데모 문자 벡터와 AI 의미 벡터의 점수를 직접 비교하지 않습니다.
- 제목 포함 600자 내외 청킹이며 긴 줄에는 80자 중첩이 적용됩니다. 원본 유틸의 짧은 마지막 줄 중첩 규칙도 유지합니다.
- PDF는 텍스트 추출만 지원하며 OCR은 구현하지 않았습니다.

## 검증하기

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
.\.venv\Scripts\python.exe -m pytest tests -q
```

검색 품질은 평가 세트로 측정합니다. 기본은 API 호출 없는 demo이며, `--live`를 붙여야 GMS 임베딩을 호출합니다(비용 발생).

```powershell
.\.venv\Scripts\python.exe -m evaluation.run_eval --json docs/retrieval-eval-demo.json
```

일반·바꿔 말하기·후속·답 없는 질문으로 hit@1, recall@k, MRR, 원문 포함률, 근거 없음 정확도를 임계값별로 출력합니다.

테스트는 임시 데이터베이스를 사용하며 실제 팀 문서를 바꾸지 않습니다. 구체적 결과는 `docs/검증결과.md`와 스크린샷을 참고하세요.

## 자주 발생하는 문제

- **포트 사용 중**: 이미 실행 중인 서버 창을 확인하거나 `.env`의 PORT를 변경하고 변경한 주소로 접속합니다.
- **Python을 찾을 수 없음**: Python을 설치한 뒤 터미널에서 `python --version`을 확인합니다.
- **GMS 인증/권한 오류**: 키, 서비스 주소, 허용 모델을 확인합니다. 설정 후 서버 재시작이 필요합니다.
- **업로드 거절**: 5MB, 텍스트 20만 자, 파일명·확장자 제한을 확인합니다. 같은 이름은 교체 옵션이 필요합니다.
- **검색 결과 없음**: 구체적인 주제어로 질문하거나 문서 필터·유사도 기준을 확인합니다.
- **문서 수정 후 반영 안 됨**: 보관함에서 같은 이름으로 교체하거나 파일을 직접 수정한 경우 서버를 재시작합니다.

## 참고 및 재사용 범위

수업 제공 `Live/servers/document_utils.py`를 재사용하고 서버의 API·RAG 흐름을 확장했습니다. 제공 자료 PDF는 제출 폴더에 재배포하지 않습니다. 기술 구현은 [FastAPI 정적 파일 문서](https://fastapi.tiangolo.com/tutorial/static-files/)와 [MDN Fetch 문서](https://developer.mozilla.org/en-US/docs/Web/API/Fetch_API/Using_Fetch)를 참고했습니다.

코드는 2026-10-30 원격 저장소(lab.ssafy.com)의 `main` 브랜치에 push했습니다. 과제 제출 절차와 실제 AI 화면 검증·캡처는 아직 남아 있습니다.
