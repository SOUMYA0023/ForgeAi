"""Print the README results table from the committed scorecards (so README numbers always match the artifacts)."""
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
RUNS = [("demo_hr", "Staff policy assistant", "3 policy PDFs"), ("demo_procurement", "Parts ordering assistant", "parts CSV + 2 terms PDFs + rules MD"), ("unseen_it_helpdesk", "IT helpdesk (unseen fixture)", "3 Markdown runbooks")]


def frac(d):
    return f"{d['passed']}/{d['total']}"


rows = ["| Run | Documents | Tools attached | Gaps → refusal | Contradictions | Eval cases | Initial → final | Holdout | Iterations | Readiness |", "|---|---|---|---|---|---|---|---|---|---|"]
for folder, name, docs in RUNS:
    a = ROOT / "artifacts" / folder
    if not (a / "scorecard.json").exists():
        continue
    sc = json.loads((a / "scorecard.json").read_text())
    tools = ", ".join(f"`{t}`" for t in sc["tools"]) or "none"
    gaps = "; ".join(sc["unsupported_topics"]) or "none"
    its = sc["iterations"]
    it_txt = " · ".join(("✓" if i["accepted"] else "↩") for i in its) or "–"
    c = sc["eval_composition"]
    rows.append(
        f"| [{name}](artifacts/{folder}/final_report.md) | {docs} | {tools} | {gaps} | {sc['contradictions_verified']} | {c['total']} ({c['answerable']}/{c['refusal']}/{c['edge']}) | "
        f"{frac(sc['initial'])} → **{frac(sc['final'])}** | {frac(sc['final']['by_split']['holdout'])} | {it_txt} | `{sc['readiness']}` |"
    )
print("\n".join(rows))
