"""MVP layer on top of the sealed POC.

The POC (systems A-D in pipeline/) is frozen at G3 and stays exactly as signed off. Everything the MVP
adds lives here and is reached only through the /v2 endpoints (api/mvp_router.py):

    terms.py       client-defined sensitive terms (config file or admin screen)
    global_rules   US/UK formats and wider partial-number phrasing (detect.py)
    detect.py      the MVP detector: POC hybrid + global formats + custom terms
    documents.py   text out of PDF, Word, Excel, CSV and plain text, page by page
    tasks.py       what the AI is asked to do: sentiment, ask a question, draft an email, summarise ...
    sentiment.py   the sentiment answer format, its validation and a simple word-list baseline
    guardrails.py  checks before sending and on the AI's answer
    trust.py       the per-request trust report (the checklist shown in the UI)
    service.py     one request end to end: detect, mask, check, send, check the answer, restore
    batch.py       many reviews at once, with a summary
"""
