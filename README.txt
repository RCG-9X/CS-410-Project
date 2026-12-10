CareerLens
==========

CareerLens helps students discover internships and other early-career opportunities.
The app recommends roles based on a confirmed profile (Push) and lets users search
for roles, topics, employers, locations, and opportunity types (Pull).

Quick start
===========

From the repository root, with Python 3.10 or later:

    python -m pip install -r requirements.txt
    python -m careerlens

Open http://127.0.0.1:8765 in your browser. Keep the terminal running.
If that port is busy, run python -m careerlens --port 8766 and open
http://127.0.0.1:8766 instead. Use python3 if that is your installed command.

For the full experience, configure your own Azure deployment before starting
the app. If you do not have Azure credentials, follow the no-key walkthrough
below. The repository includes the data and scores needed for that walkthrough.

Run without Azure (no API key required)
=====================================

1. Start the app using Quick start. You can leave .env absent.
2. Click "Try a sample profile" to load Alex's fictional profile. Or select
   "Enter details manually" to create your own profile. Example interests are
   "data engineering" and "information retrieval".
3. Review the fields and click "Confirm and see recommendations".
4. Search for "US network internships" or "UK graduate programme". Try
   "View original posting" to visit the source, or "Back to recommendations"
   to return to the recommendations.

The sample profile is prepared in advance. You can edit it and run the same
recommendation, search, and filter functions as with a live AI-generated
profile. After installation, these functions work locally. Visiting external
job postings requires an internet connection. The app can extract text from
uploaded documents locally, but automatic profile drafting from a resume or
self-introduction requires Azure.

Run with Azure (recommended for live profile drafting)
======================================================

Use an Azure OpenAI or Microsoft Foundry deployment that supports Chat
Completions and Structured Outputs. Live profile drafting has been tested with
gpt-5.4-mini on the included fictional resume.

If you do not already have a .env file, copy .env.example to .env in the
repository root. For example, use Copy-Item .env.example .env in PowerShell
or cp .env.example .env on macOS and Linux. Edit the copy using your own values:

    AZURE_OPENAI_ENDPOINT=https://YOUR-RESOURCE.openai.azure.com
    AZURE_OPENAI_API_KEY=YOUR-OWN-API-KEY
    AZURE_OPENAI_DEPLOYMENT=YOUR-DEPLOYMENT-NAME
    AZURE_OPENAI_API_VERSION=
    AZURE_OPENAI_OUTPUT_FORMAT=json_schema

- ENDPOINT: Use the Azure resource base URL or the model inference URL ending
  in /openai/v1/. For a Foundry endpoint, copy the model inference URL from the
  code example, such as https://YOUR-RESOURCE.services.ai.azure.com/openai/v1/.
  The project URL ending in /api/projects/... is for a different API.
- API_KEY: Use a key for the same Azure resource as the endpoint and deployment.
- DEPLOYMENT: Use the exact name of your deployed model in Azure. It may differ
  from the model name.
- API_VERSION: Leave blank for the default v1 API. For a deployment using a
  dated Azure API, specify its supported API version and use the resource URL.
- OUTPUT_FORMAT: Keep json_schema for Structured Outputs. If your deployment
  supports JSON mode only, explicitly switch to json_object. The app validates
  the returned fields locally in both modes.

Keep .env and your key on your own machine. Git ignores .env, and the public
repository ships only .env.example. Restart the server after editing .env.
Existing shell environment variables take precedence over the file.

In the browser, select "Use a résumé" and upload a text-based PDF, DOCX, or
UTF-8 TXT, or paste the resume text. The included examples/student_resume.txt
is available for a test. You can also choose "Introduce yourself". Review the
text, give consent, and click "Draft my profile with AI". Edit or confirm
the resulting profile, then use recommendations and search as described above.
File extraction runs locally and supports files up to 5 MB, PDFs up to 20
pages, and text up to 40,000 characters. Run OCR on scanned PDFs before
uploading them.

How CareerLens works
====================

- Profile. The Python backend extracts document text in memory. With consent,
  Azure receives the text and returns a structured draft with fields such as
  experience, skills, interests, and job preferences. The user reviews the
  draft. On confirmation, local code matches interests and target roles to
  labels and aliases in the 100-topic catalog. Interests get weight 3 and
  target roles get weight 2. A topic matched by both uses the higher weight.
  Skills are recorded separately from interests.
- Corpus. The running app reads 1,126 opportunities from
  data/social_opportunities_2026-12-05/. It joins opportunities.jsonl (posting
  text and source links) with opportunity_topics.jsonl (precomputed topic scores,
  summaries, and structured attributes) by doc_id. The topic catalog and
  geography mapping are also included. The app uses this local snapshot and
  builds an in-memory index. There is no database setup.
- Push recommendations. The app applies the confirmed location and opportunity
  type preferences, then ranks jobs by cosine similarity between the profile
  and job topic vectors. It recommends jobs with positive topic overlap.
- Pull search. The app identifies explicit country, region, and opportunity type
  filters. BM25 (k1=1.2, b=0.75) retrieves text matches. A separate channel uses
  cosine similarity to retrieve topic matches. Weighted reciprocal rank fusion
  combines their rankings.
  The confirmed profile can give already retrieved candidates a small boost.
  The query can also consist entirely of attributes, such as a country and type.
  Search and ranking are computed locally. Postings with empty topic vectors
  remain available via text and attribute search.
- Data handling. The browser uses the confirmed profile in memory and clears
  it on page refresh. The server does not save uploaded resumes or profiles.
  Only text approved by the user is sent to Azure for profile drafting. The
  user can explicitly download their confirmed profile as JSON.

Useful code entry points:
    careerlens/documents.py    Local text extraction
    careerlens/profiling.py    Azure profile drafting, validation, and review
    careerlens/retrieval.py    Profile mapping, BM25, topic recall, and ranking
    careerlens/server.py       Local web server and JSON endpoints
    careerlens/static/         Onboarding, recommendations, and search interface

Verification and evaluation
===========================

Run the local test suite without Azure credentials:

    python -m unittest discover -s tests -v

To reproduce the recorded Precision@K and nDCG@K scores using included labels:

    python -m scripts.evaluate_retrieval score --judgments outputs/retrieval/ai_judgments.json --k 3 5

The included evaluation uses 50 AI-assisted relevance judgments across six
cases. The labels have not been reviewed by people. See
docs/RETRIEVAL_AND_EVALUATION.md for the evaluation procedure and
docs/EXPERIMENT_LOG.md for results and limitations.

The precomputed post scores are already included. For development, use
python scripts/analyze_opportunities.py --dry-run to inspect the job analysis
batch without sending requests. Run it with --limit 10 --workers 1 for a small
live trial, or --all --workers 2 for a full batch. Live batch analysis uses the
same optional Azure settings.
