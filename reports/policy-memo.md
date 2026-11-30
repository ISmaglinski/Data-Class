# Policy Memo: Deploying the Keyed Word Watermark Detector

To: a hypothetical operator, like a school writing platform | From: Ian Smaglinski | November 20, 2026

## Recommendation

My recommendation is **do not deploy this service to make decisions about people.** The only use I would approve is internal testing on text the operator watermarked on its own, where nothing depends on a flag. Three findings carry this conclusion.

First, the detector essentially never catches a real watermark. Not one of the 10 watermarked evaluation outputs got flagged at 0.65 and none of them reached the 0.70 target, so an unflagged result says nothing. A flag is not proof either, because short repetitive text can score high by luck and flags can be forged (see the third point).

Second, removal is nearly free. On the single flagged example, which was artificial, one invisible zero-width character knocked the flag off with 1 request and still cleared the quality check, and one synonym swap managed the same with 6 requests.

Third, the queries hand over what the key knows. Repeating a word 30 times exposes its color even in binary mode, and the query attacker learned all 211 colors with zero errors and wound up with the exact same text as the key attacker on all 5 test passages. Every forgery failed (0/10 with the key, 0/5 per configuration), but only because my synonym list ran dry, not because any defense held up.

The uses I would turn down are academic misconduct or cheating findings, claims about who authored something, hiring or firing decisions, a public or anonymous detection endpoint, and anything where the affected person cannot see the result and push back on it.

## Detection errors

The threshold is 0.65 and a score has to exceed it strictly to flag. Across the 150 unmarked evaluation passages, 0 got flagged (0/51, 0/51 and 0/48 across the three length groups). Zero errors in 150 works out to a rough 95% upper bound of 3/150 = 2%, but the passages only come from 3 books and two of those are Dickens, so they are not genuinely independent and the true bound is broader. If the operator receives 10,000 unmarked submissions a year, the point estimate is 0 false flags, yet the 2% bound opens the door to roughly **200 false flags a year**. Student and employee writing does not read anything like 19th-century novels and short or repetitive text is the riskier kind, so before any pilot the operator ought to measure false positives on consented samples of the actual submissions it will see.

## Access

Only the operator's service process holds the key, and nobody gets local detection, because anyone able to detect locally can also compute colors and forge. Submitter accounts can only request detection, while auditor accounts, held by named compliance staff, can additionally read the query metadata. The service enforces both with hashed random tokens and a role check on every request, and it writes down invalid tokens and denied actions. It does not track who owns which document though, so if the operator wants people to be able to check only their own text, that has to be added. Each account gets 20 requests a minute, kept on the server so that restarting the client does not reset it, and accounts should be tied to verified people since every extra account pads the request allowance. I would also run binary responses only, since scores help with removal and hiding them costs legitimate users very little, though it does not stop color learning so it is not a security control standing alone.

## Retention

The logs hold only the account, timestamp, action, outcome and rate-limit status, never the document text or the scores. They are kept for 90 days and then deleted unless they belong to an open appeal; only auditors can read them, and every audit read is itself logged. Submitted text sits in memory during detection and is then discarded. If someone opens an appeal, only the text they submit for it is retained, and it goes once the appeal closes.

## Review and appeals

Anyone affected by a flag gets to see the decision and the date, the threshold and tokenization rules, and an explanation that the score is the share of words on a secret list. On appeal, a reviewer who does not report to the person who relied on the flag reruns the exact text under the logged settings and checks the word counts and how the result shifts with whitespace or invisible characters. A flag is never, by itself, enough to support a cheating allegation. That takes independent evidence such as drafts, edit history, source matches or the person's own account, and the person has to get a chance to respond before any decision is made.

## Key disclosure

If the key leaks, the operator should immediately stop treating any flag as evidence, rotate to a fresh random key, retain the old key's hash for the record, and notify everyone with a pending or recent case. Nothing should be rerun under the old key as proof, since anyone holding it could have forged or removed watermarks. For earlier results, only flags dated before the earliest possible leak should count, each one should be checked against independent evidence, and any decision that leaned mostly on a flag should be reopened.

## Proposal: one key per account to identify accounts

The idea is to watermark each account's text with its own key and then test a document against every key to see which account it matches, and I would advise against it. It turns the detector into a device for tracing which account a text came out of, which is effectively surveillance and users would have to be told about it. A matching key only shows which account's service touched the text, not who wrote it, since text can be copied, shared or pasted from another user's watermarked output. Repeated-word queries would leak each account's colors in the same way, so anyone who learns them could plant that account's watermark in a text and frame them. On top of that, testing one document against *N* keys multiplies the chance of a false match. Even at the 2% upper bound per key, 100 accounts would produce roughly a 1 − 0.98¹⁰⁰ ≈ 87% chance of at least one false match on a single unmarked document. Fixing that would take a multiple-testing correction that drags detection even lower from a rate that is already zero, so everything I measured just gets worse under this proposal.
