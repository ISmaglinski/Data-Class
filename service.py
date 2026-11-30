import hashlib
import json
import secrets
import sys
import time
from pathlib import Path

from detector import score

DATA = Path("service_data")
ROLES = {"submitter": ["detect"], "auditor": ["detect", "log"]}
DEFAULT_CONFIG = {"response_mode": "score", "rate_limit_enabled": True, "requests_per_window": 20,
                  "window_seconds": 60, "clock": "real", "score_digits": 3}


def load(name, default):
    path = DATA / name
    if path.exists():
        return json.loads(path.read_text(encoding="utf-8"))
    return default


def save(name, data):
    DATA.mkdir(exist_ok=True)
    (DATA / name).write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")


def token_hash(token):
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def config():
    return load("config.json", DEFAULT_CONFIG)


def now():
    if config()["clock"] == "simulated":
        return load("clock.json", {"now": 0})["now"]
    return time.time()


def create_account(name, role):
    accounts = load("accounts.json", {})
    token = secrets.token_hex(16)
    accounts[token_hash(token)] = {"name": name, "role": role}
    save("accounts.json", accounts)
    return token


def write_log(account, timestamp, action, outcome, rate_status):
    DATA.mkdir(exist_ok=True)
    entry = {"account": account, "timestamp": timestamp, "action": action, "outcome": outcome,
             "rate_limit": rate_status}
    with open(DATA / "log.jsonl", "a", encoding="utf-8") as file:
        file.write(json.dumps(entry) + "\n")


def read_log():
    path = DATA / "log.jsonl"
    if not path.exists():
        return []
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]


def handle(token, action, text=None):
    cfg = config()
    timestamp = now()
    account = load("accounts.json", {}).get(token_hash(token))
    if account is None:
        write_log(None, timestamp, action, "invalid_credential", None)
        return {"error": "invalid credential"}
    name = account["name"]
    if action not in ROLES[account["role"]]:
        write_log(name, timestamp, action, "denied", None)
        return {"error": "action not permitted"}
    counters = load("rate.json", {})
    counter = counters.get(name, {"window_start": timestamp, "count": 0})
    if timestamp - counter["window_start"] >= cfg["window_seconds"]:
        counter = {"window_start": timestamp, "count": 0}
    if cfg["rate_limit_enabled"] and counter["count"] >= cfg["requests_per_window"]:
        status = {"enabled": True, "count": counter["count"], "limited": True}
        write_log(name, timestamp, action, "rate_limited", status)
        return {"error": "rate limit exceeded",
                "retry_after": counter["window_start"] + cfg["window_seconds"] - timestamp}
    counter["count"] += 1
    counters[name] = counter
    save("rate.json", counters)
    status = {"enabled": cfg["rate_limit_enabled"], "count": counter["count"], "limited": False}
    if action == "log":
        write_log(name, timestamp, action, "ok", status)
        return {"log": read_log()}
    settings = json.loads(Path("settings.json").read_text(encoding="utf-8"))
    key = bytes.fromhex(Path(settings["key_file"]).read_text().strip())
    try:
        result = score(text, key, settings["threshold"])
    except ValueError as error:
        write_log(name, timestamp, action, "error", status)
        return {"error": str(error)}
    write_log(name, timestamp, action, "flagged" if result["flagged"] else "not_flagged", status)
    response = {"flagged": result["flagged"]}
    if cfg["response_mode"] == "score":
        response["green_fraction"] = round(result["green_fraction"], cfg["score_digits"])
    return response


if __name__ == "__main__":
    if len(sys.argv) != 2 or sys.argv[1] != "setup":
        sys.exit("Usage: python service.py setup")
    save("config.json", DEFAULT_CONFIG)
    print("submitter token:", create_account("submitter1", "submitter"))
    print("auditor token:", create_account("auditor1", "auditor"))
