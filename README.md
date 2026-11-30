Runs on Python 3.11, standard library only, nothing to install. Run all commands from this folder.

## Milestone 1

To score a passage, run python detector.py data/originals/eva-11-51.txt from this folder.

To run the whole thing, copy detector.py, experiment.py, synonyms.json, experiment-key.hex and data/ into an empty folder and run python experiment.py run in it.

Once review/answers.csv is filled in, run python experiment.py summarize to pull all the results together.

The detector uses the saved key to color the words and flags anything whose green-word score comes in above 0.65; the full write-up is in [the report](Ian%20Smaglinski%20Milestone%201.pdf).

## Milestone 2

- `python service.py setup` makes a submitter and an auditor account and prints their tokens.
- `python client.py TOKEN detect FILE` asks for detection; `python client.py TOKEN log` reads the query metadata (auditor only).
- `python driver.py demo` walks through invalid credentials, a denied action, the rate limit holding across client restarts, and binary mode. Output: results/m2/service-demo.json.
- `python driver.py run` runs the whole attack suite and writes out the review packet review/m2-pairs.md. It will not overwrite results/m2/attacks.json; to rerun, delete results/m2, data/attacks/key-forgery, data/attacks/query-forgery, data/attacks/removal and data/versions/artificial-removal.
- Once review/m2-answers.csv is filled in, `python driver.py summarize` writes results/m2/summary.json.

How the code is split up: service.py holds the key and the access controls, client.py is the command-line front end, attacks/ holds the attack code (query_attacks.py never sees the key; key_attacks.py does), and driver.py sets up the runs, resets service state, advances the simulated clock and records the hidden scores. Service state lives in service_data/ (not committed). Attack outputs land in data/attacks/ and the per-run service logs are in results/m2/logs/.

Reports: [Milestone 2 report](reports/milestone-2-report.md) and [policy memo](reports/policy-memo.md).

## Data sources

All the passages come from Project Gutenberg and are public domain in the US: Pride and Prejudice (1342), Frankenstein (84), The Adventures of Sherlock Holmes (1661), Alice's Adventures in Wonderland (11), A Tale of Two Cities (98), Great Expectations (1400). The per-passage sources are in data/manifest.json. The artificial removal example in data/attacks/artificial/original.txt I wrote for this project.

## Contribution statement

This is a solo project by Ian Smaglinski with no other team members. I did all the code, the experiments, the quality reviews and the writing.

- Milestone 1: [46769b4](https://github.com/ISmaglinski/Data-Class/commit/46769b490839ebe29c6ed4a198e6af10712accb6) (detector, data, experiment, results), [a7e9f3c](https://github.com/ISmaglinski/Data-Class/commit/a7e9f3cfc78c5aefce8adb1fbab2b9a4819e718a) (report).
- Milestone 2: the service, client, attacks, driver, results, report and policy memo, all in the Milestone 2 commit on main.
