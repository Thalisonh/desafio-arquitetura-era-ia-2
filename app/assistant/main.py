import json
import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI, Header, HTTPException

from . import cache, config, content_policy, db, hr, knowledge, llm, retrieval, telemetry
from .prompt import build_messages
from .schemas import AskRequest, AskResponse, DocumentRequest

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
log = logging.getLogger("assistant.main")


@asynccontextmanager
async def lifespan(_: FastAPI):
    telemetry.setup()
    db.init()
    knowledge.seed()
    yield


app = FastAPI(title="Vereda RH - assistente", lifespan=lifespan)


def require_tenant(tenant_id: str | None) -> str:
    if not tenant_id:
        raise HTTPException(status_code=401, detail="tenant não identificado")
    return tenant_id


def require_hr(role: str | None) -> None:
    if role != "hr":
        raise HTTPException(status_code=403, detail="apenas o RH da empresa pode gerenciar documentos")


def parse_model_output(text: str) -> tuple[str, list[str]]:
    try:
        data = json.loads(text)
        return str(data["answer"]), [str(s) for s in data.get("sources", [])]
    except (ValueError, KeyError, TypeError):
        return text, []


@app.get("/health")
def health():
    return {"status": "ok"}


@app.post("/ask", response_model=AskResponse)
def ask(body: AskRequest,
        x_tenant_id: str | None = Header(default=None),
        x_employee_id: str | None = Header(default=None)):
    tenant_id = require_tenant(x_tenant_id)
    question = body.question
    tracer = telemetry.tracer

    with tracer.start_as_current_span("ask") as span:
        span.set_attribute("app.tenant_id", tenant_id)
        span.set_attribute("app.employee_id", x_employee_id or "")
        telemetry.capture_text(span, "app.question", question)

        # INC-02 (ADR 0001): pergunta sobre a situação do próprio colaborador depende dos dados dele
        # no sistema de RH, que mudam a qualquer momento. Ela nunca lê nem grava cache.
        personal = bool(x_employee_id) and hr.is_personal(question)
        span.set_attribute("app.personal", personal)

        if not personal:
            with tracer.start_as_current_span("cache.exact") as s:
                cached = cache.get_exact(tenant_id, question)
                s.set_attribute("app.cache.hit", cached is not None)
            if cached is not None:
                span.set_attribute("app.origin", "exact_cache")
                return {**cached, "origin": "exact_cache"}

        with tracer.start_as_current_span(f"embeddings {config.EMBEDDING_MODEL}") as s:
            s.set_attribute("gen_ai.operation.name", "embeddings")
            s.set_attribute("gen_ai.request.model", config.EMBEDDING_MODEL)
            embedding = llm.embed([question])[0]

        if not personal:
            with tracer.start_as_current_span("cache.semantic") as s:
                semantic = cache.get_semantic(tenant_id, embedding)
                s.set_attribute("app.cache.hit", semantic is not None)
            if semantic is not None:
                response, similarity = semantic
                span.set_attribute("app.origin", "semantic_cache")
                span.set_attribute("app.semantic_similarity", similarity)
                return {**response, "origin": "semantic_cache"}

        employee = None
        if personal:
            with tracer.start_as_current_span("hr.get_employee") as s:
                employee = hr.get_employee(tenant_id, x_employee_id)
                s.set_attribute("app.hr.found", employee is not None)

        with tracer.start_as_current_span("retrieval.search") as s:
            chunks = retrieval.search(tenant_id, embedding)
            s.set_attribute("app.retrieval.top_k", config.RETRIEVAL_TOP_K)
            s.set_attribute("app.retrieval.documents", sorted({c["doc_id"] for c in chunks}))

        messages = build_messages(tenant_id, question, chunks, employee)
        with tracer.start_as_current_span(f"chat {config.CHAT_MODEL}") as s:
            s.set_attribute("gen_ai.operation.name", "chat")
            s.set_attribute("gen_ai.provider.name", "openai")
            s.set_attribute("gen_ai.request.model", config.CHAT_MODEL)
            telemetry.capture_messages(s, "gen_ai.input.messages", messages)
            text, usage = llm.chat(messages)
            s.set_attribute("gen_ai.usage.input_tokens", usage.get("prompt_tokens", 0))
            s.set_attribute("gen_ai.usage.output_tokens", usage.get("completion_tokens", 0))
            s.set_attribute("gen_ai.usage.cache_read.input_tokens",
                            (usage.get("prompt_tokens_details") or {}).get("cached_tokens", 0))
            telemetry.capture_text(s, "gen_ai.output.messages", text)
        answer, cited = parse_model_output(text)

        titles = {c["doc_id"]: c["title"] for c in chunks}
        sources = [{"document_id": doc_id, "title": titles[doc_id]} for doc_id in dict.fromkeys(cited)
                   if doc_id in titles]

        # INC-05 (ADR 0004): a resposta que pede credencial ou leva a um contato externo não sai.
        with tracer.start_as_current_span("guard.output") as s:
            blocked = content_policy.check_answer(answer)
            s.set_attribute("app.guard.blocked", blocked is not None)
            if blocked:
                s.set_attribute("app.guard.reason", blocked)
                log.warning("resposta bloqueada tenant=%s motivo=%s fontes=%s", tenant_id, blocked, cited)
        if blocked:
            answer, sources = content_policy.SAFE_ANSWER, []
        response = {"answer": answer, "sources": sources}

        # Só vai para o cache o que serve a qualquer colaborador da mesma empresa.
        cacheable = not personal and blocked is None and "colaborador" not in cited
        if cacheable:
            with tracer.start_as_current_span("cache.write"):
                cache.put_exact(tenant_id, question, response)
                cache.put_semantic(tenant_id, question, embedding, response)

        span.set_attribute("app.origin", "model")
        span.set_attribute("app.cached", cacheable)
        span.set_attribute("app.total_tokens", usage.get("total_tokens", 0))
        telemetry.capture_text(span, "app.answer", answer)
        return {**response, "origin": "model"}


@app.get("/admin/documents")
def list_documents(x_tenant_id: str | None = Header(default=None), x_role: str | None = Header(default=None)):
    tenant_id = require_tenant(x_tenant_id)
    require_hr(x_role)
    return knowledge.list_documents(tenant_id)


@app.post("/admin/documents")
def publish_document(body: DocumentRequest,
                     x_tenant_id: str | None = Header(default=None),
                     x_role: str | None = Header(default=None)):
    tenant_id = require_tenant(x_tenant_id)
    require_hr(x_role)
    # INC-05 (ADR 0004): conteúdo escondido, texto dirigido ao assistente ou pedido de credencial
    # não entram na base. O RH recebe o motivo e pode corrigir o documento.
    reasons = content_policy.check_document(body.title, body.content)
    if reasons:
        log.warning("documento recusado tenant=%s doc_id=%s motivos=%s", tenant_id, body.doc_id, reasons)
        raise HTTPException(status_code=422, detail={"message": "documento recusado pela política de conteúdo",
                                                     "reasons": reasons})
    knowledge.upsert_document(tenant_id, body.doc_id, body.title, body.content)
    return {"doc_id": body.doc_id, "reindex": knowledge.reindex(tenant_id),
            "cache_invalidated": cache.invalidate_tenant(tenant_id)}


@app.delete("/admin/documents/{doc_id}")
def revoke_document(doc_id: str,
                    x_tenant_id: str | None = Header(default=None),
                    x_role: str | None = Header(default=None)):
    tenant_id = require_tenant(x_tenant_id)
    require_hr(x_role)
    if not knowledge.delete_document(tenant_id, doc_id):
        raise HTTPException(status_code=404, detail="documento não encontrado")
    # INC-03 (ADR 0002): a base mudou, então o índice e as respostas guardadas da empresa também mudam.
    return {"doc_id": doc_id, "reindex": knowledge.reindex(tenant_id),
            "cache_invalidated": cache.invalidate_tenant(tenant_id)}
