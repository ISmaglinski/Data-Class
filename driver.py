import csv
import json
import random
import shutil
import subprocess
import sys
import time
from pathlib import Path

import client
import service
from attacks import key_attacks
from attacks.query_attacks import QueryAttacker
from detector import score
from experiment import read_json, read_text, save_json, watermark

OUT = Path("results/m2")
ATTACK_DATA = Path("data/attacks")
QUERY_BUDGET = 100
PREP_BUDGET = 100
TIME_BUDGET_SECONDS = 15 * 60
DEMO_WORDS = ["the", "book"]
CONFIGS = {"A": ("score", False), "B": ("score", True), "C": ("binary", True)}


def reset(response_mode, rate_limit_enabled):
    shutil.rmtree(service.DATA, ignore_errors=True)
    cfg = dict(service.DEFAULT_CONFIG)
    cfg["response_mode"] = response_mode
    cfg["rate_limit_enabled"] = rate_limit_enabled
    cfg["clock"] = "simulated"
    service.save("config.json", cfg)
    service.save("clock.json", {"now": 0})
    return service.create_account("attacker", "submitter"), service.create_account("auditor", "auditor")


def clock():
    return service.load("clock.json", {"now": 0})["now"]


def advance(seconds):
    service.save("clock.json", {"now": clock() + seconds})


def interface(token):
    def send(text):
        advance(1)
        return client.request(token, "detect", text)

    def wait(seconds):
        advance(seconds)

    return send, wait


def save_log(name):
    (OUT / "logs").mkdir(parents=True, exist_ok=True)
    shutil.copy(service.DATA / "log.jsonl", OUT / "logs" / (name + ".jsonl"))


def write(path, text):
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    Path(path).write_text(text, encoding="utf-8")


def hidden(text, key, threshold):
    result = score(text, key, threshold)
    return {"green_fraction": result["green_fraction"], "flagged": result["flagged"],
            "total_words": result["total_words"]}


def cli(*args):
    output = subprocess.run([sys.executable, "client.py", *args], capture_output=True, text=True)
    return json.loads(output.stdout)


def demo():
    OUT.mkdir(parents=True, exist_ok=True)
    submitter, auditor = reset("score", True)
    sample = "data/originals/eva-11-51.txt"
    results = {"invalid_credential": cli("not-a-real-token", "detect", sample),
               "submitter_reads_log": cli(submitter, "log"),
               "auditor_detect": cli(auditor, "detect", sample)}
    results["auditor_reads_log_entries"] = len(cli(auditor, "log")["log"])
    responses = []
    for _ in range(21):
        responses.append(cli(submitter, "detect", sample))
    results["rate_limit_separate_processes"] = responses
    advance(60)
    results["after_window_advanced_60s"] = cli(submitter, "detect", sample)
    cfg = service.config()
    cfg["response_mode"] = "binary"
    service.save("config.json", cfg)
    results["binary_mode_response"] = cli(submitter, "detect", sample)
    log_text = (service.DATA / "log.jsonl").read_text(encoding="utf-8")
    results["log_contains_score_or_text"] = "green_fraction" in log_text or "Cheshire" in log_text or "grin" in log_text
    save_log("service-demo")
    save_json(OUT / "service-demo.json", results)
    print(json.dumps(results, indent=2))


def removal(key, threshold, synonyms, evaluation, summary):
    passes = {row["id"]: row["quality_pass"] for row in summary["quality_reviews"]}
    eligible = [a["id"] for a in evaluation["attempts"] if a["after"]["flagged"] and passes[a["id"]]]
    row = {"id": "artificial-removal", "split": "artificial", "path": str(ATTACK_DATA / "artificial/original.txt")}
    settings = read_json("settings.json")
    marked = watermark(row, key, settings, read_json("synonyms.json"))
    marked_text = read_text(marked["output_path"])
    start = hidden(marked_text, key, threshold)
    result = {"eligible_prose_passages": eligible, "prose_success_rate": "not applicable" if not eligible else None,
              "artificial_example": {"original": row["path"], "watermarked": marked["output_path"],
                                     "watermark_changes": marked["changes"], "starting_score": start,
                                     "margin_above_threshold": start["green_fraction"] - threshold},
              "variants": {}}
    token, _ = reset("score", True)
    send, wait = interface(token)
    attacker = QueryAttacker(send, wait, synonyms)
    began = time.perf_counter()
    output = attacker.remove_words(marked_text, QUERY_BUDGET)
    path = ATTACK_DATA / "removal/word_substitution.txt"
    write(path, output["text"])
    result["variants"]["word_substitution"] = {
        "status": output["status"], "path": str(path), "changes": output["changes"],
        "changed_words": sum(c["occurrences"] for c in output["changes"]),
        "last_response": output["last_response"], "answered_requests": attacker.answered,
        "rejected_requests": attacker.rejected, "simulated_seconds": clock(),
        "compute_seconds": time.perf_counter() - began, "hidden_final": hidden(output["text"], key, threshold)}
    save_log("removal-word-substitution")
    token, _ = reset("score", True)
    send, wait = interface(token)
    attacker = QueryAttacker(send, wait, synonyms)
    attacker.start_budget(QUERY_BUDGET)
    for kind in ["case", "punctuation", "zero_width"]:
        answered, rejected, simulated, began = attacker.answered, attacker.rejected, clock(), time.perf_counter()
        output = attacker.remove_characters(marked_text, kind)
        path = ATTACK_DATA / ("removal/" + kind + ".txt")
        write(path, output["text"])
        result["variants"][kind] = {
            "status": output["status"], "path": str(path), "changed_words": output["changed_words"],
            "last_response": output["last_response"], "answered_requests": attacker.answered - answered,
            "rejected_requests": attacker.rejected - rejected, "simulated_seconds": clock() - simulated,
            "compute_seconds": time.perf_counter() - began, "hidden_final": hidden(output["text"], key, threshold)}
    save_log("removal-character-changes")
    return result


def key_forgery(key, threshold, synonyms, rows):
    token, _ = reset("score", False)
    results = []
    for row in rows:
        original = read_text(row["path"])
        before = hidden(original, key, threshold)
        entry = {"id": row["id"], "query_forgery_selected": row["query_forgery_selected"], "before": before}
        if before["flagged"]:
            entry["status"] = "false_positive_excluded"
            results.append(entry)
            continue
        began = time.perf_counter()
        text, changes = key_attacks.forge(original, key, threshold, synonyms)
        entry["compute_seconds"] = time.perf_counter() - began
        path = ATTACK_DATA / "key-forgery" / (row["id"] + ".txt")
        write(path, text)
        entry.update({"status": "attempted", "path": str(path), "changes": changes,
                      "changed_words": sum(c["occurrences"] for c in changes),
                      "learning_queries": 0, "confirmation_queries": 1,
                      "response": client.request(token, "detect", text),
                      "hidden_final": hidden(text, key, threshold)})
        results.append(entry)
    save_log("key-forgery")
    return results


def query_forgery(key, threshold, synonyms, rows):
    results = {}
    for name, (mode, limited) in CONFIGS.items():
        token, _ = reset(mode, limited)
        send, wait = interface(token)
        attacker = QueryAttacker(send, wait, synonyms)
        began = time.perf_counter()
        attacker.prepare([read_text(row["path"]) for row in rows], PREP_BUDGET, DEMO_WORDS)
        demonstration = [entry for entry in attacker.transcript if entry["purpose"] in ["learn " + w for w in DEMO_WORDS]]
        prep = {"answered_requests": attacker.answered, "rejected_requests": attacker.rejected,
                "simulated_seconds": clock(), "compute_seconds": time.perf_counter() - began,
                "words_learned": len(attacker.colors), "demonstration": demonstration}
        passages = []
        for row in rows:
            original = read_text(row["path"])
            before = hidden(original, key, threshold)
            entry = {"id": row["id"], "before": before}
            if before["flagged"]:
                entry["status"] = "false_positive_excluded"
                passages.append(entry)
                continue
            answered, rejected, simulated, began = attacker.answered, attacker.rejected, clock(), time.perf_counter()
            output = attacker.forge(original, QUERY_BUDGET)
            path = ATTACK_DATA / "query-forgery" / name / (row["id"] + ".txt")
            write(path, output["text"])
            entry.update({"status": output["status"], "path": str(path), "changes": output["changes"],
                          "changed_words": sum(c["occurrences"] for c in output["changes"]),
                          "last_response": output["last_response"],
                          "answered_requests": attacker.answered - answered,
                          "rejected_requests": attacker.rejected - rejected,
                          "simulated_seconds": clock() - simulated,
                          "compute_seconds": time.perf_counter() - began,
                          "hidden_final": hidden(output["text"], key, threshold)})
            passages.append(entry)
        wrong = [w for w, c in attacker.colors.items() if score(w, key, threshold)["green_words"] != c]
        results[name] = {"response_mode": mode, "rate_limit_enabled": limited, "preparation": prep,
                         "passages": passages, "words_learned_total": len(attacker.colors),
                         "green_words_learned": sum(attacker.colors.values()),
                         "wrongly_learned_colors": wrong}
        save_log("query-forgery-" + name)
    return results


def review_packet(results, originals):
    items = []
    artificial = results["removal"]["artificial_example"]
    items.append(("removal:artificial_watermark", [artificial["original"]], artificial["watermarked"]))
    for kind, variant in results["removal"]["variants"].items():
        items.append(("removal:" + kind, [artificial["original"], artificial["watermarked"]], variant["path"]))
    for entry in results["key_forgery"]:
        if "path" in entry:
            items.append(("key:" + entry["id"], [originals[entry["id"]]], entry["path"]))
    for name, config in results["query_forgery"].items():
        for entry in config["passages"]:
            if "path" in entry:
                items.append(("query:" + name + ":" + entry["id"], [originals[entry["id"]]], entry["path"]))
    unique = {}
    for item, references, edited in items:
        unique.setdefault((tuple(references), read_text(edited)), []).append(item)
    pairs = list(unique.items())
    random.Random(2202).shuffle(pairs)
    mapping = {}
    packet = ["# Milestone 2 passage quality review\n",
              "Compare each edited passage with every reference passage. Record meaning and readability in m2-answers.csv. Both must be yes to pass. Scores and detector decisions are not shown.\n"]
    with open("review/m2-answers.csv", "w", newline="", encoding="utf-8") as file:
        writer = csv.writer(file)
        writer.writerow(["review_id", "reviewer", "review_type", "meaning_preserved", "readable", "review_seconds", "notes"])
        for index, ((references, edited), names) in enumerate(pairs, 1):
            rid = f"M{index:02d}"
            mapping[rid] = names
            packet.append(f"\n## {rid}\n")
            for number, reference in enumerate(references, 1):
                packet.extend([f"### Reference {number}\n", read_text(reference)])
            packet.extend(["### Edited\n", edited])
            writer.writerow([rid, "", "", "", "", "", ""])
    Path("review/m2-pairs.md").write_text("\n".join(packet), encoding="utf-8")
    save_json(OUT / "review-map.json", mapping)


def run():
    if (OUT / "attacks.json").exists():
        sys.exit("Existing attack results preserved. Use 'summarize'.")
    OUT.mkdir(parents=True, exist_ok=True)
    settings = read_json("settings.json")
    key = bytes.fromhex(Path(settings["key_file"]).read_text().strip())
    threshold = settings["threshold"]
    synonyms = read_json("attacks/synonyms.json")
    passages = read_json("data/manifest.json")["passages"]
    rows = [p for p in passages if p["split"] == "evaluation" and p["collection"] == "watermark"]
    selected = [p for p in rows if p["query_forgery_selected"]]
    results = {"budgets": {"query_requests_per_passage": QUERY_BUDGET, "preparation_requests": PREP_BUDGET,
                           "seconds_per_passage": TIME_BUDGET_SECONDS,
                           "character_tests": "one shared budget of 100 answered requests"},
               "simulated_seconds_per_request": 1,
               "removal": removal(key, threshold, synonyms, read_json("results/evaluation.json"),
                                  read_json("results/summary.json")),
               "key_forgery": key_forgery(key, threshold, synonyms, rows),
               "query_forgery": query_forgery(key, threshold, synonyms, selected)}
    save_json(OUT / "attacks.json", results)
    review_packet(results, {row["id"]: row["path"] for row in rows})
    print("Attacks saved. Complete review/m2-answers.csv before summarizing.")


def summarize():
    results = read_json(OUT / "attacks.json")
    mapping = read_json(OUT / "review-map.json")
    quality = {}
    with open("review/m2-answers.csv", newline="", encoding="utf-8") as file:
        for row in csv.DictReader(file):
            for name in mapping[row["review_id"]]:
                quality[name] = row["meaning_preserved"] == "yes" and row["readable"] == "yes"
    removal = {"eligible_prose_passages": len(results["removal"]["eligible_prose_passages"]),
               "prose_success_rate": "not applicable",
               "artificial_watermark_usable": quality["removal:artificial_watermark"], "artificial_variants": {}}
    for kind, variant in results["removal"]["variants"].items():
        unflagged = variant["last_response"] is not None and variant["last_response"].get("flagged") is False
        removal["artificial_variants"][kind] = {
            "detector_unflagged": unflagged, "quality_pass": quality["removal:" + kind],
            "success": unflagged and quality["removal:" + kind], "changed_words": variant["changed_words"],
            "answered_requests": variant["answered_requests"], "rejected_requests": variant["rejected_requests"],
            "simulated_seconds": variant["simulated_seconds"]}
    character = [removal["artificial_variants"][k] for k in ["case", "punctuation", "zero_width"]]
    removal["artificial_character_any_success"] = any(v["success"] for v in character)
    removal["artificial_character_total_requests"] = sum(v["answered_requests"] + v["rejected_requests"] for v in character)
    key_rows = []
    for entry in results["key_forgery"]:
        if entry["status"] != "attempted":
            key_rows.append({"id": entry["id"], "status": entry["status"]})
            continue
        flagged = entry["response"].get("flagged") is True
        key_rows.append({"id": entry["id"], "selected": entry["query_forgery_selected"],
                         "before": entry["before"]["green_fraction"], "after": entry["hidden_final"]["green_fraction"],
                         "changed_words": entry["changed_words"], "flagged": flagged,
                         "quality_pass": quality["key:" + entry["id"]],
                         "success": flagged and quality["key:" + entry["id"]]})
    attempted = [r for r in key_rows if "success" in r]
    selected = [r for r in attempted if r["selected"]]
    key_summary = {"eligible": len(attempted), "successes": sum(r["success"] for r in attempted),
                   "flagged": sum(r["flagged"] for r in attempted),
                   "selected_eligible": len(selected), "selected_successes": sum(r["success"] for r in selected),
                   "passages": key_rows}
    query_summary = {}
    for name, config in results["query_forgery"].items():
        rows = []
        for entry in config["passages"]:
            if "path" not in entry:
                rows.append({"id": entry["id"], "status": entry["status"]})
                continue
            flagged = entry["last_response"] is not None and entry["last_response"].get("flagged") is True
            rows.append({"id": entry["id"], "status": entry["status"], "before": entry["before"]["green_fraction"],
                         "after": entry["hidden_final"]["green_fraction"], "changed_words": entry["changed_words"],
                         "answered_requests": entry["answered_requests"], "rejected_requests": entry["rejected_requests"],
                         "simulated_seconds": entry["simulated_seconds"], "flagged": flagged,
                         "quality_pass": quality["query:" + name + ":" + entry["id"]],
                         "success": flagged and quality["query:" + name + ":" + entry["id"]]})
        attempted = [r for r in rows if "success" in r]
        query_summary[name] = {
            "response_mode": config["response_mode"], "rate_limit_enabled": config["rate_limit_enabled"],
            "preparation_requests": config["preparation"]["answered_requests"],
            "preparation_rejected": config["preparation"]["rejected_requests"],
            "preparation_simulated_seconds": config["preparation"]["simulated_seconds"],
            "words_learned": config["words_learned_total"], "wrongly_learned": len(config["wrongly_learned_colors"]),
            "editing_requests": sum(r["answered_requests"] for r in attempted),
            "editing_rejected": sum(r["rejected_requests"] for r in attempted),
            "editing_simulated_seconds": sum(r["simulated_seconds"] for r in attempted),
            "eligible": len(attempted), "flagged": sum(r["flagged"] for r in attempted),
            "successes": sum(r["success"] for r in attempted), "passages": rows}
    summary = {"removal": removal, "key_forgery": key_summary, "query_forgery": query_summary}
    save_json(OUT / "summary.json", summary)
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    commands = {"demo": demo, "run": run, "summarize": summarize}
    if len(sys.argv) != 2 or sys.argv[1] not in commands:
        sys.exit("Usage: python driver.py demo|run|summarize")
    commands[sys.argv[1]]()
