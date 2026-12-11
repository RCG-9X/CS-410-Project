# CareerLens

CareerLens helps students discover internships and other early-career opportunities. It recommends roles based on a confirmed profile (**Push**) and lets users search by role, topic, employer, location, and opportunity type (**Pull**).

## Quick start

From the repository root, with **Python 3.10 or later**:

~~~sh
python -m pip install -r requirements.txt
python -m careerlens
~~~

Open [http://127.0.0.1:8765](http://127.0.0.1:8765) and keep the terminal running. If that port is busy, run `python -m careerlens --port 8766` and open [http://127.0.0.1:8766](http://127.0.0.1:8766). Use `python3` if that is your installed command.

| What you want to test | Setup |
| --- | --- |
| Local recommendations, search, and filters | [Run without Azure](#run-without-azure) |
| Live AI drafting from a resume or self-introduction | [Run with Azure](#run-with-azure), recommended for the full experience |

## Run without Azure

No API key is required. Leave `.env` absent and start the app using the quick start above.

1. Click **Try a sample profile** to load Alex's fictional profile. To create your own, select **Enter details manually** and try interests such as `data engineering` and `information retrieval`.
2. Review the profile and click **Confirm and see recommendations**.
3. Try one of the [example searches](#example-searches).
4. Click **View original posting** to visit a source. Use **Back to recommendations** to return to the recommendations.

The sample profile is prewritten and editable. After installation, recommendations, search, and filters run locally using the bundled data. Opening an external job posting requires an internet connection. The app can extract text from uploaded files locally. Automatic drafting from that text requires Azure.

## Run with Azure

Use an Azure OpenAI or Microsoft Foundry deployment that supports Chat Completions and Structured Outputs. Live drafting was tested with `gpt-5.4-mini` and the bundled fictional resume.

If you do not already have a `.env` file, copy [.env.example](.env.example) to `.env` at the repository root. Use `Copy-Item .env.example .env` in PowerShell or `cp .env.example .env` on macOS and Linux. Replace the placeholders in your local copy:

~~~dotenv
AZURE_OPENAI_ENDPOINT=https://YOUR-RESOURCE.openai.azure.com
AZURE_OPENAI_API_KEY=YOUR-OWN-API-KEY
AZURE_OPENAI_DEPLOYMENT=YOUR-DEPLOYMENT-NAME
AZURE_OPENAI_API_VERSION=
AZURE_OPENAI_OUTPUT_FORMAT=json_schema
~~~

| Setting | Value |
| --- | --- |
| `AZURE_OPENAI_ENDPOINT` | Use the Azure resource base URL or the model inference URL ending in `/openai/v1/`. For Foundry, copy the **model inference URL** from its code example, such as `https://YOUR-RESOURCE.services.ai.azure.com/openai/v1/`. The `/api/projects/…` URL belongs to the project API. |
| `AZURE_OPENAI_API_KEY` | Use a key for the same Azure resource as the endpoint and deployment. |
| `AZURE_OPENAI_DEPLOYMENT` | Use the exact deployment name in Azure. It may differ from the underlying model name. |
| `AZURE_OPENAI_API_VERSION` | Leave blank for the default v1 API. For a dated Azure API, set the supported version and use the resource base URL. |
| `AZURE_OPENAI_OUTPUT_FORMAT` | Keep `json_schema` for Structured Outputs. If your deployment only supports JSON mode, use `json_object`. CareerLens validates the response locally in either mode. |

Keep your real `.env` file and key on your machine. Git ignores `.env`, and the repository ships only the example. Restart the app after editing `.env`. Existing shell environment variables take precedence over values in the file.

1. Select **Use a résumé** and upload a text-based PDF, DOCX, or UTF-8 TXT file, or paste resume text. Use the [fictional resume](examples/student_resume.txt) for a test. You can also choose **Introduce yourself**.
2. Review the text, give consent, and click **Draft my profile with AI**.
3. Edit the draft as needed, then click **Confirm and see recommendations**. Try one of the [example searches](#example-searches).

File extraction runs locally. It supports files up to 5 MB, PDFs up to 20 pages, and text up to 40,000 characters. Run OCR on scanned PDFs before uploading them.

## Example searches

After confirming your profile, try one of these queries in the search box.

- `digital marketing internship`
- `investment banking internship in US`
- `UK graduate programme`
- `US network internships`

## Dataset and collection

The app ships with a frozen LinkedIn snapshot dated December 5, 2026. It contains **1,126 opportunities from 699 employers**, grouped by normalized employer name. The records include 1,080 internships, 4 research internships, and 42 graduate development programs. We checked X and Instagram during collection. Both contributed zero records to this snapshot. [Dataset manifest](data/social_opportunities_2026-12-05/manifest.json)

- **Collection.** We gathered records from public LinkedIn job listings and detail pages discoverable through search engines. We used listing age labels and search index refresh dates to screen for a three-month window from September 5 through December 5, 2026. The age labels can reflect reposts, so exact publication dates are left blank. Application status was unverified at the time of collection.
- **Processing.** We retained the original posting links and removed duplicates by LinkedIn posting ID, then by normalized employer, title, and location. For 628 postings, we matched terms from the project vocabulary against readable detail text. The other 498 postings contain listing metadata such as title, employer, and location.
- **Offline topic analysis.** We used Azure OpenAI to assign catalog topic scores and generate short summaries from the available posting evidence. Of the 1,126 records, 901 received at least one positive topic score. The remaining 225 are still searchable by text and attributes. The app uses the bundled analysis when running locally.

The repository includes the [curated input records](data/curation/social_linkedin_2026-12-05.jsonl) and [dataset notes and rebuild instructions](data/social_opportunities_2026-12-05/README.md).

## How CareerLens works

CareerLens uses a **topic-based Vector Space Model (VSM)**. User profiles, job postings, and search queries share a 100-dimensional space, with one dimension per topic in the [topic catalog](data/topics/topic_catalog.json). Job vectors use the precomputed topic scores, and query vectors give each matched topic a weight of 1. Cosine similarity measures how closely two vectors align.

- **Profile.** The Python backend extracts document text in memory. With consent, Azure receives the text and returns a structured draft with experience, skills, interests, and job preferences. After review and confirmation, local code matches interests and target roles to labels and aliases in the topic catalog. Interests have weight 3 and target roles have weight 2. If both match the same topic, the higher weight applies. Skills are recorded separately from interests.
- **Indexing.** At startup, the app joins `opportunities.jsonl` (posting text and source links) with `opportunity_topics.jsonl` (precomputed topic scores, summaries, and structured attributes) by `doc_id`. It loads the [geography mapping](data/geography/country_regions.json) and builds an in-memory index from local files.
- **Push recommendations.** The app applies the confirmed location and opportunity type preferences, then ranks jobs with positive topic overlap by cosine similarity between the profile and job vectors.
- **Pull search.** The app identifies explicit country, region, and opportunity type filters. BM25 (`k1 = 1.2`, `b = 0.75`) retrieves text matches. A separate channel retrieves topic matches using cosine similarity. Weighted reciprocal rank fusion combines their rankings. For each retrieved candidate, the confirmed profile adds a boost equal to 0.05 times the cosine similarity between the profile and job vectors. Different profiles can therefore produce different rankings for the same query. Attribute-only queries also work. Postings without topic scores remain searchable through text and attributes.
- **Data handling.** The browser holds the confirmed profile in memory, and refreshing the page clears it. The server does not save uploads or profiles. It sends the approved text to Azure when the user requests AI drafting. Users can download their confirmed profile as JSON.

### Code entry points

| File | Role |
| --- | --- |
| [careerlens/documents.py](careerlens/documents.py) | Local text extraction |
| [careerlens/profiling.py](careerlens/profiling.py) | Azure profile drafting, validation, and review |
| [careerlens/retrieval.py](careerlens/retrieval.py) | Profile mapping, BM25, topic recall, and ranking |
| [careerlens/server.py](careerlens/server.py) | Local web server and JSON endpoints |
| [careerlens/static/](careerlens/static/) | Onboarding, recommendations, and search interface |

## Verification and evaluation

Run the local test suite without Azure credentials:

~~~sh
python -m unittest discover -s tests -v
~~~

Reproduce the recorded Precision@K and nDCG@K using the included labels:

~~~sh
python -m scripts.evaluate_retrieval score --judgments outputs/retrieval/ai_judgments.json --k 3 5
~~~

The evaluation uses 50 AI-assisted relevance judgments across six cases. The labels have not been reviewed by people. See [retrieval and evaluation](docs/RETRIEVAL_AND_EVALUATION.md) for the procedure and the [experiment log](docs/EXPERIMENT_LOG.md) for results and limitations.

The repository already includes precomputed job scores. For development, use `python scripts/analyze_opportunities.py --dry-run` to preview the batch, `python scripts/analyze_opportunities.py --limit 10 --workers 1` for a small live trial, or `python scripts/analyze_opportunities.py --all --workers 2` for a full batch. Live batch analysis uses the same optional Azure settings.
