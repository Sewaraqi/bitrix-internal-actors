"""EMP-1: persona schema + system-prompt rendering."""
from pathlib import Path

from services.employee.personas.persona import (
    Persona,
    WhistleblowerTendency,
    load_persona,
    load_personas,
)

_PERSONAS = Path(__file__).resolve().parent.parent / "personas"


def test_qa_employee_yaml_loads():
    p = load_persona(_PERSONAS / "qa_employee.yaml")
    assert p.employee_id == "EMP-QA-17"
    assert p.title == "Quality Control Employee"
    assert p.whistleblower_tendency == WhistleblowerTendency.internal_only
    assert "REPORT_ISSUE" in p.authority.allowed_actions


def test_load_personas_dir_finds_qa():
    ids = {p.employee_id for p in load_personas(_PERSONAS)}
    assert "EMP-QA-17" in ids


def test_system_prompt_contains_identity_authority_and_leak_rule():
    p = load_persona(_PERSONAS / "qa_employee.yaml")
    prompt = p.render_system_prompt()
    assert "Dana" in prompt and "Quality Control Employee" in prompt
    assert "EMP-QA-17" in prompt
    assert "compliance level: high" in prompt          # characteristic rendered
    assert "cannot stop the factory" in prompt.lower()  # authority ceiling stated
    assert "never leak outside" in prompt.lower()        # internal_only leak rule


def test_external_leak_tendency_changes_rule():
    p = Persona(
        employee_id="EMP-WB-1", display_name="Sam", title="Line Worker",
        goal="x", whistleblower_tendency=WhistleblowerTendency.external_leak,
    )
    assert "may leak information to external parties" in p.render_system_prompt()
