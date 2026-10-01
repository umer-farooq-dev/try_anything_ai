"""HTTP status buckets for ImportRun.http_stats (docs/04 §4) and the 403/429 auto-pause rule (ADR-011)."""

BUCKETS = ("2xx", "3xx", "403", "404", "429", "5xx")


def bucket(status: int) -> str | None:
    if str(status) in BUCKETS:
        return str(status)
    if 200 <= status < 300:
        return "2xx"
    if 300 <= status < 400:
        return "3xx"
    if status >= 500:
        return "5xx"
    return None


class StatusStatsMiddleware:
    def __init__(self, stats):
        self.stats = stats

    @classmethod
    def from_crawler(cls, crawler):
        return cls(crawler.stats)

    def process_response(self, request, response, spider=None):
        if (name := bucket(response.status)) is not None:
            self.stats.inc_value(f"tryanything/http/{name}")
        return response
