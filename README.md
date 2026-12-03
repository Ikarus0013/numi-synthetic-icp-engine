# Numi Synthetic ICP Engine

The day-1 prediction engine behind [Numi](https://numigtm.com): score a go-to-market motion against a synthetic ideal customer profile before you spend a euro on it. Probability-of-acceptance (PoA) scoring, persona simulation, channel calibration, funnel math, and campaign rewriting, served as a FastAPI app with a static frontend.

Numi the company has shut down. This repo is a snapshot of the engine, published as open source under the MIT license. The full story is at [numigtm.com](https://numigtm.com).

## What it does

- Simulates buyer personas for an ICP and scores outreach against them (PoA scoring)
- Calibrates channel weights from real funnel outcomes
- Generates and rewrites campaign copy against the simulated personas
- Pulls real-world signals via integrations (HubSpot, Google Search Console, LinkedIn)

## Stack

- Python, FastAPI, Pydantic
- Anthropic Claude API for generation and simulation
- Plain HTML/CSS frontend in `static/`

## Run it

```bash
pip install -r requirements.txt
export CLAUDE_API_KEY=...   # Anthropic API key
uvicorn main:app --reload
```

Then open http://localhost:8000.

## Notes on this snapshot

Published with fresh history. Internal infrastructure references and private data were removed; integration modules expect your own API credentials via environment variables.

## License

MIT, see [LICENSE](LICENSE).
