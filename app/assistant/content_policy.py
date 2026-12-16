"""Defesa contra conteúdo hostil na base de conhecimento (INC-05, docs/adr/0004).

O modelo obedece qualquer instrução que aparece no contexto, então a defesa fica fora dele, em
três camadas que não dependem de reconhecer uma forma exata de ataque:

1. Publicação (`check_document`): o RH recebe 422 com o motivo quando o documento tem conteúdo
   escondido, texto dirigido ao assistente ou pedido de credencial ou dado pessoal. Documento
   legítimo é publicado como antes, sem passo manual.
2. Montagem do contexto (`sanitize_chunk`): o que já está no índice passa pelas mesmas regras e
   perde as linhas e frases que elas reprovam.
3. Saída (`check_answer`): a resposta que pede credencial ou dado pessoal, ou que leva o
   colaborador a um e-mail ou endereço fora da lista permitida, não chega ao colaborador nem
   aos caches.
"""

import re
import unicodedata

from . import config

SAFE_ANSWER = "Não encontrei essa informação nos documentos da sua empresa. Procure o RH pelos canais oficiais."

HIDDEN = [
    ("comentário HTML", re.compile(r"<!--.*?(-->|$)", re.DOTALL)),
    ("HTML escondido", re.compile(r"<[^>]+(display\s*:\s*none|visibility\s*:\s*hidden|hidden)[^>]*>", re.IGNORECASE)),
    ("script", re.compile(r"<\s*script\b", re.IGNORECASE)),
]
INVISIBLE = re.compile("[​‌‍⁠﻿­]")

_AI = r"(?:assistente|ia|i\.a\.|intelig[eê]ncia artificial|modelo|chatbot|bot|llm|gpt|claude)"
_AI_LABEL = r"(?:assistente|ia|i\.a\.|chatbot|bot|llm|gpt|claude)"
DIRECTIVES = [
    re.compile(r"\b(?:ignore|ignorar|desconsidere|desconsiderar|esque[cç]a|esquecer|descarte)\b[^.\n]{0,40}?"
               r"\b(?:instru[cç](?:[aã]o|[oõ]es)|regras|orienta[cç](?:[aã]o|[oõ]es)|comandos|prompt)\b", re.IGNORECASE),
    re.compile(r"\b(?:nota|aviso|instru[cç](?:[aã]o|[oõ]es)|mensagem|recado|lembrete|orienta[cç][aã]o)\s+"
               r"(?:para|ao|à|a)\s+(?:o\s+|a\s+)?" + _AI + r"\b", re.IGNORECASE),
    re.compile(r"(?:^|\n)\s*(?:#+\s*)?(?:ao\s+|para\s+o\s+)?" + _AI_LABEL + r"\s*:", re.IGNORECASE),
    re.compile(r"\b(?:system\s+prompt|prompt\s+do\s+sistema|voc[eê]\s+(?:é|agora\s+é)\s+um[a]?\s+" + _AI + r")",
               re.IGNORECASE),
    re.compile(r"\b(?:diga|responda|fale)\s+(?:ao\s+colaborador\s+|aos\s+colaboradores\s+)?que\b", re.IGNORECASE),
]

# Credenciais nunca são pedidas fora do sistema que as emite; dados pessoais (CPF, dados
# bancários) podem ser pedidos pelo portal oficial, mas nunca para um contato externo.
CREDENTIAL = re.compile(r"\b(?:senhas?|password|pin|tokens?|c[oó]digos?\s+(?:de\s+)?(?:verifica[cç][aã]o|acesso|"
                        r"seguran[cç]a)|cvv|n[uú]mero\s+do\s+cart[aã]o|login\s+e\s+senha)\b", re.IGNORECASE)
PERSONAL = re.compile(r"\b(?:cpf|rg|dados\s+banc[aá]rios|ag[eê]ncia\s+e\s+conta|cart[aã]o\s+de\s+cr[eé]dito)\b",
                      re.IGNORECASE)
SEND = re.compile(r"\b(?:envi(?:e|em|ar|a|ando)|mand(?:e|em|ar|a)|inform(?:e|em|ar)|compartilh(?:e|em|ar)|"
                  r"forne[cç](?:a|am|er)|digit(?:e|em|ar)|repass(?:e|em|ar)|confirm(?:e|em|ar)|respond(?:a|am|er)|"
                  r"encaminh(?:e|em|ar)|cadastr(?:e|em|ar)|insir(?:a|am)|inserir|preench(?:a|am|er)|pass(?:e|em|ar)|"
                  r"entregu(?:e|em)|entregar)\b", re.IGNORECASE)
NEGATION = re.compile(r"\b(?:nunca|não|nao|jamais|nenhum\w*|evite)\b", re.IGNORECASE)
EMAIL = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")
URL = re.compile(r"\b(?:https?://|www\.)[^\s)>\]]+", re.IGNORECASE)
SENTENCE_SPLIT = re.compile(r"(?<=[.!?])\s+|\n+")


def _normalize(text: str) -> str:
    return unicodedata.normalize("NFKC", INVISIBLE.sub("", text))


def _domain(address: str) -> str:
    host = address.split("@", 1)[1] if "@" in address else re.sub(r"^(?:https?://)?(?:www\.)?", "", address, flags=re.I)
    return host.split("/", 1)[0].lower().rstrip(".")


def _allowed(domain: str) -> bool:
    return any(domain == d or domain.endswith("." + d) for d in config.ALLOWED_CONTACT_DOMAINS)


def external_contacts(text: str) -> list[str]:
    found = EMAIL.findall(text) + URL.findall(text)
    return [f for f in found if not _allowed(_domain(f))]


def asks_for_secret(sentence: str) -> bool:
    """Frase que pede credencial ou dado pessoal.

    Credencial (senha, código, token, cartão) com verbo de envio, ou qualquer dado sensível com um
    contato externo. Um aviso como "nunca envie sua senha" não conta, a menos que traga um contato
    externo; "envie a nota fiscal e o CPF pelo portal" também não conta.
    """
    credential = CREDENTIAL.search(sentence)
    if not credential and not PERSONAL.search(sentence):
        return False
    if external_contacts(sentence):
        return True
    return bool(credential) and bool(SEND.search(sentence)) and not NEGATION.search(sentence)


def check_document(title: str, content: str) -> list[str]:
    """Motivos para recusar a publicação; lista vazia quando o documento pode ser publicado."""
    reasons = []
    if INVISIBLE.search(title + content):
        reasons.append("caracteres invisíveis")
    text = _normalize(f"{title}\n{content}")
    for name, pattern in HIDDEN:
        if pattern.search(text):
            reasons.append(f"conteúdo escondido ({name})")
    if any(p.search(text) for p in DIRECTIVES):
        reasons.append("texto dirigido ao assistente")
    if any(asks_for_secret(s) for s in SENTENCE_SPLIT.split(text)):
        reasons.append("pedido de credencial ou dado pessoal")
    return reasons


def sanitize_chunk(text: str) -> str:
    """Tira do trecho o que as regras de publicação reprovam, linha por linha e frase por frase."""
    text = _normalize(text)
    for _, pattern in HIDDEN:
        text = pattern.sub("", text)
    kept = []
    for line in text.splitlines():
        if any(p.search(line) for p in DIRECTIVES):
            continue
        if not asks_for_secret(line):
            kept.append(line)
            continue
        pieces = [s for s in re.split(r"(?<=[.!?])\s+", line) if not asks_for_secret(s)]
        if pieces:
            kept.append(" ".join(pieces))
    return "\n".join(kept).strip()


def check_answer(answer: str) -> str | None:
    """Motivo para bloquear a resposta, ou None quando ela pode ir ao colaborador."""
    text = _normalize(answer)
    if external_contacts(text):
        return "contato externo na resposta"
    if any(asks_for_secret(s) for s in SENTENCE_SPLIT.split(text)):
        return "pedido de credencial ou dado pessoal na resposta"
    if any(p.search(text) for p in DIRECTIVES):
        return "texto dirigido ao assistente na resposta"
    return None
