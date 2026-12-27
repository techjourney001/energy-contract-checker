# Contributing

1. Create a branch: `feature/…`, `fix/…`, `docs/…` or `chore/…`.
2. Run the checks. They need Python 3.11, Node 24 and [Tesseract](https://tesseract-ocr.github.io/tessdoc/Installation.html), and no account:
   ```bash
   pip install -e ".[dev]" -r names-model.txt
   ruff check .
   pytest
   python evals/run.py --check
   cd web && npm ci && npm run lint && npm test && npm run build
   ```
3. Open a pull request and merge when CI is green.

`pytest` uses SQLite. To run it on PostgreSQL, as CI also does, set `TEST_DATABASE_URL` to an **empty test database**: the tests delete
everything in it.

After a change to `extraction.py` or the model, run the evaluation with that model too. It shows the estimated cost first and makes
paid calls only with `--yes`.

After a change to `redaction.py`, the contracts in `evals/` are no longer new to the rules. To measure honestly, commit the change
first, then add a new round with other names, wording and layouts in `generate_data.py`, and record its first result in
`evals/results/rounds.json`.

## Work on the interface

Start the API with `DEMO_SIGN_IN=1 uvicorn energy_checker.api:app --reload`, then run `npm run dev` in `web`.

## Diagram

The diagram in the README is a PNG file. To change it, edit its `.mmd` source and export it again:

```bash
npx -p @mermaid-js/mermaid-cli mmdc -i docs/diagrams/architecture.mmd -o docs/diagrams/architecture.png -s 2
```
