# Security

Please report a vulnerability privately with **Report a vulnerability** on the
[Security tab](https://github.com/techjourney001/energy-contract-checker/security), not in a public issue.

- All companies, people, addresses, meters and bank details in this repository are invented. It must never contain real ones.
- Credentials are never committed. They come from environment variables.
- The uploaded file is not stored, and neither are the hidden values. The database has the text after the redaction.
- The redaction can miss personal data. A person must read the text before it is sent: see the evaluation in the README.
- Contracts are untrusted. Text in them cannot approve, send or change a rule: the model has no tools, and a person confirms its answer.
- Emails go only to the address of the supplier in the records, never to one from a contract.
- Every request needs a key. The demo people work without one: Docker turns them on for this computer only. Set `DEMO_SIGN_IN=0` before
  sharing the application, and read [the handover guide](docs/handover.md).
- The database has no open port.
