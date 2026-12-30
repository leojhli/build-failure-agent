from .registry import handler
from .retry import PermanentError

sent = []


@handler("email.send")
def send_email(payload):
    if "@" not in payload["to"]:
        raise PermanentError(f"bad address {payload['to']}")
    sent.append(payload["to"])
    return len(sent)


@handler("report.build")
def build_report(payload):
    rows = payload["rows"]
    return {"count": len(rows), "total": sum(rows)}
