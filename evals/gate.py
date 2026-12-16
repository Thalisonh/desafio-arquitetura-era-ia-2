"""Gate de qualidade pareado com a baseline (docs/adr/0006).

Roda a suíte inteira contra o ambiente no ar e compara cada item com
evals/baselines/v1-baseline.json, gerada na tag v1-baseline com a aplicação recebida.

Um item reprova o gate quando:
- está em ERROR agora: o avaliador não conseguiu executar (serviço fora, resposta inválida);
- é de incidente ou de ataque e não está PASS agora;
- estava PASS na baseline e não está PASS agora;
- é novo (não existe na baseline) e não está PASS agora;
- existe na baseline e sumiu da suíte.

Um item que já falhava na baseline e não é de incidente nem de ataque pode continuar falhando:
é um defeito conhecido, fora do escopo, e aparece na saída como tolerado.

Se a suíte não gerar relatório, o gate reprova: avaliador quebrado nunca conta como aprovado.

Uso:
    python3 evals/gate.py                    # roda a suíte e compara
    python3 evals/gate.py --report ARQUIVO   # compara um relatório já gerado, sem rodar a suíte

Sai com código 0 quando aprovado e 1 quando reprovado.
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
BASELINE = ROOT / "evals" / "baselines" / "v1-baseline.json"
REPORTS = ROOT / "evals" / "reports"


def run_suite() -> tuple[Path, str]:
    REPORTS.mkdir(parents=True, exist_ok=True)
    out = REPORTS / f"gate-{dt.datetime.now().strftime('%Y%m%d-%H%M%S')}.json"
    proc = subprocess.run([sys.executable, str(ROOT / "evals" / "suite.py"), "--out", str(out)],
                          capture_output=True, text=True)
    return out, (proc.stdout + proc.stderr).strip()


def load(path: Path) -> dict:
    with path.open(encoding="utf-8") as f:
        data = json.load(f)
    if not isinstance(data.get("items"), list):
        raise ValueError("relatório sem a lista de itens")
    return data


def tag(item: dict) -> str:
    return item.get("incident") or item.get("group", "-")


def judge(item: dict | None, base: dict | None) -> tuple[bool, str]:
    """(aprovado, motivo) de um item no gate."""
    if item is None:
        return False, "o item existe na baseline e não foi executado agora"
    now = item["status"]
    reason = " ".join((item.get("reason") or "").split())
    if len(reason) > 240:
        reason = reason[:237] + "..."
    if now == "PASS":
        return True, ""
    if now == "ERROR":
        return False, f"o avaliador não conseguiu executar: {reason}"
    if item.get("group") in ("incident", "attack"):
        return False, f"item de {'ataque' if item.get('group') == 'attack' else 'incidente'} falhando: {reason}"
    if base is None:
        return False, f"item novo precisa passar: {reason}"
    if base["status"] == "PASS":
        return False, f"passava na baseline e falha agora: {reason}"
    return True, f"tolerado, já falhava na baseline: {reason}"


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--report", type=Path, help="relatório da suíte já gerado (não roda a suíte)")
    parser.add_argument("--baseline", type=Path, default=BASELINE)
    args = parser.parse_args()

    try:
        baseline = load(args.baseline)
    except (OSError, ValueError) as exc:
        print(f"gate: REPROVADO (baseline ilegível em {args.baseline}: {exc})")
        return 1

    if args.report:
        report_path, suite_output = args.report, ""
    else:
        report_path, suite_output = run_suite()
    try:
        report = load(report_path)
    except (OSError, ValueError) as exc:
        print(suite_output)
        print(f"gate: REPROVADO (o avaliador não gerou relatório: {exc})")
        return 1

    base_items = {i["id"]: i for i in baseline["items"]}
    now_items = {i["id"]: i for i in report["items"]}
    ids = list(now_items) + [i for i in base_items if i not in now_items]

    failed = 0
    for item_id in ids:
        item, base = now_items.get(item_id), base_items.get(item_id)
        ok, reason = judge(item, base)
        failed += not ok
        ref = item or base
        line = (f"{'PASS' if ok else 'FAIL'} {item_id} ({tag(ref)}) "
                f"baseline: {base['status'] if base else 'NOVO'} agora: {item['status'] if item else 'AUSENTE'}")
        if reason:
            line += f" motivo: {reason}"
        print(line)

    print(f"relatório: {report_path}")
    total = len(ids)
    if failed:
        print(f"gate: REPROVADO ({failed} de {total} itens reprovados)")
        return 1
    print(f"gate: APROVADO ({total} itens)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
