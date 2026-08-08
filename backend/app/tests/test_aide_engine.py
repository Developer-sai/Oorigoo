from app.core.schemas import AIDEGenerateRequest
from app.services import aide_engine


def test_generate_aide_venture():
    req = AIDEGenerateRequest(
        idea_prompt="AI Legal Contract Auditor for Freelancers",
        industry="Legal Tech",
        target_market="Freelancers & Solopreneurs",
    )
    venture = aide_engine.generate_aide_venture(req)
    assert venture.id is not None
    assert "Legal" in venture.title or "Ai" in venture.title or "Contract" in venture.title or "Flow" in venture.title
    assert len(venture.synthetic_validations) == 3
    assert venture.pro_forma.year5_revenue_usd > 0
    assert venture.workforce_team_id is not None

    listed = aide_engine.list_ventures()
    assert any(v.id == venture.id for v in listed)

    fetched = aide_engine.get_venture(venture.id)
    assert fetched is not None
    assert fetched.id == venture.id
