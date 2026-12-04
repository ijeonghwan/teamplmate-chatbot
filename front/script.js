"use strict";
// 수업의 fetch + async/await 흐름을 유지합니다. 외부 문자열은 textContent로만 출력합니다.
const $ = (selector) => document.querySelector(selector);
const storageKey = "teammate-chat-v1";
const state = { mode: "rag", busy: false, health: null, messages: [], activeRefs: [] };
let toastTimer;
const toast = (message) => {
  $("#toast").textContent = message;
  $("#toast").hidden = false;
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => { $("#toast").hidden = true; }, 4200);
};

async function request(path, options = {}) {
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), 180000);
  try {
    const response = await fetch(path, { ...options, signal: controller.signal });
    const data = await response.json();
    if (!response.ok) {
      const message = typeof data.detail === "string" ? data.detail : "입력 형식이나 길이를 확인해 주세요.";
      throw new Error(message);
    }
    return data;
  } catch (error) {
    if (error.name === "AbortError") throw new Error("응답 시간이 초과되었습니다. 업로드는 처리 중일 수 있으니 문서 목록을 확인하세요.");
    if (error instanceof TypeError) throw new Error("서버에 연결할 수 없습니다. 실행 창이 열려 있는지 확인하세요.");
    throw error;
  } finally { clearTimeout(timer); }
}

function node(tag, className, text) {
  const element = document.createElement(tag);
  if (className) element.className = className;
  if (text !== undefined) element.textContent = text;
  return element;
}

function saveConversation() {
  try { localStorage.setItem(storageKey, JSON.stringify(state.messages.slice(-40))); }
  catch { toast("브라우저 저장 공간이 부족해 대화를 저장하지 못했습니다."); }
}

function renderReferences(refs) {
  state.activeRefs = refs;
  const container = $("#references");
  container.replaceChildren();
  $("#ref-count").textContent = refs.length;
  if (!refs.length) {
    const empty = node("div", "empty-reference");
    empty.append(node("span", "", "❝"), node("p", "", "참고한 문서가 없습니다.\n문서 기반 답변이나 검색을 이용해 보세요."));
    container.append(empty);
    return;
  }
  refs.forEach((ref) => {
    const details = node("details", "reference-item");
    details.append(node("summary", "", `[${ref.id}] ${ref.source} · 청크 ${ref.chunk}`));
    details.append(node("span", "similarity", `코사인 유사도 ${Number(ref.similarity).toFixed(3)} · 정답 확률 아님`));
    details.append(node("p", "", ref.text));
    container.append(details);
  });
}

function appendMessage(message) {
  $("#welcome").hidden = true;
  const element = node("article", `message ${message.role === "user" ? "user" : message.error ? "error" : "bot"}`);
  if (message.role === "user") {
    element.setAttribute("aria-label", "내 질문");
    element.append(node("div", "message-body", message.content));
  } else {
    const avatar = node("span", "message-avatar", "✳");
    avatar.setAttribute("aria-hidden", "true");
    const body = node("div", "message-content");
    const meta = node("div", "message-meta", "팀플메이트");
    if (message.label) meta.append(node("span", "message-badge", message.label));
    if (message.contextual) {
      const badge = node("span", "message-badge context", "이전 질문 맥락 반영");
      badge.title = "‘그건’, ‘그럼’ 같은 후속 질문이라 직전 질문과 함께 검색했어요.";
      meta.append(badge);
    }
    body.append(meta, node("div", "message-body", message.content));
    if (message.references?.length) {
      const button = node("button", "source-button", `참고한 문서 조각 ${message.references.length}개 보기 ↗`);
      button.type = "button";
      button.addEventListener("click", () => {
        renderReferences(message.references);
        $(".reference-card").scrollIntoView({ behavior: "auto", block: "nearest" });
      });
      body.append(button);
    }
    element.append(avatar, body);
  }
  $("#conversation").append(element);
  $("#conversation").scrollTop = $("#conversation").scrollHeight;
}

function modeNote() {
  if (!state.health) return;
  const demo = state.health.mode === "demo";
  $("#mode-note").textContent = demo
    ? "데모 모드 · 외부 AI 호출 없이 로컬 벡터로 검색한 원문을 보여줍니다."
    : state.mode === "search" ? "벡터 검색 · AI 답변 생성 없이 관련 문서와 점수를 확인합니다."
    : state.mode === "chat" ? "일반 AI · 팀 문서를 검색하지 않고 대화합니다."
    : "RAG 모드 · 관련 문서를 검색한 뒤 AI가 근거를 바탕으로 답합니다.";
}

function setBusy(busy) {
  state.busy = busy;
  $("#send").disabled = busy;
  $("#new-chat").disabled = busy;
  document.querySelectorAll('input[name="mode"]').forEach((input) => { input.disabled = busy; });
  $("#conversation").setAttribute("aria-busy", String(busy));
}

async function sendMessage(event) {
  event?.preventDefault();
  if (state.busy) return;
  const text = $("#message").value.trim();
  if (!text) { $("#message").focus(); return; }
  if (text.length > 2000) { toast("질문은 2,000자 이내로 입력해 주세요."); return; }
  const currentMode = state.mode;
  // 검색 결과·오류·데모 발췌를 일반 AI의 대화 문맥으로 섞지 않습니다.
  const history = state.messages.filter((m) => m.mode === currentMode && !m.error)
    .slice(-8).map((m) => ({ role: m.role, content: m.content.slice(0, 8000) }));
  const question = { role: "user", content: text, mode: currentMode };
  state.messages.push(question);
  appendMessage(question);
  $("#message").value = "";
  $("#char-count").textContent = "0";
  setBusy(true);
  const loading = node("div", "loading", currentMode === "chat" ? "답변을 준비하고 있어요…" : "팀 기록에서 근거를 찾고 있어요…");
  $("#conversation").append(loading);
  loading.scrollIntoView({ block: "nearest" });
  try {
    const route = { rag: "/integrated-chat", search: "/search", chat: "/chat" }[currentMode];
    const params = currentMode === "chat" ? "" : `?threshold=${encodeURIComponent($("#threshold").value)}`;
    const data = await request(route + params, {
      method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ message: text, history, source: $("#source-filter").value || null })
    });
    const answer = { role: "assistant", content: data.answer, label: data.label,
      references: data.references || [], mode: currentMode, contextual: Boolean(data.contextual_query) };
    if (currentMode === "search" && answer.references.length) {
      answer.content += "\n\n" + answer.references.map((ref) => `[${ref.id}] ${ref.text}`).join("\n\n");
    }
    state.messages.push(answer);
    appendMessage(answer);
    renderReferences(answer.references);
  } catch (error) {
    const failure = { role: "assistant", content: error.message, label: "요청 실패", error: true, mode: currentMode };
    // 실패한 질문은 다음 요청의 대화 문맥에서 제외합니다.
    question.error = true;
    state.messages.push(failure);
    appendMessage(failure);
    renderReferences([]);
    $("#message").value = text;
    $("#char-count").textContent = text.length;
  } finally {
    loading.remove();
    setBusy(false);
    saveConversation();
    $("#message").focus();
  }
}

function documentRow(doc, removable = false) {
  const row = node("div", "document-row");
  const extension = doc.source.split(".").pop().toUpperCase();
  row.append(node("span", "document-icon", extension));
  const info = node("div", "document-info");
  info.append(node("strong", "", doc.source), node("small", "", `${doc.chunks}개 청크 · 검색 준비됨`));
  row.append(info);
  if (!removable) { row.append(node("span", "doc-ready", "✓")); return row; }
  const button = node("button", "doc-delete", "삭제");
  button.type = "button";
  button.setAttribute("aria-label", `${doc.source} 문서 삭제`);
  button.addEventListener("click", () => deleteDocument(doc.source, button));
  row.append(button);
  return row;
}

async function deleteDocument(source, button) {
  if (!confirm(`‘${source}’ 문서를 삭제할까요?
서버의 data 폴더에서 파일이 지워지며 되돌릴 수 없습니다.`)) return;
  button.disabled = true;
  try {
    const data = await request(`/documents/${encodeURIComponent(source)}`, { method: "DELETE" });
    $("#upload-status").textContent = data.message;
    await loadDocuments();
    toast("문서를 삭제했습니다. 이후 답변에서는 참고하지 않아요.");
  } catch (error) {
    $("#upload-status").textContent = error.message;
    button.disabled = false;
  }
}

async function loadDocuments() {
  const data = await request("/documents");
  $("#doc-count").textContent = data.documents.length;
  $("#document-list").replaceChildren();
  $("#library-list").replaceChildren();
  const selected = $("#source-filter").value;
  $("#source-filter").replaceChildren(new Option("전체 문서", ""));
  data.documents.forEach((doc) => {
    $("#document-list").append(documentRow(doc));
    $("#library-list").append(documentRow(doc, true));
    $("#source-filter").append(new Option(doc.source, doc.source));
  });
  if (data.documents.some((doc) => doc.source === selected)) $("#source-filter").value = selected;
  if (!data.documents.length) {
    $("#document-list").textContent = "연결된 문서가 없습니다. 첫 문서를 추가하세요.";
    $("#library-list").textContent = "연결된 문서가 없습니다.";
  }
}

const openLibrary = () => {
  $("#library-dialog").showModal();
  loadDocuments().catch((error) => { $("#upload-status").textContent = error.message; });
};
["#open-library", "#side-upload", "#upload-toggle"].forEach((id) => $(id).addEventListener("click", openLibrary));
$("#close-dialog").addEventListener("click", () => $("#library-dialog").close());
$("#nav-chat").addEventListener("click", () => $("#message").focus());
$("#chat-form").addEventListener("submit", sendMessage);
$("#message").addEventListener("keydown", (event) => {
  if (event.key === "Enter" && !event.shiftKey && !event.isComposing && event.keyCode !== 229) {
    event.preventDefault();
    $("#chat-form").requestSubmit();
  }
});
$("#message").addEventListener("input", () => { $("#char-count").textContent = $("#message").value.length; });
document.querySelectorAll("[data-prompt]").forEach((button) => button.addEventListener("click", () => {
  if (state.busy) return;
  $("#message").value = button.dataset.prompt;
  $("#char-count").textContent = button.dataset.prompt.length;
  $("#message").focus();
  $("#chat-form").requestSubmit();
}));
document.querySelectorAll('input[name="mode"]').forEach((input) => input.addEventListener("change", () => {
  state.mode = input.value;
  modeNote();
}));
$("#threshold").addEventListener("input", () => { $("#threshold-value").value = Number($("#threshold").value).toFixed(2); });
$("#new-chat").addEventListener("click", () => {
  state.messages = [];
  $("#conversation").querySelectorAll(".message").forEach((element) => element.remove());
  $("#welcome").hidden = false;
  $("#message").value = "";
  $("#char-count").textContent = "0";
  renderReferences([]);
  saveConversation();
  $("#message").focus();
  toast("새 대화를 시작합니다. 기존 대화 기록은 지워졌어요.");
});
$("#export-chat").addEventListener("click", () => {
  if (!state.messages.length) { toast("질문을 보내면 대화를 내려받을 수 있어요."); return; }
  const text = "팀플메이트 대화 기록\n\n" + state.messages.map((m) =>
    `${m.role === "user" ? "나" : "팀플메이트"}${m.label ? ` (${m.label})` : ""}\n${m.content}\n` +
    (m.references || []).map((r) => `[${r.id}] ${r.source} / 청크 ${r.chunk} / 유사도 ${r.similarity}\n${r.text}`).join("\n")
  ).join("\n\n");
  const url = URL.createObjectURL(new Blob(["\ufeff" + text], { type: "text/plain;charset=utf-8" }));
  const anchor = node("a");
  anchor.href = url;
  anchor.download = "팀플메이트_대화기록.txt";
  document.body.append(anchor); anchor.click(); anchor.remove();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
});

$("#upload-form").addEventListener("submit", async (event) => {
  event.preventDefault();
  const file = $("#document-file").files[0];
  if (!file || $("#upload-submit").disabled) return;
  if (file.size > 5 * 1024 * 1024) { $("#upload-status").textContent = "파일은 5MB 이하여야 합니다."; return; }
  if (!/\.(md|txt|pdf)$/i.test(file.name)) { $("#upload-status").textContent = "TXT, MD, PDF 파일을 선택하세요."; return; }
  const formData = new FormData();
  formData.append("file", file);
  $("#upload-submit").disabled = true;
  $("#upload-status").textContent = "문서를 읽고 검색에 연결하고 있어요…";
  try {
    const data = await request(`/upload?replace=${$("#replace-file").checked}`, { method: "POST", body: formData });
    $("#upload-status").textContent = data.message;
    $("#upload-form").reset();
    await loadDocuments();
    toast("문서를 연결했습니다. 새 질문을 보내보세요.");
  } catch (error) { $("#upload-status").textContent = error.message; }
  finally { $("#upload-submit").disabled = false; }
});

async function init() {
  try {
    const saved = JSON.parse(localStorage.getItem(storageKey) || "[]");
    if (Array.isArray(saved)) {
      state.messages = saved.filter((m) => m && ["user", "assistant"].includes(m.role) && typeof m.content === "string"
        && m.content.length <= 30000 && ["rag", "chat", "search"].includes(m.mode)).slice(-40);
      state.messages.forEach((m) => {
        m.references = Array.isArray(m.references) ? m.references.filter((r) => r && typeof r.source === "string" && typeof r.text === "string" && Number.isFinite(r.similarity)).slice(0, 8) : [];
        appendMessage(m);
      });
      const last = [...state.messages].reverse().find((m) => m.references?.length);
      if (last) renderReferences(last.references);
    }
  } catch { /* 저장이 차단되거나 오래된 데이터가 손상되어도 채팅은 계속 동작합니다. */ }
  try {
    state.health = await request("/health");
    $("#connection").textContent = state.health.mode === "demo" ? "로컬 데모 연결됨" : "AI 모드 연결됨";
    $("#threshold").value = state.health.threshold;
    $("#threshold-value").value = Number(state.health.threshold).toFixed(2);
    modeNote();
    await loadDocuments();
    if (state.health.warnings.length) toast(state.health.warnings.join("\n"));
  } catch (error) {
    $("#connection").textContent = "서버 연결 필요";
    $("#connection").classList.add("offline");
    $("#mode-note").textContent = error.message;
    $("#document-list").textContent = "서버 연결 후 페이지를 새로고침해 주세요.";
  }
}
init();
