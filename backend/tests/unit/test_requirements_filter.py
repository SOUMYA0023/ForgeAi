from pathlib import Path

from app.factory.requirements import RequirementsDraft, filter_draft

ROOT = Path(__file__).resolve().parents[3]


async def test_copied_and_unrequested_capabilities_are_removed():
    """Regression: a 3B model copied the few-shot 'calculate the total cost of several services', which then justified a calculator for a policy agent."""
    brief = (ROOT / "backend/tests/fixtures/unseen/brief.md").read_text()
    d = RequirementsDraft(agent_name="Desk", purpose="answer staff questions", capabilities=["calculate the total cost of several services", "look up a part by code"], live_data_needs=["weather for my trip"])
    out, removed = await filter_draft(d, brief)
    assert out.capabilities == [] and out.live_data_needs == []
    assert any("few-shot" in r["reason"] for r in removed)


async def test_requested_capabilities_survive():
    brief = (ROOT / "data/demos/procurement/brief.md").read_text()
    caps = ["look up parts by part number", "calculate order totals for a given quantity", "estimate expected delivery date from lead time"]
    out, _ = await filter_draft(RequirementsDraft(agent_name="Parts", purpose="order parts", capabilities=caps), brief)
    assert out.capabilities == caps
