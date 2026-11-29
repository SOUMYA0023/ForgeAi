"""Render the SYNTHETIC demo documents from prompts/synthesis/demo_specs.yaml.

    backend/.venv/bin/python scripts/synthesize_demo_docs.py            # facts verbatim (deterministic)
    backend/.venv/bin/python scripts/synthesize_demo_docs.py --llm      # LLM expands prose; every number is verified

PDFs are rendered with reportlab so the PDF ingestion path is exercised. The parts table is generated
deterministically from a fixed seed (about 150 rows). All names, prices and terms are fictional.
"""
import argparse
import asyncio
import csv
import random
import re
import sys
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
SPECS = ROOT / "prompts" / "synthesis" / "demo_specs.yaml"
OUT = ROOT / "data" / "demos"


def numbers(s: str) -> set[str]:
    return set(re.findall(r"\d+(?:[.,]\d+)?", s))


async def expand(document: str, section: str, facts: list[str], use_llm: bool) -> str:
    verbatim = " ".join(facts)
    if not use_llm:
        return verbatim
    from app.llm.structured import generate_text

    want = set().union(*[numbers(f) for f in facts])
    for _ in range(2):
        text = await generate_text("synthesis/expand_section", temperature=0.3, max_tokens=500, document=document, section=section, facts="\n".join(f"- {f}" for f in facts))
        if want <= numbers(text):
            return text.strip()
    print(f"  ! LLM dropped a number in '{section}', using facts verbatim", file=sys.stderr)
    return verbatim


def render_pdf(path: Path, title: str, sections: list[tuple[str, str]]) -> None:
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.styles import getSampleStyleSheet
    from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer

    styles = getSampleStyleSheet()
    doc = SimpleDocTemplate(str(path), pagesize=A4, title=title, author="ForgeAI demo (synthetic)")
    story = [Paragraph(title, styles["Title"]), Paragraph("Synthetic document generated for the ForgeAI demo. Fictional company.", styles["Italic"]), Spacer(1, 12)]
    for heading, body in sections:
        story.append(Paragraph(heading, styles["Heading2"]))
        for para in body.split("\n\n"):
            story.append(Paragraph(para.strip(), styles["BodyText"]))
        story.append(Spacer(1, 6))
    doc.build(story)


def render_md(path: Path, title: str, sections: list[tuple[str, str]]) -> None:
    lines = [f"# {title}", "", "_Synthetic document generated for the ForgeAI demo. Fictional company._", ""]
    for heading, body in sections:
        lines += [f"## {heading}", "", body, ""]
    path.write_text("\n".join(lines))


def parts_table(path: Path, n: int = 150) -> None:
    rng = random.Random(20261129)
    equipment = {
        "Main engine": ["fuel injector", "exhaust valve", "piston ring set", "cylinder liner gasket", "turbocharger bearing", "fuel pump plunger", "starting air valve"],
        "Auxiliary engine": ["fuel injector nozzle", "cooling water pump seal", "connecting rod bearing", "thermostat element", "air filter element"],
        "Purifier": ["bowl seal ring", "vertical shaft bearing", "disc stack", "operating water valve", "gravity disc"],
        "Pump": ["mechanical seal", "impeller", "wear ring", "shaft sleeve", "coupling insert"],
        "Compressor": ["suction valve", "delivery valve", "piston ring kit", "unloader valve", "crankcase oil seal"],
        "Steering gear": ["hydraulic pump seal kit", "rudder actuator seal", "solenoid valve", "pressure relief valve"],
        "Boiler": ["burner nozzle", "ignition electrode", "water level gauge glass", "safety valve spring"],
    }
    makers = {"Main engine": ["Kestrel Diesel"], "Auxiliary engine": ["Kestrel Diesel", "Halden Motoren"], "Purifier": ["Norvik Separators"], "Pump": ["Azur Pumps", "Brennholt"], "Compressor": ["Aerovik"], "Steering gear": ["Helmsund Hydraulics"], "Boiler": ["Thermatek"]}
    vendors = [("Nordic Marine Supply", "Rotterdam", "EUR"), ("Hellas Spares", "Piraeus", "EUR"), ("Pacific Ship Parts", "Singapore", "USD"), ("Gulf Coast Marine", "Houston", "USD")]
    rows = []
    used = set()
    for _ in range(n):
        eq = rng.choice(list(equipment))
        desc = rng.choice(equipment[eq])
        maker = rng.choice(makers[eq])
        vendor, loc, cur = rng.choice(vendors)
        while True:
            pn = f"{''.join(w[0] for w in eq.split()).upper()}-{rng.randint(10000, 99999)}"
            if pn not in used:
                used.add(pn)
                break
        base = {"Main engine": 900, "Auxiliary engine": 350, "Purifier": 420, "Pump": 260, "Compressor": 310, "Steering gear": 780, "Boiler": 190}[eq]
        price = round(base * rng.uniform(0.25, 3.2), 2)
        lead = rng.choice([3, 5, 7, 10, 14, 21, 28, 35, 42, 60])
        moq = rng.choice([1, 1, 1, 2, 4, 5, 10])
        cert = rng.choice(["DNV", "ABS", "LR", "None"]) if eq not in ("Main engine", "Steering gear") else rng.choice(["DNV", "ABS", "LR"])
        rows.append([pn, desc.capitalize(), eq, maker, vendor, f"{price:.2f}", cur, lead, moq, loc, cert])
    with path.open("w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["part_number", "description", "equipment", "maker", "supplier", "unit_price", "currency", "lead_time_days", "min_order_qty", "stock_location", "certification"])
        w.writerows(rows)


async def main(use_llm: bool) -> None:
    specs = yaml.safe_load(SPECS.read_text())
    hr_dir = OUT / "hr" / "docs"
    pr_dir = OUT / "procurement" / "docs"
    hr_dir.mkdir(parents=True, exist_ok=True)
    pr_dir.mkdir(parents=True, exist_ok=True)
    for d in specs["hr"]:
        secs = [(s["heading"], await expand(d["title"], s["heading"], s["facts"], use_llm)) for s in d["sections"]]
        render_pdf(hr_dir / d["file"], d["title"], secs)
        print("wrote", hr_dir / d["file"])
    for d in specs["procurement"]["terms"]:
        secs = [(s["heading"], await expand(d["title"], s["heading"], s["facts"], use_llm)) for s in d["sections"]]
        render_pdf(pr_dir / d["file"], d["title"], secs)
        print("wrote", pr_dir / d["file"])
    r = specs["procurement"]["rules"]
    secs = [(s["heading"], await expand(r["title"], s["heading"], s["facts"], use_llm)) for s in r["sections"]]
    render_md(pr_dir / r["file"], r["title"], secs)
    print("wrote", pr_dir / r["file"])
    parts_table(pr_dir / "spare_parts_list.csv")
    print("wrote", pr_dir / "spare_parts_list.csv")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--llm", action="store_true", help="expand prose with the configured LLM (numbers verified)")
    asyncio.run(main(ap.parse_args().llm))
