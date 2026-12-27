# Discovery brief

What the application is for, who it is for and how a pilot would show that it works.
The company in this brief is fictional. The problems come from my professional experience.

## People

| Person | Needs | What the application does |
|---|---|---|
| Energy analyst | To check every bill, not only the large ones | Calculates each bill again and explains each difference |
| Procurement | To know when a contract ends, before the price goes up | Shows the last day to give notice, and what an ended contract costs |
| Approver | To see what will be sent to a supplier, and why | One claim with the bills, the reasons and the email |
| Data protection officer | To know which personal data leaves the company | The text is shown before it is sent, and the evaluation says how much is missed |
| Audit | To see who confirmed and who approved | An audit log that shows if a line was edited |

## Scope

| In | Out, and why |
|---|---|
| Contracts for electricity and gas in Great Britain, as PDF or scan | Northern Ireland: other rules for tax and meters |
| Fixed prices: one unit rate and one standing charge for each meter | Day and night rates, half-hourly and index-linked prices: they need more data than the bill contains |
| Bills as a CSV export | Bills as PDF: most suppliers offer an export for business customers, and reading them adds a new source of mistakes |
| A claim that a person approves | Sending it: the connector to the mail system belongs to the customer's project |

## Questions for the first week with a customer

1. How many contracts, meters and bills are there, and who checks them today?
2. Which mistakes were found in the last year, and how much money came back?
3. In which form do bills arrive, and which fields does the export have?
4. May the text of a contract go to a model provider if personal data is hidden? Who decides that?
5. Which sites are exempt from the Climate Change Levy, or have mixed use? The rules here do not know them.
6. Who may send a claim to a supplier?

## How a pilot is judged

Agree the targets with the customer before the pilot. Nothing below has been measured with real users yet.

| Measure | How |
|---|---|
| Personal data that is still visible | Two people read the hidden text of 50 real contracts and count |
| Terms that the analyst corrects | Recorded in the audit log at each confirmation |
| Mistakes on bills | An analyst checks a sample by hand: found, missed and false alarms |
| Money that suppliers pay back | Not what was claimed, but what was accepted |
| Time for each contract and each bill | The same analysts, with and without the application |

**Stop the pilot** if people release texts without reading them. The preview is the last control for personal data.
