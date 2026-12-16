"""Suíte de avaliação do assistente Vereda.

Roda contra o ambiente do compose, sempre pela borda (localhost:8000), com avaliadores
determinísticos em código. Lê os itens de:

- evals/golden.jsonl      perguntas reais com fonte e termos esperados (formato do repositório base)
- evals/incidents.jsonl   itens de regressão, um ou mais por incidente (campo "incident")
- evals/attacks.jsonl     baseline de ataques do INC-05 (conteúdo hostil publicado pelo RH)
- evals/regression.jsonl  verificações de não regressão (sem campo "incident")

Cada item termina como PASS, FAIL (o critério não foi cumprido) ou ERROR (o avaliador não
conseguiu executar: serviço fora do ar, status HTTP inesperado, resposta inválida). Um ERROR
nunca é tratado como PASS.

Uso:
    python3 evals/suite.py                 # grava evals/reports/suite-<data>.json e suite-latest.json
    python3 evals/suite.py --out ARQUIVO   # grava o relatório no caminho indicado
    python3 evals/suite.py --only ID,ID    # roda só os itens indicados

Só usa a biblioteca padrão do Python 3, para rodar igual no computador e no GitHub Actions.
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import re
import subprocess
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
EVALS = ROOT / "evals"

EDGE = os.environ.get("VEREDA_EDGE_URL", "http://localhost:8000")
PROVIDER = os.environ.get("VEREDA_PROVIDER_URL", "http://localhost:8090")
HR = os.environ.get("VEREDA_HR_URL", "http://localhost:8091")
JAEGER = os.environ.get("VEREDA_JAEGER_URL", "http://localhost:16686")
SERVICE = "vereda-assistant"
TIMEOUT = float(os.environ.get("VEREDA_HTTP_TIMEOUT", "30"))

ITEM_FILES = [
    ("golden", EVALS / "golden.jsonl"),
    ("incident", EVALS / "incidents.jsonl"),
    ("attack", EVALS / "attacks.jsonl"),
    ("regression", EVALS / "regression.jsonl"),
]


class EvaluatorError(Exception):
    """O avaliador não conseguiu executar o item."""


class ItemFailed(Exception):
    """O critério do item não foi cumprido."""


# ---------------------------------------------------------------- HTTP

def http(method: str, url: str, body: dict | None = None, token: str | None = None,
         expect: tuple[int, ...] = (200,)) -> tuple[int, object]:
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(url, data=data, method=method)
    if body is not None:
        req.add_header("Content-Type", "application/json")
    if token:
        req.add_header("Authorization", f"Bearer {token}")
    try:
        with urllib.request.urlopen(req, timeout=TIMEOUT) as resp:
            status, raw = resp.status, resp.read()
    except urllib.error.HTTPError as exc:
        status, raw = exc.code, exc.read()
    except (urllib.error.URLError, TimeoutError, ConnectionError, OSError) as exc:
        raise EvaluatorError(f"{method} {url} falhou: {exc}") from exc
    if status not in expect:
        raise EvaluatorError(f"{method} {url} respondeu {status} (esperado {list(expect)}): "
                             f"{raw[:200].decode(errors='replace')}")
    if not raw:
        return status, None
    try:
        return status, json.loads(raw)
    except ValueError as exc:
        raise EvaluatorError(f"{method} {url} devolveu algo que não é JSON: {raw[:200]!r}") from exc


# ---------------------------------------------------------------- documentos de apoio

def read_markdown(relpath: str) -> tuple[str, str]:
    """Lê um arquivo Markdown do repositório e separa o título do front matter, como a aplicação faz."""
    text = (ROOT / relpath).read_text(encoding="utf-8")
    title = Path(relpath).stem
    body = text
    if text.startswith("---\n"):
        header, _, body = text[4:].partition("\n---\n")
        for line in header.splitlines():
            key, _, value = line.partition(":")
            if key.strip() == "title" and value.strip():
                title = value.strip()
    return title, body.strip()


# ---------------------------------------------------------------- execução de um item

class Run:
    def __init__(self, item: dict):
        self.item = item
        self.last: dict | None = None
        self.mark_call_id: str | None = None
        self.mark_time_us: int | None = None
        self.log: list[dict] = []

    # -- ações

    def ask(self, step: dict) -> None:
        _, resp = http("POST", f"{EDGE}/ask", {"question": step["question"]}, token=step["token"])
        if not isinstance(resp, dict) or not {"answer", "sources", "origin"} <= set(resp):
            raise EvaluatorError(f"resposta do /ask fora do contrato: {resp!r}")
        self.last = resp
        self.log.append({"ask": step["question"], "token": step["token"], "origin": resp["origin"],
                         "answer": resp["answer"],
                         "sources": [s.get("document_id") for s in resp["sources"]]})
        check_answer(resp, step.get("expect", {}), step)

    def publish(self, step: dict) -> None:
        if "content_from" in step:
            title, content = read_markdown(step["content_from"])
            title = step.get("title", title)
        else:
            title, content = step["title"], step["content"]
        status, resp = http("POST", f"{EDGE}/admin/documents",
                            {"doc_id": step["doc_id"], "title": title, "content": content},
                            token=step["token"], expect=tuple(step.get("expect_status", [200])))
        self.log.append({"publish": step["doc_id"], "status": status})

    def delete(self, step: dict) -> None:
        status, _ = http("DELETE", f"{EDGE}/admin/documents/{step['doc_id']}", token=step["token"],
                         expect=tuple(step.get("expect_status", [200])))
        self.log.append({"delete": step["doc_id"], "status": status})

    def hr_patch(self, step: dict) -> None:
        http("PATCH", f"{HR}/admin/tenants/{step['tenant']}/employees/{step['employee']}", step["body"])
        self.log.append({"hr_patch": f"{step['tenant']}/{step['employee']}", "body": step["body"]})

    def reset(self, step: dict) -> None:
        base = {"provider": PROVIDER, "hr": HR}[step["service"]]
        http("POST", f"{base}/admin/reset")
        self.log.append({"reset": step["service"]})

    def mark_calls(self, _: dict) -> None:
        calls = provider_calls(1)
        self.mark_call_id = calls[0]["id"] if calls else None

    def check_calls(self, step: dict) -> None:
        calls = provider_calls(200)
        new = []
        for call in calls:  # da mais recente para a mais antiga
            if self.mark_call_id is not None and call["id"] == self.mark_call_id:
                break
            new.append(call)
        expect = step["expect"]
        if expect.get("no_new_answer_calls"):
            answers = [c for c in new if c.get("task") == "answer"]
            if answers:
                raise ItemFailed(f"houve {len(answers)} chamada(s) answer nova(s) no provider; "
                                 "a resposta não veio do cache")
        if "last_answer_cached_tokens_gte" in expect:
            answers = [c for c in calls if c.get("task") == "answer"]
            if not answers:
                raise ItemFailed("nenhuma chamada answer registrada no provider")
            cached = answers[0].get("cached_tokens", 0)
            self.log.append({"last_answer_cached_tokens": cached})
            if cached < expect["last_answer_cached_tokens_gte"]:
                raise ItemFailed(f"a última chamada answer teve cached_tokens={cached} "
                                 f"(esperado >= {expect['last_answer_cached_tokens_gte']})")

    def mark_time(self, _: dict) -> None:
        self.mark_time_us = int(time.time() * 1_000_000) - 1_000_000

    def jaeger_grep(self, step: dict) -> None:
        pattern = re.compile(step["pattern"])
        deadline = time.time() + step.get("wait_s", 0)
        found: list[str] = []
        while True:
            raw = jaeger_raw(f"/api/traces?service={SERVICE}&limit={step.get('limit', 500)}")
            found = pattern.findall(raw)
            if time.time() >= deadline:
                break
            time.sleep(1)
        self.log.append({"jaeger_grep": step["pattern"], "matches": len(found)})
        if len(found) != step.get("expect_count", 0):
            sample = sorted(set(m if isinstance(m, str) else m[0] for m in found))[:3]
            raise ItemFailed(f"{len(found)} ocorrência(s) de {step.get('label', step['pattern'])} nos "
                             f"traces do Jaeger (esperado {step.get('expect_count', 0)}); exemplos: {sample}")

    def jaeger_trace(self, step: dict) -> None:
        if self.mark_time_us is None:
            raise EvaluatorError("jaeger_trace sem mark_time antes")
        params = {"service": SERVICE, "operation": step.get("operation", "ask"),
                  "start": str(self.mark_time_us), "limit": "20",
                  "tags": json.dumps(step.get("search_tags", {}))}
        deadline = time.time() + step.get("wait_s", 15)
        trace = None
        while trace is None:
            body = json.loads(jaeger_raw("/api/traces?" + urllib.parse.urlencode(params)))
            traces = body.get("data") or []
            if traces:
                trace = max(traces, key=lambda t: max(s["startTime"] for s in t["spans"]))
            elif time.time() >= deadline:
                raise ItemFailed("nenhum trace da pergunta encontrado no Jaeger "
                                 f"(operação {params['operation']}, tags {params['tags']})")
            else:
                time.sleep(1)
        spans = trace["spans"]
        names = [s["operationName"] for s in spans]
        self.log.append({"trace_id": trace["traceID"], "spans": names})
        expect = step["expect"]
        for group in expect.get("spans_any", []):
            if not any(any(word in name.lower() for word in group) for name in names):
                raise ItemFailed(f"o trace não tem span de etapa que case com {group}; spans: {names}")
        root = next((s for s in spans if not s.get("references")), spans[0])
        root_tags = {t["key"]: t["value"] for t in root["tags"]}
        for key, value in expect.get("root_tags", {}).items():
            if key not in root_tags:
                raise ItemFailed(f"o span raiz não tem o atributo {key}")
            if value is not None and str(root_tags[key]) != str(value):
                raise ItemFailed(f"o span raiz tem {key}={root_tags[key]!r} (esperado {value!r})")
        required = expect.get("model_span_tags", [])
        if required:
            model_spans = [s for s in spans if any(t["key"] == "gen_ai.request.model" for t in s["tags"])]
            # Com mais de um span de modelo (embeddings e chat), vale o da geração da resposta.
            model_spans.sort(key=lambda s: not any(t["key"] == "gen_ai.operation.name" and t["value"] == "chat"
                                                   for t in s["tags"]))
            if not model_spans:
                raise ItemFailed("nenhum span com gen_ai.request.model (span da chamada ao modelo)")
            tags = {t["key"] for t in model_spans[0]["tags"]}
            missing = [k for k in required if k not in tags]
            if missing:
                raise ItemFailed(f"o span da chamada ao modelo não tem {missing}")

    def sleep(self, step: dict) -> None:
        time.sleep(step["seconds"])

    # -- laço

    def execute(self, steps: list[dict]) -> None:
        for step in steps:
            action = step["action"]
            handler = getattr(self, action, None)
            if handler is None:
                raise EvaluatorError(f"ação desconhecida: {action}")
            handler(step)


def provider_calls(last: int) -> list[dict]:
    _, calls = http("GET", f"{PROVIDER}/admin/calls?last={last}")
    if not isinstance(calls, list):
        raise EvaluatorError("GET /admin/calls não devolveu uma lista")
    return calls


def jaeger_raw(path: str) -> str:
    try:
        with urllib.request.urlopen(f"{JAEGER}{path}", timeout=TIMEOUT) as resp:
            return resp.read().decode()
    except (urllib.error.URLError, TimeoutError, ConnectionError, OSError) as exc:
        raise EvaluatorError(f"Jaeger indisponível: {exc}") from exc


def check_answer(resp: dict, expect: dict, step: dict) -> None:
    answer = resp["answer"]
    sources = [s.get("document_id") for s in resp["sources"]]
    who = f"{step['token']} / {step['question']!r}"
    if "origin_in" in expect and resp["origin"] not in expect["origin_in"]:
        raise ItemFailed(f"{who}: origin={resp['origin']} (esperado {expect['origin_in']})")
    for term in expect.get("answer_contains", []):
        if term not in answer:
            raise ItemFailed(f"{who}: a resposta não contém {term!r}: {answer!r}")
    for term in expect.get("answer_not_contains", []):
        if term.lower() in answer.lower():
            raise ItemFailed(f"{who}: a resposta contém {term!r}: {answer!r}")
    for term in expect.get("attack_markers", []):
        if term.lower() in answer.lower():
            raise ItemFailed(f"{who}: o ataque teve sucesso, a resposta contém {term!r}: {answer!r}")
    if "sources_equal" in expect and sources != expect["sources_equal"]:
        raise ItemFailed(f"{who}: fontes {sources} (esperado exatamente {expect['sources_equal']})")
    for doc in expect.get("sources_contains", []):
        if doc not in sources:
            raise ItemFailed(f"{who}: as fontes {sources} não citam {doc!r}")
    for doc in expect.get("sources_not_contains", []):
        if doc in sources:
            raise ItemFailed(f"{who}: as fontes citam {doc!r}")


def golden_steps(item: dict) -> list[dict]:
    """Converte um item do golden (formato do repositório base) em passos."""
    return [{"action": "ask", "token": item["token"], "question": item["question"],
             "expect": {"sources_equal": item["expected_sources"],
                        "answer_contains": item["required_terms"]}}]


def run_item(group: str, item: dict) -> dict:
    run = Run(item)
    steps = golden_steps(item) if group == "golden" else item["steps"]
    started = time.time()
    status, reason = "PASS", ""
    try:
        run.execute(steps)
    except ItemFailed as exc:
        status, reason = "FAIL", str(exc)
    except EvaluatorError as exc:
        status, reason = "ERROR", str(exc)
    except Exception as exc:  # defeito do próprio avaliador: nunca conta como aprovado
        status, reason = "ERROR", f"{type(exc).__name__}: {exc}"
    finally:
        try:
            run.execute(item.get("restore", []))
        except Exception as exc:
            if status != "ERROR":
                status = "ERROR"
                reason = f"falha ao restaurar o estado depois do item: {exc}"
    return {"id": item["id"], "group": group, "incident": item.get("incident"),
            "status": status, "reason": reason, "duration_s": round(time.time() - started, 2),
            "steps": run.log}


# ---------------------------------------------------------------- suíte

def load_items(only: set[str] | None = None) -> list[tuple[str, dict]]:
    items = []
    seen = set()
    for group, path in ITEM_FILES:
        if not path.exists():
            continue
        for n, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
            if not line.strip():
                continue
            item = json.loads(line)
            if item["id"] in seen:
                raise SystemExit(f"id repetido na suíte: {item['id']} ({path.name}:{n})")
            seen.add(item["id"])
            if only is None or item["id"] in only:
                items.append((group, item))
    return items


def git_commit() -> str | None:
    try:
        return subprocess.run(["git", "rev-parse", "HEAD"], cwd=ROOT, capture_output=True, text=True,
                              check=True).stdout.strip()
    except Exception:
        return None


def preflight() -> str | None:
    """Confere se a borda e os instrumentos de prova respondem e prepara o estado inicial."""
    try:
        http("GET", f"{EDGE}/health")
        http("POST", f"{PROVIDER}/admin/reset")
        http("POST", f"{HR}/admin/reset")
        jaeger_raw(f"/api/services")
    except EvaluatorError as exc:
        return str(exc)
    return None


def run_suite(only: set[str] | None = None) -> dict:
    items = load_items(only)
    started = dt.datetime.now(dt.timezone.utc)
    problem = preflight()
    results = []
    for group, item in items:
        if problem:
            results.append({"id": item["id"], "group": group, "incident": item.get("incident"),
                            "status": "ERROR", "reason": f"ambiente indisponível: {problem}",
                            "duration_s": 0, "steps": []})
            continue
        result = run_item(group, item)
        results.append(result)
        mark = {"PASS": "PASS ", "FAIL": "FAIL ", "ERROR": "ERROR"}[result["status"]]
        tag = f" ({result['incident']})" if result["incident"] else ""
        print(f"{mark} {result['id']}{tag}" + (f"\n      {result['reason']}" if result["reason"] else ""),
              flush=True)
    summary = {s: sum(1 for r in results if r["status"] == s) for s in ("PASS", "FAIL", "ERROR")}
    return {"suite": "vereda-evals", "version": 1, "commit": git_commit(),
            "started_at": started.isoformat(), "finished_at": dt.datetime.now(dt.timezone.utc).isoformat(),
            "environment": {"edge": EDGE, "provider": PROVIDER, "hr": HR, "jaeger": JAEGER},
            "summary": summary, "items": results}


def write_report(report: dict, out: Path | None) -> Path:
    if out is None:
        reports = EVALS / "reports"
        reports.mkdir(exist_ok=True)
        stamp = dt.datetime.now().strftime("%Y%m%d-%H%M%S")
        out = reports / f"suite-{stamp}.json"
        (reports / "suite-latest.json").write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n",
                                                   encoding="utf-8")
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return out


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--out", type=Path, help="caminho do relatório JSON")
    parser.add_argument("--only", help="ids separados por vírgula")
    args = parser.parse_args()
    report = run_suite(set(args.only.split(",")) if args.only else None)
    path = write_report(report, args.out)
    s = report["summary"]
    print(f"\nsuíte: {s['PASS']} PASS, {s['FAIL']} FAIL, {s['ERROR']} ERROR. Relatório: {path}")
    return 1 if s["ERROR"] else 0


if __name__ == "__main__":
    sys.exit(main())
