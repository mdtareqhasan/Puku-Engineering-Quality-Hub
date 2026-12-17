from pathlib import Path

from peqh.config import Settings
from peqh.evaluation.skill_spec import validate_skill_file, validate_skill_text

FIXTURES = Settings().fixtures_dir / "skills"


def test_good_skill_has_no_violations():
    assert validate_skill_file(FIXTURES / "good-skill" / "SKILL.md") == []


def test_bad_skill_has_violations():
    violations = validate_skill_file(FIXTURES / "bad-skill" / "SKILL.md")
    assert len(violations) >= 3
    assert any("undocumented" in v for v in violations)
    assert any("name" in v for v in violations)
    assert any("description" in v for v in violations)
    assert any("effort" in v for v in violations)


def test_missing_frontmatter():
    violations = validate_skill_text("# just a heading\n")
    assert violations and "frontmatter" in violations[0]


def test_all_allowed_keys_accepted():
    keys = {
        "name": "ok-skill",
        "description": "d",
        "when-to-use": "w",
        "allowed-tools": "Bash",
        "argument-hint": "[x]",
        "arguments": "arg",
        "model": "m",
        "effort": "low",
        "context": "fork",
        "agent": "Explore",
        "disable-model-invocation": False,
        "user-invocable": True,
        "paths": "src/**",
        "version": "1.0.0",
    }
    import yaml

    text = "---\n" + yaml.safe_dump(keys) + "---\nbody\n"
    assert validate_skill_text(text) == []
