# Energy Contract Checker

**Finds the mistakes on business energy bills: AI reads the contract, rules calculate every bill again, and a person approves the claim.**
Personal data is hidden on your own server first, and a person sees the exact text before it goes to the AI. All data is simulated.

[![CI](https://github.com/techjourney001/energy-contract-checker/actions/workflows/ci.yml/badge.svg)](https://github.com/techjourney001/energy-contract-checker/actions/workflows/ci.yml) [![License: MIT](https://img.shields.io/badge/License-MIT-green.svg)](LICENSE)

![Python](https://img.shields.io/badge/Python-3776AB?style=for-the-badge&logo=python&logoColor=white)
![TypeScript](https://img.shields.io/badge/TypeScript-3178C6?style=for-the-badge&logo=typescript&logoColor=white)
![React](https://img.shields.io/badge/React-20232A?style=for-the-badge&logo=react&logoColor=61DAFB)
![OpenAI](https://img.shields.io/badge/OpenAI-412991?style=for-the-badge)
![Claude](https://img.shields.io/badge/Claude-D97757?style=for-the-badge)
![Presidio](https://img.shields.io/badge/Presidio-5E5E5E?style=for-the-badge)
![spaCy](https://img.shields.io/badge/spaCy-09A3D5?style=for-the-badge&logo=spacy&logoColor=white)
![FastAPI](https://img.shields.io/badge/FastAPI-009688?style=for-the-badge&logo=fastapi&logoColor=white)
![PostgreSQL](https://img.shields.io/badge/PostgreSQL-4169E1?style=for-the-badge&logo=postgresql&logoColor=white)
![Docker](https://img.shields.io/badge/Docker-2496ED?style=for-the-badge&logo=docker&logoColor=white)

> Inspired by my professional experience in consultancy.
> No real company, supplier, contract or customer data is used.

## Highlights

| | |
|---|---|
| **Personal data is hidden first** | Names, addresses, phone numbers and bank details become codes such as `[PERSON_1]`. The original file is not kept. |
| **The miss rate is published** | No tool finds everything. I tested on four rounds of new contracts, and the [results](#1-how-much-personal-data-is-missed) include what was missed. |
| **A person releases the text** | Nothing goes to the AI before somebody has seen it, with doubtful words marked. |
| **Every value has a proof** | The AI gives the page and the words for each price and date. Code compares them, and a person confirms once for each contract. |
| **AI never calculates money** | Rules calculate each bill from the readings, the contract and the tax rates. The corrections add up to the exact difference. |
| **Scans work too** | Contracts without text are read with OCR on your own server. |
| **Claims under control** | Another person approves each claim, and the database allows each bill in one claim only. |
| **Ready to hand over** | One command to start, and a [handover guide](docs/handover.md) for the team that takes it on. |

![A scanned contract before it is sent: personal data is replaced by codes](docs/screenshots/preview.png)

## Try it in five minutes

```bash
docker compose up --build
```

Open http://localhost:8000. No account is needed: without a key, free offline rules read the sample contracts, and nothing is sent.
The first build downloads about 1 GB, mostly the language model that finds names.

1. Choose **Ana, analyst**. Take the simulated contract **C04.pdf**, a scan, and choose **Read it**.
2. Look at the text. Personal data is hidden, and prices and meter numbers are not. Choose **Nothing personal is left, read the terms**.
3. Compare the values with their quotes, and choose **These terms are right**.
4. Under **Bills**, choose **Use the simulated bills**. Open *How the amount was calculated* on one of them.
5. Go back to the contract and choose **Prepare a claim**. Ana cannot approve it.
6. Choose **Change person**, then **Ben, approver**, and approve it under **Claims**.

To use a real model, copy `.env.example` to `.env` and add an OpenAI key. For Claude, add its key and set `LLM_PROVIDER=claude`.

<details>
<summary>Without Docker (Python 3.11, Node 24 and Tesseract)</summary>

```bash
pip install -e ".[dev]" -r names-model.txt
cd web && npm ci && npm run build && cd ..
DEMO_SIGN_IN=1 uvicorn energy_checker.api:app
```

This uses SQLite. In PowerShell, set the variable first: `$env:DEMO_SIGN_IN = "1"`. Only Docker Compose reads the `.env` file.

</details>

## The business problem

A company with many shops has a contract for each group of meters and a bill for each meter every month. The agreed prices are in PDF files,
some of them scanned. Nobody has the time to compare them with every bill. So these mistakes are paid:

| On the bill | How it is found |
|---|---|
| Wrong unit rate or standing charge | Compared with the confirmed contract |
| Usage that does not fit the readings, or a reading that was billed before | Calculated again, for gas with the calorific value |
| Too many days, or a wrong total | Calculated again |
| Wrong Climate Change Levy or VAT | Rates by date, and the limits for small use |
| The same period twice, or a meter that was removed | Compared with earlier bills and the list of meters |
| **To check by hand:** overlaps, gaps, energy used more than 12 months ago (micro businesses), a tax change inside the period | The rules explain the problem and do not guess an amount |
| **Advice:** the contract has ended and the price is higher | Shown with its cost. The contract page also gives the last day for notice |

![Bills with findings, and the calculation of one amount](docs/screenshots/bills.png)

## From problem to handover

| Step | What I did | Where |
|---|---|---|
| **Discover** | Described the people, the scope and how a pilot is judged | [Discovery brief](docs/discovery.md) |
| **Build** | Wrote the redaction and the bill rules before any call to a model | `src/energy_checker/` |
| **Attack** | Wrote new contracts that the rules had never seen. The first design left 25% of the personal values visible, so I changed it | [Rounds](#1-how-much-personal-data-is-missed) |
| **Evaluate** | Measured the redaction, the reading and the bill checks separately | `evals/` |
| **Ship** | A React interface, PostgreSQL, one Docker command, and CI that tests both databases | `web/`, `docker-compose.yml`, `ci.yml` |
| **Hand over** | Daily tasks, yearly tax updates, error messages, and what production still needs | [Handover guide](docs/handover.md) |

## Architecture

<img src="docs/diagrams/architecture.png" width="560" alt="Architecture: the text is read and redacted on your own server, a person releases it, AI copies the terms, code checks the quotes, a person confirms, rules calculate the bills, another person approves the claim">

## Design decisions

| Decision | Why | What it costs |
|---|---|---|
| No agent | Every contract and bill needs the same steps in the same order. An agent would add cost and risk, and nothing that a function call cannot do | New kinds of work need new code |
| Hide everything that a contract does not explain | A list of things to hide failed on new layouts. Prices, dates and meter numbers do not need the rest | Some harmless words are hidden too |
| A person sees the text before it is sent | The redaction still misses some values | Reading time for each contract |
| The model copies, it does not decide | A wrong price would make every bill wrong. A quote can be checked in seconds | A person confirms each contract once |
| Corrections one after the other | Each amount is what one mistake costs, and nothing is counted twice | The order of the corrections matters for the parts, not for the total |
| Results are calculated when they are needed | They are never out of date after a new contract or bill | Slower with very many bills. Then results need to be stored |
| The claim email is a template | A supplier will check every figure in it | It sounds less personal |

## Evaluation

`python evals/run.py` measures three things.

### 1. How much personal data is missed?

I wrote the rules with 12 sample contracts. After each change I wrote 12 new contracts with other names, wording and layouts, and measured
**before** I looked at them. Values are names, addresses, phone numbers, emails, bank details and dates of birth.

| Round | Still visible at the first test | What was missed | What I changed |
|---|---|---|---|
| 1 | 0 of 135, but 8 needed values were hidden | Meter numbers in groups, some supplier names | Rules for meter numbers |
| 2 | **33 of 130** | Names in capital letters, names such as "Joy Price", account numbers without a label | More general rules, and marks for the person |
| 3 | **22 of 136** | Phone numbers with dots, address blocks, uncommon names | A new principle: hide what the words of a contract do not explain |
| 4 | **11 of 136 (8%)** | All 11 in a web form that was filled in with small letters | Nothing. This is the version in this repository |

For comparison, Presidio with only its own rules leaves 54 of 136 values visible in round 4, and also hides 88 values that the model needs,
such as meter numbers and dates. A small part of this is unfair to Presidio: it checks that an email domain exists, and simulated addresses
end in `.example`. The yellow marks did not help in round 4: none of the 11 values had one.

What this means: **expect that a new layout still shows some personal data.** This is why a person reads the text before it is sent, and why
a pilot must measure this on real contracts first.

### 2. How well are the terms read?

Each contract has 10 values on average, such as supplier, dates, prices and meter numbers. The model gets the text after the redaction.

| Model | 12 samples | 48 contracts from the four rounds | Cost |
|---|---|---|---|
| Offline rules | 120 of 120 | 231 of 480 | $0 |
| **OpenAI `gpt-6.1-terra`** | **120 of 120** | **478 of 480** | **$0.21** |
| Claude `claude-opus-5-6` | Not run yet | | |

With OpenAI, a contract costs about $0.004 and takes 5 seconds (median). All prices, dates and meter numbers were right. The two missing
values are notice periods: the model left them empty, and the page asks the person to fill them in. No wrong value was given.
The offline rules know only the wording of the sample contracts. Their low score on new contracts shows why a language model is needed.

This is the third run. The first one read 581 of 600 values correctly. Reading every answer, not only the score, showed three problems:

- 11 contract numbers were left empty, because the contract called them "Our ref." or "quote_id". The instructions now name such words.
- Six supplier names ended with the full stop of the sentence. The claim would not have found the supplier in the records.
- **35 right values had a warning.** My checks did not understand `0.2851` in a column with GBP/kWh, or `[ ] Yes [X] No`. People stop reading
  warnings that are usually wrong. Now there are none.

The instructions and checks were improved with these contracts, so expect a lower score on real ones. The first run is a fairer estimate.

### 3. Are the mistakes on the bills found?

| 161 simulated bills for the 12 samples | |
|---|---|
| Bills with a mistake or a question | 39 |
| Found, with the right amount | 39 of 39 |
| False alarms | 0 |
| Can be claimed back | £52,472.87. One misread meter causes £40,860.88 of it |

The generator calculates the right answers with its own code, without the checker. But I wrote both, so this shows that the rules are
implemented correctly, not that they cover every mistake of a real supplier.

## Connect other systems

Give each person or system a key in `.env`, for example `API_KEYS=Ana:analyst:<key>,Ben:approver:<key>`.
The documentation of the REST API is at http://localhost:8000/docs.

```bash
curl -H "Authorization: Bearer <key>" -F file=@data/contracts/C01.pdf http://localhost:8000/api/contracts
curl -H "Authorization: Bearer <key>" -F file=@data/bills.csv http://localhost:8000/api/bills
```

Approved emails wait at `GET /api/outbox`, with the id of the claim. In this demo nothing leaves the application.

## Swap a platform

| Layer | Used here | Can switch to | How | Status |
|---|---|---|---|---|
| Language model | OpenAI, or the offline rules without a key | Claude | `LLM_PROVIDER` in `.env` | OpenAI evaluated. Claude tested against a local server |
| Another model | – | Any provider with structured output, also on your own server | One class with one method in `llm.py` | Interface ready |
| Name finder | spaCy `en_core_web_lg` | Another spaCy model | `NAME_MODEL` | Not tested |
| Database | PostgreSQL in Docker | SQLite | `DATABASE_URL` | Same tests on both |
| Cloud database | – | Any managed PostgreSQL | `DATABASE_URL` | Not tested |
| User interface | React | Any front end | REST API in `api.py` | Tested |
| Mail system | Outbox | Any system with an API | Read `GET /api/outbox` | Interface ready |

## Project structure

```
src/energy_checker/
  reading.py         PDF text, or OCR for scans
  redaction.py       hides personal data
  extraction.py      asks the model, and checks each value with its quote
  schemas.py         what the model must return
  bills.py           calculates each bill again
  tax.py             levy and VAT rates, with their sources
  meters.py          meter numbers and their check digit
  service.py         upload, confirm, claim, approve: every write
  store.py           tables, transactions and audit log
  llm.py, offline.py OpenAI and Claude, or free rules
  api.py             REST API
  generate_data.py   writes all simulated data
web/src/             React and TypeScript interface
evals/               evaluation, rounds of new contracts and recorded results
docs/                discovery brief, handover guide
tests/               111 Python tests, no account needed
data/                simulated contracts, bills and meters
```

## Known limits

- The redaction misses some personal data, above all text in small letters. It also leaves company names and first names that are common
  contract words, such as "Bill", if it does not recognise the full name.
- All contracts are simulated, short and cleaner than real ones, and I wrote both the contracts and the rules.
- Fixed prices only: no day and night rates, half-hourly meters or index-linked prices. Great Britain only.
- Bills are imported as a CSV file, not read from PDF.
- The tax rules cover the normal rates and small use, not exemptions or mixed use. This is not tax or legal advice.

The [handover guide](docs/handover.md) lists what a deployment with real contracts also needs.
See also [CONTRIBUTING](CONTRIBUTING.md) and [SECURITY](SECURITY.md).

## Sources

Tax and billing rules, read on 27 December 2026: [Climate Change Levy rates](https://www.gov.uk/guidance/climate-change-levy-rates),
[VAT on fuel and power](https://www.gov.uk/guidance/vat-on-fuel-and-power-notice-70119),
[gas meter readings and bill calculation](https://www.gov.uk/guidance/gas-meter-readings-and-bill-calculation).
The redaction builds on [Presidio](https://github.com/microsoft/presidio) and [spaCy](https://spacy.io).
