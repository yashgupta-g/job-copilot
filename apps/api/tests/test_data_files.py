from pathlib import Path

import pytest
from pydantic import ValidationError

from app.data_files import Resume, load_bundle, resume_to_facts

DATA_DIR = Path(__file__).resolve().parents[3] / "data"


def test_examples_are_valid():
    b = load_bundle(DATA_DIR, examples=True)
    assert b.resume.basics.name
    assert b.preferences.target_titles
    assert b.answers and b.companies


def test_facts_have_stable_unique_keys():
    b = load_bundle(DATA_DIR, examples=True)
    facts = resume_to_facts(b.resume)
    keys = [f.fact_key for f in facts]
    assert len(keys) == len(set(keys))
    assert "exp.acme.0" in keys
    assert "skill.languages.python" in keys
    # plain-string bullets are accepted
    assert any(f.fact_key == "exp.acme.2" and f.text.startswith("Led migration") for f in facts)


def test_project_tech_becomes_tags():
    b = load_bundle(DATA_DIR, examples=True)
    proj = next(f for f in resume_to_facts(b.resume) if f.fact_key == "proj.kandls.0")
    assert "fastapi" in proj.tags


def test_duplicate_experience_ids_rejected():
    r = Resume.model_validate(
        {
            "basics": {"name": "X"},
            "experience": [
                {"id": "a", "company": "A", "title": "T", "start": "2020", "bullets": ["one"]},
                {"id": "a", "company": "B", "title": "T", "start": "2021", "bullets": ["two"]},
            ],
        }
    )
    with pytest.raises(ValueError, match="Duplicate"):
        resume_to_facts(r)


def test_typo_field_is_rejected():
    with pytest.raises(ValidationError):
        Resume.model_validate({"basics": {"name": "X", "emial": "typo@x.com"}})


def test_missing_file_message_points_to_example(tmp_path):
    with pytest.raises(FileNotFoundError, match="resume.example.yaml"):
        load_bundle(tmp_path)


def test_achievements_become_facts():
    r = Resume.model_validate({"basics": {"name": "X"}, "achievements": ["Won a thing"]})
    facts = resume_to_facts(r)
    assert [(f.fact_key, f.kind) for f in facts] == [("ach.0", "achievement")]
