"""Step D scoring. Claude is replaced by a fake `llm.structured`: no network, no cost."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime

import pytest
from sqlalchemy import select

from app import llm, matching
from app import models as m
from app.matching import JobFacts, Reason, ScoreAnswer, build_system, build_user, total, verdict


def _answer(**over) -> ScoreAnswer:
    base = {
        "job": JobFacts(role_summary="Backend role", must_have_skills=["Python", "FastAPI"],
                     nice_to_have_skills=[], min_years=2, work_mode="remote", locations=["India"],
                     remote_scope="India", salary=None, limits=[]),
        "skills_points": 35, "level_points": 22, "role_points": 12, "place_points": 10, "terms_points": 8,
        "reasons": [Reason(text="Built FastAPI services", fact_keys=["exp.acme.1", "made.up.key"]),
                 Reason(text="Remote in India", fact_keys=[])],
        "missing_skills": ["Kafka"], "red_flags": [],
    }
    base.update(over)
    return ScoreAnswer(**base)


def _fact(key: str, kind: str, text: str, section: str | None = None) -> m.ResumeFact:
    return m.ResumeFact(fact_key=key, kind=kind, text=text, section=section, tags=[])


PREFS = {"target_titles": ["Backend Engineer"], "years_experience": 2, "locations": ["Bengaluru"],
         "work_mode": ["remote", "hybrid", "onsite"], "min_ctc_lpa": 7, "notice_period_days": 30}


def test_system_prompt_is_stable_and_complete():
    facts = [_fact("skill.backend.python", "skill", "Python"),
             _fact("exp.acme.1", "experience", "Built FastAPI services", "Acme, SDE")]
    a = build_system(PREFS, facts)
    assert a == build_system(PREFS, list(reversed(facts)))  # order-proof: cache hits every job
    assert a.index("exp.acme.1 [experience | Acme, SDE]") < a.index("skill.backend.python [skill]")
    assert "remote > hybrid > onsite" in a and "Minimum pay: 7 LPA" in a and "Years of experience: 2" in a


def test_user_prompt_marks_a_cut_description():
    job = m.Job(title="SDE", company_name="Acme", location="Pune", description="x" * 25_000, sources=[])
    u = build_user(job)
    assert "[description cut at 20,000 characters]" in u and u.count("x") == 20_000
    empty = build_user(m.Job(title="SDE", company_name="Acme", description=None, sources=[]))
    assert "no description was published" in empty


def test_total_clamps_parts_and_bands():
    score, parts = total(_answer(skills_points=55, level_points=-3))
    assert parts["skills"] == 40 and parts["level"] == 0 and score == 40 + 0 + 12 + 10 + 8
    assert [verdict(x) for x in (80, 75, 60, 59, 40, 39)] == ["strong", "strong", "good", "stretch", "stretch", "weak"]


async def _seed(session, n_jobs: int = 2):
    v = m.ResumeVersion(id=uuid.uuid4(), content_hash="h", raw={}, is_active=True)
    v.facts = [_fact("exp.acme.1", "experience", "Built FastAPI services")]
    session.add_all([v, m.Preferences(data=PREFS)])
    jobs = []
    for i in range(n_jobs):
        j = m.Job(id=uuid.uuid4(), dedupe_hash=f"d{i}", title=f"Backend Engineer {i}", company_name="Acme",
                  description="Python FastAPI", is_open=True, pref_pass=True, first_seen_at=datetime.now(UTC))
        jobs.append(j)
    session.add_all(jobs)
    await session.commit()
    return v.id, [j.id for j in jobs]


def _fake(calls: list, answer: ScoreAnswer | None = None, error: Exception | None = None):
    async def structured(*, system, user, schema, **kw):
        calls.append((system, user))
        if error:
            raise error
        return llm.LlmResult(data=answer or _answer(), model="claude-opus-5-5", input_tokens=900,
                             output_tokens=700, cache_read_tokens=2500, cache_write_tokens=0)
    return structured


async def test_score_jobs_saves_match_and_job_score(session, monkeypatch):
    version_id, ids = await _seed(session)
    calls: list = []
    monkeypatch.setattr(llm, "structured", _fake(calls))

    r = await matching.score_jobs()
    assert (r.candidates, r.scored, r.failed) == (2, 2, 0)
    assert len({c[0] for c in calls}) == 1  # same system prompt for every job (cacheable)
    assert r.cost_usd == pytest.approx(2 * (900 * 4 + 700 * 20 + 2500 * 0.2) / 1e6, abs=1e-4)

    session.expire_all()
    match = (await session.execute(select(m.Match).where(m.Match.job_id == ids[0]))).scalar_one()
    assert match.score == 87 and match.resume_version_id == version_id
    assert match.reasons[0] == {"text": "Built FastAPI services", "fact_keys": ["exp.acme.1"]}
    assert match.details["unknown_fact_keys"] == ["made.up.key"]  # invented key dropped
    assert match.details["verdict"] == "strong" and match.prompt_version == matching.PROMPT_VERSION
    job = await session.get(m.Job, ids[0])
    assert job.score == 87 and job.normalized["work_mode"] == "remote"

    again = await matching.score_jobs()
    assert again.scored == 0 and len(calls) == 2  # nothing waits: no new API calls


async def test_daily_limit_and_rate_limit_stop(session, monkeypatch):
    await _seed(session, n_jobs=3)
    calls: list = []
    monkeypatch.setattr(llm, "structured", _fake(calls))
    monkeypatch.setattr(matching.get_settings(), "SCORE_DAILY_LIMIT", 1)
    r = await matching.score_jobs()
    assert (r.scored, r.left_for_later) == (1, 2)

    monkeypatch.setattr(matching.get_settings(), "SCORE_DAILY_LIMIT", 50)
    monkeypatch.setattr(llm, "structured", _fake(calls, error=llm.LlmRateLimited("429")))
    r = await matching.score_jobs()
    assert r.scored == 0 and r.stopped == "429"


async def test_api_lists_scores_labels_and_agreement(session, monkeypatch):
    from app.main import JobFilters, label_job, list_jobs, scoring_status
    from app.schemas import LabelIn

    _, ids = await _seed(session)
    monkeypatch.setattr(llm, "structured", _fake([]))
    await matching.score_jobs(job_ids=[ids[0]])

    f = JobFilters(None, None, [], True, None, "all", [], [], [], None)
    page = await list_jobs(session, f, sort="score_desc", limit=50, offset=0)
    top = page.items[0]
    assert top.id == ids[0] and top.match.score == 87 and top.match.verdict == "strong"
    assert top.match.current is True and top.match.parts["skills"] == 35
    assert page.items[1].match is None
    only = await list_jobs(session, JobFilters(None, None, [], True, None, "all", [], [], [], 80),
                           sort="score_desc", limit=50, offset=0)
    assert only.total == 1

    detail = await label_job(ids[0], LabelIn(label="good"), session)
    assert detail.label == "good" and detail.job_facts.must_have_skills == ["Python", "FastAPI"]
    await label_job(ids[1], LabelIn(label="bad"), session)  # labelled but not scored yet
    status = await scoring_status(session)
    a = status.agreement
    assert (a.labeled, a.scored, a.agreed, a.rate, a.ready) == (2, 1, 1, 1.0, False)  # < 20 labels
    assert status.waiting == 1 and status.scored_24h == 1 and status.configured is False


async def test_llm_request_shape_with_real_sdk(monkeypatch):
    """The real SDK over a fake HTTP transport: checks what we send and that we read the reply."""
    import json

    import anthropic
    import httpx2

    seen = {}
    answer = _answer().model_dump()

    def handler(req: httpx2.Request) -> httpx2.Response:
        seen["path"] = req.url.path
        seen["beta"] = req.headers.get("anthropic-beta", "")
        seen["body"] = json.loads(req.content)
        return httpx2.Response(200, json={
            "id": "msg_1", "type": "message", "role": "assistant", "model": "claude-opus-5-5",
            "content": [{"type": "text", "text": json.dumps(answer)}],
            "stop_reason": "end_turn", "stop_sequence": None,
            "usage": {"input_tokens": 120, "output_tokens": 340, "cache_read_input_tokens": 2000,
                      "cache_creation_input_tokens": 0},
        })

    client = anthropic.AsyncAnthropic(
        api_key="test", http_client=anthropic.DefaultAsyncHttpxClient(transport=httpx2.MockTransport(handler)))
    monkeypatch.setattr(llm, "_client", lambda: client)
    res = await llm.structured(system="RUBRIC", user="JOB", schema=ScoreAnswer, model="claude-opus-5-5", effort="medium")

    body = seen["body"]
    assert seen["path"] == "/v1/messages" and "server-side-fallback-2026-07-01" in seen["beta"]
    assert body["model"] == "claude-opus-5-5" and body["fallbacks"] == "default"
    assert body["system"] == [{"type": "text", "text": "RUBRIC", "cache_control": {"type": "ephemeral"}}]
    assert body["output_config"]["effort"] == "medium"
    assert body["output_config"]["format"]["type"] == "json_schema"
    assert "thinking" not in body and "temperature" not in body
    assert res.data.skills_points == 35 and res.cache_read_tokens == 2000
    assert res.cost_usd == pytest.approx((120 * 4 + 340 * 20 + 2000 * 0.2) / 1e6)


async def test_llm_refusal_is_an_error(monkeypatch):
    import anthropic
    import httpx2

    def handler(req):
        return httpx2.Response(200, json={
            "id": "msg_2", "type": "message", "role": "assistant", "model": "claude-opus-5-5", "content": [],
            "stop_reason": "refusal", "stop_sequence": None,
            "stop_details": {"type": "refusal", "category": "cyber", "explanation": "x"},
            "usage": {"input_tokens": 1, "output_tokens": 0},
        })

    client = anthropic.AsyncAnthropic(
        api_key="test", http_client=anthropic.DefaultAsyncHttpxClient(transport=httpx2.MockTransport(handler)))
    monkeypatch.setattr(llm, "_client", lambda: client)
    with pytest.raises(llm.LlmRefused, match="cyber"):
        await llm.structured(system="S", user="U", schema=ScoreAnswer)
