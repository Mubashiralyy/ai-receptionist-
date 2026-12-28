# Intent classification and appointment forecasting

## Inspect the active model

Open **ML laboratory → Browse dataset** in the staff workspace. Search by text, select a split or intent, or use **Errors only** to see wrong predictions. Training and validation rows have no test predictions. Each example is synthetic. The [dataset view](screenshots/dataset.png) shows held-out errors.

The API loads the active local estimator and verifies its labeled CSV. It counts examples and runs the classifier on the held-out rows to calculate the report, recall and confusion matrix. It checks these against the training run, then caches the result until the model or dataset file changes. The comparisons with earlier models come from the saved experiment. If the files disagree, the lab reports an error.

Staff predictions and reviewed labels are counted from PostgreSQL for the active version. These actions do not retrain the classifier. Run a new versioned training experiment with separate test material to change the model. Once a compatible trained bundle and matching dataset replace the active files, the next API request picks up the changes. The workspace refreshes every 30 seconds in an active tab.

## Current model · 4.0-a2bc2b79

Version 4 expands the synthetic corpus to 6,522 labeled examples
(5,000 training, 906 validation,
476 held-out test, 140 historical
test) across the same 14 intents, with more Roman Urdu, family/multiple-booking
phrasings and simulated transcription noise. The architecture is unchanged
(TF-IDF word + character features, logistic regression), so it stays light on
an ordinary laptop. Held-out synthetic test accuracy is
430/476 (90.3%), macro F1 90.5%.
Examples are synthetic and same-author, so real-world accuracy will differ;
emergency screening rules still run before the classifier. The weakest class
remains off-topic speech, which the dialogue layer redirects or clarifies.

Reproduce with `.\.venv\Scripts\python.exe -m ml.training.train_v4` from the
repository root. It writes the local bundle `ml/models/intent-v4.joblib`
(not committed) and the report under `ml/evaluation/v4/`; the ML laboratory
then measures the loaded model live. Dataset generation is reproducible with
`python -m ml.training.expand_v4`.

## Previous model · 2.1-dd80cfae

The **MediCare synthetic intent corpus** is an original collection of short, labeled text examples written for this project. Each utterance represents what one caller might say. A contributor assigns one intent before training. The examples were authored by the coding assistant, including English, Roman Urdu, mixed language and simulated transcription mistakes. There was no external dataset download, real call collection, patient export, automatic labeling by a predictor or independent human validation. The same author wrote the evaluation material, so the style may be easier to recognise than real speech.

Open the [complete labeled CSV](../ml/evaluation/v2/labeled_dataset.csv) to see all 1,806 examples. The text column is the model input. The label column is the supervised target. Language, family and split are metadata only. The original 700 examples have intent labels but no individual language tags, so they show “Unmarked (v1)”. Language tags on new records are broad author annotations. Some English-dominant requests include borrowed words.

| Example from the new training data | Intent |
| --- | --- |
| am I too late to cancel this visit | cancel_appointment |
| kal subah ke liye number lagwana hai | book_appointment |
| what is the cardiologist's weekly rota | doctor_availability |
| how much is a review with the same doctor | consultation_fees |

### Dataset and separation

| Partition | Original | Added | Total | Purpose |
| --- | ---: | ---: | ---: | --- |
| Training | 415 | 840 | 1,255 | Fit both TF-IDF vocabularies and the classifier |
| Validation | 145 | 70 | 215 | Choose feature settings and regularisation |
| Original test | 140 | 0 | 140 | Compare against historical results |
| Fresh test | 0 | 196 | 196 | Main v2 report, 14 per class |

The [original split](../ml/evaluation/splits.csv) remains unchanged. Its test partition had already been evaluated before the expansion. New examples add 60 training and five validation requests per intent in [expansion.csv](../ml/datasets/expansion.csv). The [new test set](../ml/datasets/fresh_test.csv) was written separately before fitting v2 and frozen. All rows in a family have a single split. Checks reject duplicate normalised text, conflicting near matches and close matches across splits. They compare text after lowercasing and stripping punctuation, with a sequence similarity threshold of 0.90 and an equal word-set check for phrases with at least three distinct words. A single near pair was already grouped together in v1. These checks cannot exclude every semantic overlap. The [input fingerprints](../ml/evaluation/v2/inputs.json) normalise line endings across machines.

### Measured comparison

| Classifier | Training rows | Fresh accuracy | Fresh macro F1 | Original accuracy |
| --- | ---: | ---: | ---: | ---: |
| Majority class | 1,255 | 7.1% | 1.0% | — |
| Original | 415 | 121/196 · 61.7% | 61.8% | 69/140 · 49.3% |
| More data, unchanged settings | 1,255 | 165/196 · 84.2% | 84.4% | 113/140 · 80.7% |
| Expanded and tuned | 1,255 | 166/196 · 84.7% | 84.7% | 115/140 · 82.1% |

The extra training records contributed 44 additional correct classifications on the fresh test. Tuning added one more. Of the 196 requests, the tuned model fixed 50 earlier errors and introduced five. Compare each column vertically. The two test sets contain different questions.

The training script compared six TF-IDF configurations at four values of C. Validation macro F1 selected a 0.65 multiplier on the word features and 1.0 on the character features, with C = 60 (alpha = 1/60). Validation macro F1 reached 78.4%. The fresh test achieved 119/140 in English and 47/56 in Roman Urdu or mixed language. The original threshold of 0.38 was kept. 19/196 predictions fell below it, and 159/177 above or equal to it were correct. Scores are not calibrated probabilities of real-world correctness. Version 2.1 also tried longer character sequences with binary word counts and a class-balanced variant. The same candidate still won. The accuracy stayed unchanged. During calls, two competing appointment actions within 0.12 of each other trigger clarification. That rule is separate from the classifier score.

The new classifier correctly identified 14/14 fresh emergencies but missed two of ten on the original test. Only 9/14 fresh cancellation requests and 9/14 rescheduling requests were identified correctly. Retain independent emergency screening, identity checks, explicit confirmation and database constraints. A fresh set with a different author and appropriately reviewed, consented, de-identified speech data would provide stronger evidence. The test does not measure transcription, call quality or end-to-end booking accuracy.

[Metrics and configuration](../ml/evaluation/v2/metrics.json) · [Per-class report](../ml/evaluation/v2/classification.txt) · [Paired predictions](../ml/evaluation/v2/predictions.csv) · [Confusion matrix](../ml/evaluation/v2/confusion.png)

### Reproduction

Run `.\.venv\Scripts\python.exe -m ml.training.train` only if the original model is missing, then `.\.venv\Scripts\python.exe -m ml.training.expand` from the repository root. The expansion script retains original artifacts and writes a separate local bundle with the new pipeline and its metrics. Restart the FastAPI process to load it. The health endpoint reports the active version. Keep evaluation separate for the next model version. Re-running on the same examples is a reproducibility check.

## Original model · design

The question is whether a small supervised classifier can identify a caller's administrative intent on an ordinary laptop. The 15 labels cover booking, checking an existing appointment, cancellation, rescheduling, open slots, clinician profiles, specialties, hours, consultation prices, services, location, greetings, staff help, emergencies and other speech. Labels and their wording examples live in [the corpus](../ml/datasets/intents.txt).

The examples were written synthetically for this project. Each header is one intent. Each following line is a family of five related phrases separated by a pipe. There are ten families per intent, with varied phrasing, short answers, errors and Roman Urdu. No real callers or external model labels were used. A hand-written corpus may reflect the author's vocabulary. A balanced class count does not simulate real call frequency.

## How the original training worked

1. Lowercase and normalise punctuation for comparison, remove exact duplicates and join families with string similarity of at least 0.90. There were zero exact duplicates and one detected pair, joined in the same split. Similarity cannot detect every semantic paraphrase.
2. Shuffle whole families within each label using seed 47. Keep [the split file](../ml/evaluation/splits.csv) frozen. There are 415 training, 145 validation and 140 test utterances. Any change to the manifest stops the script. Do not delete it to improve results.
3. Learn vocabularies and weights on training text only. Word unigrams and bigrams encode words and nearby context. Character sequences of 3 to 5 characters inside words provide partial matches for speech errors. Negations are preserved.
4. Fit logistic regression for several regularisation strengths and choose the highest validation macro F1. C values 1, 5, 20 and 60 correspond to alpha = 1/C. C = 5 won. Refit the same training partition and evaluate the frozen test partition. Re-running this version is replication, not a fresh independent test.
5. Compare with a training majority-class dummy model. Keep proposed corrections in PostgreSQL. Only administrators can mark a suggestion reviewed. No automatic training consumes corrections. A new experiment needs review, deduplication, a versioned training corpus and a new unseen test set for independent claims.

## Mathematics to explain in a viva

A document here is one utterance. If a word occurs f times, its sublinear term frequency is 1 + ln(f) for f > 0, otherwise zero. With N training utterances and document frequency df, smoothed inverse document frequency is ln((1 + N)/(1 + df)) + 1. Multiply those weights and normalise each feature block to unit length. Rare terms like “reschedule” usually carry more information than frequent terms like “the”. The two feature blocks are concatenated.

For each intent k the model learns a weight vector w and bias b. It calculates a score z[k] = w[k] · x + b[k] and a softmax probability exp(z[k]) / sum(exp(z[j])). Training reduces negative log probability of the correct class plus a penalty on large weights. Increasing regularisation discourages memorising individual phrases. These probabilities are model scores, with no calibration guarantee.

Precision is correct predictions for a class divided by all predictions of that class. Recall divides by actual examples of that class. F1 is their harmonic mean. Macro F1 gives each class equal weight. Weighted F1 weights by support. Accuracy counts all correct examples. Confusion matrix rows are true labels, columns predicted labels.

## Original model findings

[Measured metrics](../ml/evaluation/metrics.json) and [per-class report](../ml/evaluation/classification.txt) show 69 correct of 140 (49.3%) versus 7.1% for the dummy. Macro and weighted F1 are about 46.6% because the test classes have equal support. The emergency row has only 2 of 10 correct. Availability recall is zero. The test deliberately holds out whole ways of asking, including small groups with vocabulary absent from training.

83 predictions fell below 0.38. On the remaining 57, accuracy was 70.2%. That selective accuracy excludes the hard cases and must be reported with coverage. The score threshold is a project heuristic. The 49.3% score is the original classifier's full result on the original test. Neither the model nor the independent safety patterns are suitable for clinical triage. The receptionist also uses explicit rules, a constrained dialogue, database checks and FAQ retrieval. Those mechanisms are separate from the model metrics.

![Held-out confusion matrix](../ml/evaluation/confusion.png)

## Retrieval and decisions

The local model predicts the intent of a new request. The active workflow handles structured replies such as an ordinal choice or a birth date. Independent emergency detection has priority. Low confidence, negation or incompatible operations can trigger clarification. The call transcript distinguishes a prediction from a different routing decision. The classifier scores above measure labeled text classification, not completed appointments or voice quality.

The small FAQ collection uses cached TF-IDF search against current questions. Verified fees, availability and clinic facts come from PostgreSQL. Deepgram handles conversational wording from the current goal and call context. Verified clinic facts and action results remain fixed. Connection checks, pauses and repeat requests preserve the current workflow step. Browser calls may use Groq for social wording. FastAPI checks the required fields, identity where needed, safety and confirmation before changing an appointment.

## Appointment demand

Open **ML laboratory → Appointment demand** for a seven-day forecast in Pakistan time. The model estimates daily non-cancelled bookings by department. A no-show occupies an appointment, so it counts. The estimate excludes cancelled bookings. It cannot measure unmet requests or reliably predict how many people will actually arrive.

The [39,787-row archive](../ml/datasets/synthetic_appointments.csv) is entirely synthetic. A seeded generator draws bookings from fictional schedules with weekday, seasonal and time-of-day patterns and random variation. The fields are visit date, start time, department, synthetic doctor code, status and split. No patient identifiers are used. These rows stay separate from PostgreSQL. The labels are daily counts aggregated from those rows, including zero for closed dates.

| Chronological split | Days | Rows | Use |
| --- | ---: | ---: | --- |
| Training | 924 | 34,232 | Fit three regressors |
| Validation | 84 | 2,839 | Select by daily mean absolute error |
| Test | 84 | 2,716 | Evaluate the selected frozen model |

Inputs include scheduled slots, weekday, department and annual sine and cosine features. The trainer compares linear regression, random forest and XGBoost. Each prediction is limited by scheduled capacity. The selected XGBoost model had a daily MAE of 3.32, RMSE of 4.42 and R² of 0.907 on the final 84 days. See [scores and daily predictions](../ml/evaluation/demand/metrics.json). These results measure patterns in generated records. Establishing real-world accuracy would require separate, appropriately governed historical data and a new evaluation.

The staff endpoint reads current schedules, breaks and leave from PostgreSQL and counts current non-cancelled bookings separately. Predictions are for the full day, including appointments that may already be scheduled. Avoid adding the two columns together. Busiest start times summarize the training archive. A department absent from training has no forecast. Use **Refresh bookings** after a change.

Run `.\.venv\Scripts\python.exe -m ml.training.demand` to fit from the checked-in CSV. Use `--generate` to regenerate the deterministic archive if missing. The trainer refuses to replace different data. The API verifies the CSV fingerprint before serving a new bundle. No live appointment is created during training.
