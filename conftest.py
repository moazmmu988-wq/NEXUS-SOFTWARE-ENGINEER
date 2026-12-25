import pytest



@pytest.fixture(autouse=True)
def offline_research(monkeypatch):
    """Tests must not depend on the network. Research is exercised with fakes."""
    import nexus.config as config
    original = config.get

    def guarded(section, key, default=None):
        if section == "research" and key == "web_fallback":
            return False
        return original(section, key, default)

    monkeypatch.setattr(config, "get", guarded)
