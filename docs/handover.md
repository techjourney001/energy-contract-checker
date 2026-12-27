# Handover guide

For the team that will run and own the application.

## Daily use

| Task | How |
|---|---|
| Start | `docker compose up --build --detach`, then open http://localhost:8000 |
| Stop | `docker compose down`. The data stays in the `database` volume |
| Back up | `docker compose exec -T database pg_dump -U checker checker > backup.sql` |
| Restore into an empty database | `docker compose stop app`, then `docker compose exec -T database psql -U checker checker < backup.sql` |
| Give a person access | Add `name:role:key` to `API_KEYS` in `.env` and start again. Remove it to withdraw access |
| Turn off the demo people | `DEMO_SIGN_IN=0` in `.env`. Do this before anyone else can reach the server |
| Change the model | Set `LLM_PROVIDER` and the model in `.env`. Add its price to `PRICES` in `config.py`, then run the evaluation |
| Collect approved claims | `GET /api/outbox`. Use `claim_id` as the key, so that a repeated delivery does nothing |

## Every year

| When | What | Where |
|---|---|---|
| After the Budget, and before 1 April | New rates of the Climate Change Levy | `LEVY` in `src/energy_checker/tax.py` |
| Before 1 July 2027 | Does the zero rate of VAT for small use of electricity end as planned? | `ZERO_RATE` in `tax.py` |

After the last known date, the application asks a person to check the tax. It does not guess.

## Where each decision lives

| Decision | File | Owner |
|---|---|---|
| What is hidden, and which words a contract may contain | `src/energy_checker/redaction.py` | Data protection and engineering |
| What counts as a mistake, and what is claimed | `src/energy_checker/bills.py` | Energy team |
| Tax rates and the limits for small use | `src/energy_checker/tax.py` | Finance |
| Text of the claim | `_email` in `src/energy_checker/service.py` | Energy team |
| Instructions for the model | `src/energy_checker/extraction.py` | Engineering |
| Who may approve | `API_KEYS` | Finance |
| Sites, removed meters and billing addresses of suppliers | Tables `meters` and `suppliers`, filled from `data/` at the first start | Energy team |

## If something goes wrong

| Message | Meaning | What to do |
|---|---|---|
| "The daily limit … would be exceeded" | The next call could pass `DAILY_LIMIT_USD` | Wait until the next day (UTC), or raise the limit. Then press the button again |
| "OpenAI: AuthenticationError", or the same for Claude | The key is missing, wrong or withdrawn | Replace it in `.env` and start again |
| "Some values could not be proved with the text" | The model quoted words that are not on the page, or found nothing | Compare the marked values with the original contract |
| "The contract or the bills changed after this was prepared" | A claim no longer agrees with the calculation | Reject the claim and prepare a new one |
| "Bill … is already here with other values" | The supplier has issued the same number again | Ask the supplier which one is valid. Nothing was imported |
| "The chain is broken" | A line of the audit log was edited or removed | Keep the database, stop the application and tell the security team |

## Before real contracts

This version works on simulated data. A real deployment also needs:

1. **Single sign-on** instead of keys, and an amount limit for each approver.
2. **A data protection assessment.** The names of the company and its shops stay visible, and hidden text is not anonymous: with other
   knowledge, a person could still be recognised.
3. **An agreement with the model provider** about region, retention and training.
4. **A test of the redaction on your own contracts.** New layouts were the weak point in every round of the evaluation.
5. **A connector** that sends the approved claims, and one that imports bills each month.
6. **Your own list of sites** with exemptions, mixed use or half-hourly prices.
7. **Audit storage that administrators cannot rewrite.** The hash chain shows an edited line. It cannot show that the newest lines were
   removed by someone with full access to the database.
