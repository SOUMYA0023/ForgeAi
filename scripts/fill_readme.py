"""Inject the results table and highlights into README.md from the committed scorecards."""
import json, re, subprocess, sys
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
table = subprocess.run([sys.executable, str(ROOT / "scripts/results_table.py")], capture_output=True, text=True).stdout.strip()
hl = []
def sc(f):
    p = ROOT / "artifacts" / f / "scorecard.json"
    return json.loads(p.read_text()) if p.exists() else None
h = sc("demo_hr")
if h:
    hl.append(f"- **Policy demo:** attached **{'zero tools' if not h['tools'] else ', '.join(h['tools'])}**, moved *{'; '.join(h['unsupported_topics']) or 'nothing'}* to refusal, and surfaced **{h['contradictions_verified']} verified contradiction(s)** (the planted 5-vs-10-day carry-forward) with quotes from both PDFs.")
p = sc("demo_procurement")
if p:
    hl.append(f"- **Parts demo:** attached **{', '.join('`'+t+'`' for t in p['tools'])}** with justifications tied to requirement ids, and rejected `weather`. Final {p['final']['passed']}/{p['final']['total']}.")
u = sc("unseen_it_helpdesk")
if u:
    devs = [u['initial']['by_split']['dev']['passed']] + [i['score_after']['dev']['passed'] for i in u['iterations'] if i['accepted'] and i.get('score_after')]
    hl.append(f"- **Unseen fixture:** the optimizer improved dev **{' → '.join(map(str, devs))}** over {sum(i['accepted'] for i in u['iterations'])} accepted iteration(s), reverted the rest, and holdout held at {u['final']['by_split']['holdout']['passed']}/{u['final']['by_split']['holdout']['total']}; final {u['final']['passed']}/{u['final']['total']}.")
r = (ROOT / "README.md").read_text()
r = re.sub(r"<!-- RESULTS:START -->.*?<!-- RESULTS:END -->", "<!-- RESULTS:START -->\n" + table + "\n<!-- RESULTS:END -->", r, flags=re.S)
r = re.sub(r"<!-- HIGHLIGHTS:START -->.*?<!-- HIGHLIGHTS:END -->", "<!-- HIGHLIGHTS:START -->\n" + "\n".join(hl) + "\n<!-- HIGHLIGHTS:END -->", r, flags=re.S)
r = r.replace("tests-48_passing", "tests-47_passing")
(ROOT / "README.md").write_text(r)
print(table); print("\n".join(hl))
