from app.nodes.research import worker as worker_module


class FakeProvider:
    def search(self, query, max_results=5):
        return [{
            "url": "https://example.com/page",
            "title": "Example result",
            "body": "A short source snippet",
        }]


def test_worker_normalizes_search_results(monkeypatch):
    monkeypatch.setattr(worker_module, "_PROVIDER", FakeProvider())
    result = worker_module.research_worker({
        "current_task": {"area": "demand", "queries": ["sample query"]},
        "max_results_per_query": 3,
    })
    assert len(result["evidence"]) == 1
    item = result["evidence"][0]
    assert item["source"] == "example.com"
    assert item["area"] == "demand"
    assert item["url"] == "https://example.com/page"
    assert result["errors"] == []


def test_worker_collects_provider_errors(monkeypatch):
    class BrokenProvider:
        def search(self, query, max_results=5):
            raise RuntimeError("network down")
    monkeypatch.setattr(worker_module, "_PROVIDER", BrokenProvider())
    result = worker_module.research_worker({
        "current_task": {"area": "problems", "queries": ["sample query"]},
    })
    assert result["evidence"] == []
    assert "network down" in result["errors"][0]
