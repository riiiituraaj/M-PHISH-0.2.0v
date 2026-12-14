"""Run pinned axe rules against the current controlled browser state."""
import json
from pathlib import Path

AXE = Path(__file__).resolve().parents[1] / "node_modules/axe-core/axe.min.js"
RULES = ["wcag2a", "wcag2aa", "wcag21a", "wcag21aa", "wcag22aa"]


def measure(page, label):
    if not page.evaluate("typeof window.axe === 'object'"):
        page.evaluate(AXE.read_text(encoding="utf-8"))
    return page.evaluate(
        """async ([label,tags]) => {
            await document.fonts.ready;
            const r = await window.axe.run(document, {runOnly:{type:'tag',values:tags}});
            return {label, engine:r.testEngine.version, passes:r.passes.length,
                manual_review:r.incomplete.map(v=>v.id),
                violations:r.violations.map(v=>({id:v.id,impact:v.impact,
                    targets:v.nodes.map(n=>n.target)}))};
        }""",
        [label, RULES],
    )


def record(folder, states):
    payload = {"wcag_tags": RULES, "states": states,
               "scope": "Automated checks of rendered fixtures only. Human review remains required."}
    (folder / "accessibility.json").write_text(json.dumps(payload, indent=2), encoding="utf-8")
    failed = [s for s in states if s["violations"] or not s["passes"]]
    if failed or not states:
        raise AssertionError(f"Accessibility checks incomplete or failed: {failed}")
