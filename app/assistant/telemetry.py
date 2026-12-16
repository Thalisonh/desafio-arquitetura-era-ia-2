"""Traces da aplicação, exportados por OTLP/HTTP para o OpenTelemetry Collector.

Política (INC-06, docs/adr/0005):
- Em production nenhum conteúdo vai para os traces: nem pergunta, nem mensagens, nem resposta.
- Em development o span da chamada ao modelo leva as mensagens enviadas (com a data e a hora) e a
  resposta, para depurar o prompt. Mesmo assim, CPF e salário são mascarados aqui.
- O Collector (otel/collector.yaml) mascara de novo CPF e salário em todo atributo: é a última
  barreira, caso algum código novo capture o que não devia.
"""

import json
import re

from opentelemetry import trace
from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter
from opentelemetry.sdk.resources import Resource
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import BatchSpanProcessor

from . import config

REDACTED = "[REDACTED]"
CPF = re.compile(r"\b\d{3}\.?\d{3}\.?\d{3}-?\d{2}\b")
SALARY = re.compile(r"(?i)(sal[aá]ri[oa]s?[^0-9\n]{0,40})(?:R\$\s*)?\d{1,3}(?:\.\d{3})*(?:,\d{2})?")


def redact(text: str) -> str:
    text = CPF.sub(REDACTED, text)
    return SALARY.sub(lambda m: m.group(1) + REDACTED, text)


def setup() -> None:
    resource = Resource.create({"service.name": config.OTEL_SERVICE_NAME,
                                "deployment.environment.name": config.APP_ENV})
    provider = TracerProvider(resource=resource)
    exporter = OTLPSpanExporter(endpoint=f"{config.OTEL_EXPORTER_OTLP_ENDPOINT}/v1/traces")
    provider.add_span_processor(BatchSpanProcessor(exporter, schedule_delay_millis=1000))
    trace.set_tracer_provider(provider)


def capture_text(span, key: str, value: str) -> None:
    """Grava um texto do usuário ou do modelo no span, só em development e já mascarado."""
    if config.CAPTURE_CONTENT:
        span.set_attribute(key, redact(value))


def capture_messages(span, key: str, messages: list[dict]) -> None:
    if config.CAPTURE_CONTENT:
        payload = [{"role": m["role"], "parts": [{"type": "text", "content": redact(m["content"])}]}
                   for m in messages]
        span.set_attribute(key, json.dumps(payload, ensure_ascii=False))


tracer = trace.get_tracer("assistant")
