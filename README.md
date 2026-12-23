# AI pipeline for expense processing
 
## How to run the pipeline and set the API key
 
You need Python 3.9 or newer and a free [Gemini API key](https://aistudio.google.com/api-keys).
 
1. Install the dependencies, from the root of the repository:
 
   ```bash
   python3 -m venv .venv
   source .venv/bin/activate        # Windows: .venv\Scripts\activate
   python -m pip install -r requirements.txt
   ```
 
2. Set the API key: copy `.env.example` to `.env` and paste your key after `GEMINI_API_KEY=`. 

 
3. Run the pipeline:
 
   ```bash
   python -m expense_pipeline
   ```
 
The pipeline reads `claims.csv`, `expense_policy.json` and the PDF files from `data/` and writes `results.csv`. 
 
The unit tests do not call the AI: `python -m pytest`.
 
## AI model
 
I use Google Gemini, model `gemini-flash-lite-latest`, because:
 
- it reads PDF files directly, so no separate text extraction or OCR is needed,
- it can return JSON that follows a given schema, which the program then validates,
- its free tier (about 15 requests per minute and 500 per day) is enough for several complete runs.
 
## How the pipeline arrives at its results
 
The AI reads and interprets, and the code decides. The AI does the parts that need understanding. Limits, sums,
amount comparison and duplicates are plain Python code, so the same facts always give the same decision.
 
1. **Reading the document (AI).** The model gets only the PDF and returns the issuer, number, date, currency, total and
   line items. It does not see the claim, so the claimed amount cannot influence what it reads.
2. **Finding duplicates (code).** Two documents are the same if the files are identical, or if the issuer and the
   document number match.
3. **Assessing the expense (AI).** The model gets the claim description, the facts from step 1 and the expense policy.
   It returns the category of each line item, whether the item is alcohol or personal, the client's name, whether
   there is a clear business purpose, and whether the items and the time on the document fit the claim. These are
   separate narrow questions, because one broad question ("does the document contradict the claim?") gave wrong
   answers in my first run.
4. **Deciding (code).** The policy rules are applied to the line items, in this order:
 
   | Check | Decision |
   |---|---|
   | Credit note, duplicate, line items that do not add up to the total, or a currency other than EUR | `MANUAL_REVIEW` |
   | Alcohol, personal expense, no business purpose, wrong amount, or over the meal or accommodation limit | `REJECTED` |
   | Items or time that do not fit the claim, purchase over 200 EUR, unknown number of nights, or category `other` | `MANUAL_REVIEW` |
   | None of the above | `APPROVED` |
 
The category is the one with the largest total amount, and `amount_eur` is the total from the document.
 
The policy does not say what to do in every case. Where it sets a condition and does not mention a review, I reject the
claim, and the employee can correct it and submit it again. Where there is only a suspicion, a person should check.
Public transport is approved without a stated purpose, because the policy says it is always approved.
 
Temporary errors (HTTP 429 and 5xx, network errors, unusable answers) are retried up to 6 times with increasing waits.
If the AI still gives no answer, that claim goes to `MANUAL_REVIEW` and the run continues.
 
## What I would improve with more time
 
- Build a set of documents with answers checked by a person, to measure accuracy and compare models.
- Compare the values that the AI read with the text in the PDF, to catch reading mistakes.
- Recognize photos of the same receipt when the document number is misread.
- Convert other currencies with the exchange rate for the document date.
- Support partial approval, for example a lunch without the beer.
- Add a simple screen for resolving `MANUAL_REVIEW` claims.

## Bonus: protecting the pipeline from regressions

This happened during development: a prompt change fixed two wrong decisions (claims 33 and 36), but it also changed
the decision for claim 10. This was visible only after comparing the new results with the previous ones, so I would
automate that comparison:

1. **Labelled examples.** Keep a set of documents with the expected category, amount and decision, checked by a person.
   Add edge cases, such as exactly 200 EUR or a taxi at night, and every mistake found later.
2. **Automatic comparison.** On every change of a prompt, schema or model, run the pipeline on this set without the
   cache and list every difference. Explanations are not compared word for word, because their wording changes.
3. **Clear pass criteria.** Amounts must match exactly. No claim that should be rejected or reviewed may become
   approved, because a wrong approval costs money. A person must confirm any other difference before the change is
   accepted.
4. **Repeated runs.** The model can answer differently each time, so run every example several times and mark the
   unstable ones.
5. **Separate checks for each step.** Compare the extracted data, the AI assessment and the final decision separately,
   to see which step got worse. The policy rules already have unit tests that do not need the AI.
6. **Fixed model version.** In production, use a specific model version instead of the `latest` alias, so the model
   cannot change without this check.
