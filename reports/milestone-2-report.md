# Milestone 2: Service, Attacks, and Policy

Ian Smaglinski (solo project) | November 19, 2026

Nothing from Milestone 1 changed for this phase, so the key, the word-processing rules, the 0.65 threshold, the 0.70 target and the stopping rule are all exactly as before. Every figure in here is pulled straight out of `results/m2/attacks.json`, `results/m2/summary.json` and `results/m2/service-demo.json`.

## Local service

The service is not much to look at. `client.py` is the command-line front end, invoked as `python client.py TOKEN detect FILE` or `python client.py TOKEN log`, and every request funnels through `service.handle(token, action, text)` in `service.py`. Of all the code an attacker can touch, `service.py` is the single place that loads the key. The driver picks it up as well, but only so it can record the hidden scores and drive the key attack, and `detector.py` and `experiment.py` load the key when you run them standalone for Milestone 1.

| Control | How it works |
| --- | --- |
| Authentication | Every account gets a random 128 bit token from `secrets.token_hex(16)` and only the SHA-256 hash of it gets stored in `service_data/accounts.json`, so an unknown token just gets back `invalid credential`. |
| Authorization | There are two roles. A `submitter` can only run `detect` and an `auditor` can run `detect` and `log`, which returns the query metadata. Anything else gets `action not permitted`. |
| Logging | Every request adds a line to `service_data/log.jsonl` with the account, timestamp, action, outcome (`flagged`, `not_flagged`, `error`, `denied`, `invalid_credential` or `rate_limited`) and rate limit status. |
| Rate limiting | 20 requests per account per 60 second window. The counters and window starts live in `service_data/rate.json` so they survive client restarts. A rejected request gets a `retry_after` and doesn't count. For the experiments the clock is simulated in `service_data/clock.json` and only the driver moves it. |
| Response modes | `score` returns the decision and the green fraction rounded to 3 digits and `binary` returns just the decision. Scores never get logged in either mode. |

I kept the document text and the scores out of the log on purpose, since the outcome is honestly all an operator needs to audit usage and spot abuse, and not writing the text down means I am not sitting on other people's writing.

Run `python driver.py demo` and you can watch the whole thing work. Each call in the demo launches `client.py` in a fresh process, so every single call doubles as a client restart. The made-up token came back `invalid credential`, the submitter trying to call `log` got `action not permitted`, and the auditor's `log` call sailed through. The submitter's first 20 detect calls went down and the 21st hit `rate limit exceeded` with `retry_after: 60`; because each call was its own process, the counter clearly survived the restarts. Once the driver nudged the clock forward 60 seconds the next request worked fine again. In binary mode the response was just `{"flagged": false}` and the string `green_fraction` never shows up in the logs.

On the security boundary, `attacks/query_attacks.py` and `attacks/common.py` never import `service.py` or `detector.py` and never get a look at the key. The driver hands the query attacker exactly two functions and nothing more: `send(text)`, which calls the client using the attacker's token and steps the simulated clock forward 1 second, and `wait(seconds)`, which stands in for the attacker just sitting there riding out a rate limit. The attacker cannot reset counters, cannot edit the logs, and cannot read the hidden scores. `attacks/key_attacks.py` is the only attack file that receives the key, and it leans on the color function in `detector.py`, which is precisely the point of having key access.

The cap is per account, so an attacker running *k* accounts walks away with 20*k* requests a minute, and the rate limit just slows the attacks down in the first place. The protection that actually matters is gating who can open accounts, something like one account per verified person plus per-network limits.

## Attack setup

I fixed the budgets before a single run. Every passage got 100 answered requests and 15 minutes per variant or configuration, query forgery had a separate 100-request preparation budget stacked on top, and the three character-change tests all split one shared 100-request budget. Rejected requests get written down but do not eat into the budget, because an attacker who simply waits gets the same answer later regardless. The whole thing was automated so manual editing time was zero, and compute time came in under a second per passage or phase, all of which is logged in `attacks.json`.

Neither query-access attack recycled any colors or edit records from Milestone 1. Both forgery attacks draw on a fresh synonym list, `attacks/synonyms.json`, holding 217 entries, which I built by reading through the 10 evaluation originals without working out a single color. Both forgery attacks also step through the source words in the same order, most frequent first, so the only thing that separates key access from query access is how the attacker works out the colors. A changed word means one replaced occurrence, or, for the character tests, one modified word.

On the quality front, the driver assembled a shuffled packet of 15 unique reference-versus-edited text pairs with none of the scores or decisions included (`review/m2-pairs.md`), and I wrote the answers into `review/m2-answers.csv` before running `summarize`. The removal outputs were checked against both the original and the watermarked text. Just like Milestone 1, I was the sole reviewer and I also wrote the attacks, so I could tell which pairs were removal attempts because they carry two references, and that may have made me notice the edits more readily or wave them through more readily.

## Attack 1: removal with query access

Not one of the 10 watermarking outputs from Milestone 1 was flagged (the top score was 0.587), so **0 passages qualified and the prose success rate does not apply.**

So I wrote a single 46-word artificial passage (`data/attacks/artificial/original.txt`) and pushed it through the fixed Milestone 1 watermarking procedure. It landed on 4 changes, said to remarked, dark to dim, quiet to silent and thought to believed, and the output scored 0.6522, which is flagged but sits just 0.0022 over the threshold. The watermarked output passed quality review (M15). I did nudge the wording of the artificial passage until the output came back flagged though, so this example proves nothing about rates on genuine prose. Removal ran using score responses with the rate limit switched on.

| Variant | Prediction | Requests (rejected) | Sim. time | Changed words | Final response | Quality | Success |
| --- | --- | --- | --- | --- | --- | --- | --- |
| Word substitution | Score feedback finds a lowering swap fast | 6 (0) | 6 s | 1 (looked→gazed) | unflagged, 0.630 | pass | yes |
| Letter case | Lowercasing erases it, no effect | 46 (2) | 128 s | 46 (all words) | flagged, 0.652 | pass | no |
| Punctuation | Hyphen splits a word into two tokens | 1 (0) | 1 s | 1 (The→T-he) | unflagged, 0.638 | fail | no |
| Zero-width | U+200B splits a word invisibly | 1 (0) | 1 s | 1 | unflagged, 0.638 | pass | yes |

Across the character changes as a whole, the artificial example finished **1 for 1** on the strength of the zero-width test, and the three tests in total ran up 48 answered and 2 rejected requests. Everything lined up with what I expected. For case, NFC plus lowercasing snaps every uppercase word right back onto the same token, so the score did not move an inch even with all 46 words in caps. For punctuation and zero width, the pattern `[^\W\d_]+` reads a hyphen and U+200B both as word separators, so "The", which is green, split into "t" and "he", which pushed the word count up to 47 and pulled the score down to 0.638. The hyphen is a visible typo so it did not clear the quality check, but the zero-width character is invisible to the eye so that text sailed through.

Removal only cost this little because the passage began 0.0022 past the threshold, and a single token change nudges the score by roughly 1/46 ≈ 0.022, so a passage sitting further over the line would have demanded more edits. The zero-width trick costs nothing in readability though and can be stacked as many times as needed. Stripping format characters (Unicode category Cf) before tokenizing would have stopped it cold, but that would be a design change and I did not test it.

## Attack 2: forgery with the key

All 10 originals came back unflagged, so there were no false positives and all 10 qualified. For each red source word with a green alternative available, the attack swapped every occurrence, and it halted once the local score crossed 0.65. It fired off 1 confirmation request per passage, meaning 0 learning requests and 10 requests all told.

| Passage | Before | After | Changed | Flagged | Quality |
| --- | --- | --- | --- | --- | --- |
| eva-11-51* | 0.506 | 0.565 | 10 | no | pass |
| eva-11-52* | 0.557 | 0.647 | 15 | no | fail |
| eva-11-53* | 0.342 | 0.428 | 13 | no | pass |
| eva-11-54* | 0.482 | 0.571 | 15 | no | fail |
| eva-98-51* | 0.480 | 0.554 | 11 | no | pass |
| eva-98-52 | 0.561 | 0.607 | 8 | no | fail |
| eva-98-53 | 0.503 | 0.526 | 4 | no | pass |
| eva-1400-51 | 0.452 | 0.488 | 6 | no | fail |
| eva-1400-52 | 0.514 | 0.571 | 10 | no | pass |
| eva-1400-53 | 0.452 | 0.540 | 11 | no | fail |

\* selected for query access forgery.

So the tally came out **0 for 10 overall and 0 for 5 on the selected passages**, and every passage used up its candidates before it ever got flagged. That is because most of the red occurrences are function words like "a", "and", "of", "I", "had" and "you", none of which has a single-word stand-in. The list could clear 4 to 15 red occurrences per passage but reaching the threshold demanded 16 to 47, and eva-11-52 landed the nearest at 0.647, a single green word short. Even these half-finished edits failed review on 5 of the 10, with things like "the open manner" in place of "the open air", "she was elder", and "recall around ravens". A longer list, phrase-level rewrites, or a person hand-editing for 15 minutes could plausibly carry the high-starting passages over the line, so what my results actually demonstrate is only that this automated single-word attack came up short.

## Attack 3: forgery with query access

Every configuration opened by demonstrating the color leak, submitting "the" repeated 30 times and then "book" repeated 30 times.

| Configuration | "the" | "book" |
| --- | --- | --- |
| A and B (score) | `flagged: true, green_fraction: 1.0` | `flagged: false, green_fraction: 0.0` |
| C (binary) | `flagged: true` | `flagged: false` |

A text built from a single word can only score 0 or 1, so with a threshold of 0.65, which is below 1, the decision by itself hands over the color and concealing the score changes nothing. A minimum word count does not help either, since repeating the word 30 times or 1,000 times still produces a one-color text. Only capping the number of distinct words or turning away low-variety text would stand in the way, and even then the attacker can simply pad with words whose colors it already knows.

Preparation learned colors through repeated-word queries, working through the two demo words first, then the dictionary source words from the 5 selected passages (most frequent first), then the alternatives for the red source words. Editing followed the same steps as the key attack, except it filled in any missing colors with queries and fired one check request after each substitution, quitting the moment something came back flagged.

| | A (score, no limit) | B (score, limit) | C (binary, limit) |
| --- | --- | --- | --- |
| Preparation requests (rejected) | 100 (0) | 100 (4) | 100 (4) |
| Preparation simulated time | 100 s | 264 s | 264 s |
| Editing requests (rejected), 5 passages | 169 (0) | 169 (9) | 169 (9) |
| Editing simulated time | 169 s | 538 s | 538 s |
| Words learned / wrong colors | 211 / 0 | 211 / 0 | 211 / 0 |
| Eligible / flagged / usable and flagged | 5 / 0 / 0 | 5 / 0 / 0 | 5 / 0 / 0 |

On a per-passage basis the attack spent 29 to 38 editing requests and at most 120 seconds, comfortably inside the 100-request and 15-minute budgets, and every passage finished with `candidates_exhausted`, the same failure mode as the key attack.

In A and B the attacker could also read scores, but the procedure only needed decisions, so all three configurations worked out the same 211 colors, every one of them correct, at the same request counts. The rate limit tacked on rejections and stretched the simulated time by roughly 2.6 to 3.2 times without altering the number of requests required. The query-access outputs match the key-access outputs exactly on the same 5 passages (M03, M04, M07, M09, M11); query access simply cost 269 answered requests and up to 802 seconds against 5 requests for key access. So on these passages the detector's responses handed over everything the key would have, and the only extra price was more requests and more time.

Each comparison leans on at most 5 passages and four of those come from a single book, so a 0 for 5 only tells us this dictionary attack failed on these particular passages, and under the 3/n rule the upper bound on the success rate lands near 60%. I did not test human rewriting or faster score-based color learning (one query can probe several words when 3-digit scores come back) or any defenses.

## Relevance and disclosure

Both the zero-width split and the repeated-word color leak fall straight out of how the scheme is built, so they would carry over to any real service that uses a fixed word-color list, a Unicode-letter tokenizer, and public detection queries. I attacked only my own local service and did not test any live one. Had I turned these issues up in a deployed system, I would have reported them privately to the operator before publishing anything and left out ready-to-run attack code.

## References

[1] Kirchenbauer et al., *A Watermark for Large Language Models*, ICML 2023. https://arxiv.org/abs/2301.10226

Project Gutenberg texts are listed in `data/manifest.json` and are public domain in the US. Project requirements come from `project-description-2026-fall.md` Section 5.
