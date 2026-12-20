"""Evidence-quality filters for the research worker.

S1: social/profile/podcast domains are low-signal noise and must not become
    evidence. Legitimate community sources (e.g. Reddit) and product sites are
    kept.
S4: geo tagging must match the geography as a whole word, not as a substring
    inside a larger word.
"""
import asyncio

from app.nodes.research import worker as worker_module


# --- S1: social noise blocklist -------------------------------------------

def test_noise_domain_flags_social_profiles():
    for domain in (
        "co.linkedin.com", "linkedin.com", "twitter.com", "x.com",
        "instagram.com", "facebook.com", "m.facebook.com", "tiktok.com",
        "api.substack.com", "substack.com",
    ):
        assert worker_module._is_noise_domain(domain) is True, domain


def test_noise_domain_keeps_legitimate_sources():
    for domain in (
        "reddit.com", "slidesgo.com", "canva.com", "gumroad.com",
        "notion.so", "cace.org.ar", "fox.com", "example.com",
    ):
        assert worker_module._is_noise_domain(domain) is False, domain


# --- S4: geo word-boundary -------------------------------------------------

def test_geo_relevant_matches_whole_word():
    assert worker_module._is_geo_relevant("vender plantillas en Argentina", "Argentina") is True
    assert worker_module._is_geo_relevant("sin mencion geografica", "Argentina") is False
    assert worker_module._is_geo_relevant("", "Argentina") is False
    assert worker_module._is_geo_relevant("texto cualquiera", None) is False


def test_geo_relevant_rejects_substring_inside_word():
    # "india" must not tag "Indiana"; only a whole-word mention counts.
    assert worker_module._is_geo_relevant("the Indiana Jones franchise", "india") is False
    assert worker_module._is_geo_relevant("based in India", "india") is True


# --- S1 integrated through the worker's public output ----------------------

def test_worker_excludes_social_noise_from_evidence(monkeypatch):
    class _MixedProvider:
        async def search(self, queries, max_results=5):
            return [
                {"url": "https://co.linkedin.com/in/perfil",
                 "title": "Perfil profesional",
                 "body": ("Emprendedor en Argentina comparte su experiencia vendiendo "
                          "plantillas de Notion y cursos online a otros freelancers.")},
                {"url": "https://slidesgo.com/plantillas-notion",
                 "title": "Plantillas de Notion",
                 "body": ("Pack de plantillas de Notion para freelancers y creadores de "
                          "contenido en Argentina, listo para personalizar y vender.")},
            ]

    monkeypatch.setattr(worker_module, "_PROVIDER", _MixedProvider())
    monkeypatch.setattr(worker_module, "_connector_providers", lambda: ())

    result = asyncio.run(worker_module.research_worker({
        "current_task": {"area": "demand", "queries": ["plantillas notion"]},
        "market": "plantillas de notion",
        "target_segment": "freelancers",
        "geography": "Argentina",
    }))

    urls = [e["url"] for e in result["evidence"]]
    assert "https://co.linkedin.com/in/perfil" not in urls  # social noise filtered
    assert "https://slidesgo.com/plantillas-notion" in urls  # legitimate source kept
