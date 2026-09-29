import httpx
import pytest

from app.pipeline.stages.fetcher import FetcherStage


@pytest.mark.parametrize(
    "url",
    [
        "file:///C:/Windows/win.ini",
        "http://localhost/paper.pdf",
        "http://127.0.0.1/paper.pdf",
        "http://10.0.0.5/paper.pdf",
        "https://user:password@example.org/paper.pdf",
    ],
)
def test_fetcher_rejects_non_public_download_targets(url: str):
    with pytest.raises(ValueError):
        FetcherStage._validate_download_url(url)


def test_fetcher_follows_only_validated_public_redirects(monkeypatch):
    calls: list[str] = []

    def fake_get(self, url, headers):
        del self, headers
        calls.append(url)
        if len(calls) == 1:
            return httpx.Response(302, headers={"location": "http://127.0.0.1/private"})
        return httpx.Response(200, content=b"<article>ok</article>")

    monkeypatch.setattr(httpx.Client, "get", fake_get)
    with httpx.Client(follow_redirects=False) as client:
        with pytest.raises(ValueError):
            FetcherStage._get_with_safe_redirects(client, "https://8.8.8.8/paper.pdf", headers={})

    assert calls == ["https://8.8.8.8/paper.pdf"]


def test_fetcher_enforces_response_size_limit():
    response = httpx.Response(
        200,
        headers={"content-length": str(FetcherStage.MAX_SOURCE_BYTES + 1)},
        content=b"small body",
    )

    with pytest.raises(ValueError, match="size limit"):
        FetcherStage._bounded_content(response)
