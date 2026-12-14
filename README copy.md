# M-PHISH dual-head CNN · local research build

**14 December 2026.** This follow-up to 0.4.0 estimates the phishing label of an address. The model cleared the requested 92% accuracy and recall on the primary offline test when published page measurements were available. It remains excluded from risk scores, warnings and actions. The original release archive is unchanged.

## Primary evaluation

The test covers 27,521 hostnames from domain groups outside the previous 20,000-host experiment. It contains 9,397 phishing and 18,124 legitimate observations. Both CNN branches scored all 27,521. No thresholds were adjusted using test labels.

| Inputs and model | Accuracy | Phishing recall | Precision | False-positive rate |
| --- | ---: | ---: | ---: | ---: |
| Character CNN with 10 page measurements | **98.89%** | **98.51%** | 98.25% | 0.91% |
| Character CNN with hostname n-grams, no page | 82.03% | 81.07% | 70.64% | 17.47% |
| Logistic regression with page measurements alone | 96.98% | 96.06% | 95.15% | 2.54% |

The page-assisted CNN detected 9,257 phishing examples and missed 140. It flagged 165 legitimate examples and correctly classified 17,959. Row-level Wilson 95% intervals span 98.76–99.01% for accuracy and 98.24–98.74% for recall. Domain or template correlations can make these intervals optimistic. Across all 33,382 held-out hosts, including prior test groups, accuracy reached 99.01% and recall reached 98.89%. The full test and primary subset overlap.

**Release decision — research only.** The upper 95% false-positive bound was 1.06%, above the project's 1% limit. The page-only baseline shows that the dataset makes page structure highly predictive. With three or more images, stylesheets and scripts combined, the CNN detected only 1,079 of 1,218 phishing cases (88.59% recall). Among the remaining 8,214 sparse pages there were only 35 legitimate pages, of which 11 were flagged. These results cannot establish performance on live websites.

For the hostname-only branch the best validation accuracy across thresholds was 87.51%. Requiring at least 92% validation recall reduced the best possible validation accuracy to 71.31%. The research threshold balances accuracy and recall. Applying the separate strict validation-selected threshold to the primary test gave 86.33% accuracy and 61.75% recall. This fallback cannot meet both user targets.

## Data and evaluation design

Source material comes from [Prasad and Chandra, PhiUSIIL Phishing URL Dataset, UCI, 2024](https://archive.ics.uci.edu/dataset/967/phiusiil+phishing+url+dataset), DOI 10.24432/C5Z90W, [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). No source URLs were visited. The ZIP omits raw rows and per-host records.

Of 235,795 published rows, 219,036 unique normalized hostnames remained after filtering, deduplication and removal of 58 conflicting hosts. We kept the first observation for each retained host and mapped source label 0 to positive class 1 (phishing). Private-aware registrable domains form 197,650 groups. The previous split was reconstructed by hash. Each group belongs to just one partition. The training, calibration, validation and test sizes were 121,257, 33,185, 31,212 and 33,382 respectively.

The shared CNN uses character and domain-role embeddings, three masked convolutions with dilations 1, 2 and 4, residual connections and pooled hostname features. Training used 32,906 neural parameters and ten CPU epochs. The lowest combined validation loss selected epoch 10. The hostname-only branch adds 262,144 linear weights for hashed one- to five-character n-grams. The page branch combines the shared CNN representation with ten capped and log-transformed structural measurements. The model excludes paths, queries, scheme, a leading www., dataset filenames and dataset-derived similarity or reputation scores.

The calibration partition fits logistic mappings. Validation selects the operating point that maximizes recall within the strict confidence limits when it also meets both requested metrics. Otherwise it maximizes the smaller of accuracy and recall for research. The exported JSON was checked using NumPy against the PyTorch reference over all 33,382 test hosts for each branch. Zero decisions differed. The maximum absolute probability difference was below 0.00000034.

The offline benchmark uses the authors' measurements, which may describe a specific path. The application sees an origin and parses passive HTML. Live extraction agreement, collection coverage, temporal generalization and campaign separation are unverified. Missing, partial, client-supplied or cross-host page evidence selects the hostname-only branch. Page measurements are discarded after inference. The browser's initial local check does not run this CNN.

## Local use

Use the updated source tree and the project's development dependencies. From the repository root, install dependencies before starting the API or dashboard. On Windows, stop a web development server you own with Ctrl+C before running `npm --prefix web ci`; the running Next.js process can lock its native SWC file and make the install fail with `EPERM`.

```powershell
.\.venv\Scripts\python.exe -m pip install -r backend\requirements-dev.lock -r backend\requirements-cnn.lock
npm --prefix web ci
npm --prefix extension ci
```

In the API terminal, set these PowerShell variables before starting or restarting the development API. Its spawned SQLite worker inherits them; changing variables does not update an already-running process.

```powershell
$env:ML_CNN_ARTIFACT_PATH = "$PWD\artifacts\cnn\url_cnn.json"
$env:ML_CNN_ARTIFACT_SHA256 = "63368b16c66ad06bfba73b3f027495257dcd7eb992132a29c6021ca8457eebcf"
$env:ML_CNN_ALLOW_UNGATED = "true"
$env:ML_RESEARCH_RESULTS = "$PWD\artifacts\cnn\results.json"
.\.venv\Scripts\python.exe -m alembic -c backend/alembic.ini upgrade head
.\.venv\Scripts\python.exe -m uvicorn backend.app.main:app --host 127.0.0.1 --port 8000 --no-access-log
```

Run `npm --prefix web run dev` in another terminal. Sign in and open [Research](http://localhost:3000/research) for the comparison. Use [Demo](http://localhost:3000/demo) and **View technical details** for a fixture with page measurements. A local investigation without an isolated collector exercises the hostname fallback. The artifact is refused in staging and production. Remove the four environment variables and restart to disable the experiment.

If `npm ci` reports `EPERM` while unlinking `next-swc.win32-x64-msvc.node`, stop the Next.js server that is using that file, then rerun the install; do not delete `node_modules` while the server is running. If Uvicorn reports `[WinError 10048]` on port 8000, an API already owns that port. Check `http://127.0.0.1:8000/api/v1/ready` and reuse that API if appropriate rather than launching a duplicate. To use the CNN settings, restart the API you control after setting the variables above.

## Reproduce offline

Use Python 3.12 on Windows and a fresh output path for each run. Download the published CSV from the UCI link above, extract it and supply its path in the first command after installation. The preparation step checks the pinned SHA-256. Local inference requires the regular backend runtime only.

```powershell
python -m pip install -r backend/requirements-dev.lock -r backend/requirements-cnn.lock
python -m research.hostname_cnn.dual_data .test-tmp/aegis-uci/PhiUSIIL_Phishing_URL_Dataset.csv .test-tmp/repro-data
python -m research.hostname_cnn.dual_train .test-tmp/repro-data .test-tmp/repro-cnn
python -m research.hostname_cnn.dual_select .test-tmp/repro-data .test-tmp/repro-cnn
python -m research.hostname_cnn.dual_evaluate .test-tmp/repro-data .test-tmp/repro-cnn .test-tmp/repro-eval
python -m research.hostname_cnn.dual_manifest .test-tmp/repro-eval
```

[Model contract and measured resources](model-manifest-v1.json) · [Partitions](manifest.json) · [History](history.json) · [Threshold selection](selection.json) · [Full results](results.json) · [Model weights](url_cnn.json) · [Browser verification](dashboard-integration.json) · [Desktop](screens/evaluation.png) · [Mobile](screens/evaluation-mobile.png)
