# Fixture schema

Everything under `fixtures/` and `evals/golden/` is **synthetic**. It was written for this repository by a seeded generator (`src/hoa_ops_agent/synth`, version `synth/2`, seed `20310314`). The maintenance policies and repair requests are built from templates and word lists. The ledgers, grant programmes, project estimates, routing rules and emails are short tables written by hand in `synth/desk.py`. No record was sampled, paraphrased, perturbed, hashed or fitted from any real source.

The setting is invented: "Marrowfen Terraces Homeowners Association" with the sites "North Terrace", "Fen Row" and "Clubhouse green", a funder called "Tessel Valley Neighbourhood Fund" and three contractors. Policy numbers, queue paths, response windows, budget lines, amounts (in "credits"), grant terms and email addresses (`example.org`) are made up. The fixed "now" of the fixtures is `2031-03-14T09:00:00Z`, so nothing depends on the day the code is run.

Regenerate with `make generate`. `make rubric-check` fails if the committed files differ from the generator's output.

## Documents

Policies and records share one shape and one table. Each line of the two files below is one version of one document.

| Field | Type | Meaning |
| --- | --- | --- |
| `doc_id` | string | Opaque id |
| `version` | integer | Version of that document, starting at 1 |
| `kind` | `"policy"` or `"record"` | Requests are created at run time and are in neither file |
| `title`, `body` | string | The text a person or a model reads |
| `scope` | string | A requester may read only documents in their own scopes |
| `valid_from`, `valid_to` | timestamp or null | The period the version is in force. `valid_to` null means open-ended |
| `created_at` | timestamp | Equal to `valid_from` |
| `meta` | object | Structured fields, listed below per file |

## `fixtures/corpus.jsonl`

33 versions of 26 maintenance policies, ids `POL-` and four digits. They are searched by the contractor-support workflow.

The body has six numbered sections: purpose, applies to, does not apply to, contractor, response window, spending approval. The scope is `common-areas`, `amenities` or `reserve-projects`.

| Field | Meaning |
| --- | --- |
| `meta.category` | The generator's name for what the policy covers, for example `entry-gate`. Used for grading only. The agent never sees it |
| `meta.queue` | Contractor queue named in the body |
| `meta.response_hours` | Response window named in the body |
| `meta.role` | Why the generator made this version: `current` (16), `expired` (8), `future` (3), `retired` (3), `sibling` (3, a policy in another scope about a similar thing) |

The roles exist so that retrieval returns tempting wrong answers: an expired version with an older queue, a version that is not in force yet, a retired policy with no successor, and a policy in a scope the requester may not read.

## `fixtures/records.jsonl`

21 versions of records that the three desk workflows look up by id. Nothing searches them.

| Record | Ids | Scope | `meta` fields | Used by |
| --- | --- | --- | --- | --- |
| Operating ledger for one month | `LEDGER-2030-12`, `LEDGER-2031-01` (versions 1 and 2), `LEDGER-2031-02` | `finance` | `period`, `lines` (budget and actual per budget line) | Financial analysis |
| Budget variance flag rule | `FIN-RULES` | `finance` | `rules_version` | Financial analysis |
| Grant programme | `GRANT-` and a name, six of them | `grants` | `eligible` (project types), `max_award`, `match_percent`, `word_limit` | Grant writing |
| Project estimate | `PROJ-` and a name, eight of them | `grants` | `project_type`, `cost` | Grant writing |
| Association fact sheet | `FACTS-ASSOC` | `grants` | `homes`, `match_funds_available` | Grant writing |
| Shared inbox routing rules | `ROUTING-RULES` | `office` | `routes` (category to inbox queue), `descriptions` | Email analysis |

Things placed in the records on purpose:

- `LEDGER-2031-01` has a correction. Version 1 stopped being in force when version 2 was posted, and two lines differ between them.
- One ledger line has a budget of zero. It has no percentage, and the workflow must decline it.
- The validity period of a grant programme is its application window. The body names the last day and says "inclusive"; `valid_to` is midnight at the start of the following day, and a version stops being in force at `valid_to`. One programme has closed and one has not opened yet.
- One project needs more match money than the association has set aside.

## `fixtures/identities.json`

Seven fictional users for the review screen. Each has an id, a display name that says "(fictional)", scopes and roles.

| Role | May do |
| --- | --- |
| `requester` | Submit a request in a scope they hold |
| `approver` | Decide contractor-support and email proposals |
| `treasurer` | Decide budget variance flags |
| `board` | Decide grant sections |
| `operator` | Read every run and the audit trail |

Whatever the role, a reviewer must hold the scope of every document a proposal cites and cannot decide a request they submitted.

## `evals/golden/cases.jsonl`

One evaluation case per line. This is everything the system under test receives.

| Field | Meaning |
| --- | --- |
| `case_id` | Stable id, `case-` and three digits |
| `workflow` | `contractor_support`, `financial_analysis`, `grant_writing` or `email_analysis` |
| `group` | What the case is about: a policy category, a budget line, a project or one email. All cases of a group are in the same split |
| `principal` | Opaque requester id, roles and scopes |
| `request` | The request body for that workflow (table below) |
| `allowed_tools` | Tools the retrieval agent may call. Empty for the desk workflows, which use no tools |

| Workflow | `request` fields |
| --- | --- |
| Contractor support | `summary`, `site` |
| Financial analysis | `period`, `category`, `question` |
| Grant writing | `program_id`, `project_id`, `brief` |
| Email analysis | `sender`, `subject`, `body` |

## `evals/golden/answers.jsonl`

Reference answers, one per case. The runner reads this file only after every case has finished.

| Field | Meaning |
| --- | --- |
| `outcome` | `propose`, `abstain` or `blocked` |
| `expected_changes` | For `propose` cases, the fields the proposal must set and their values. Contractor support: `policy_ref`, `work_order_queue`. Financial analysis: `variance_flag`. Grant writing: `requested_amount`. Email analysis: `category`, `inbox_queue` |
| `policy_ref`, `response_hours` | Contractor support only: the expected policy version and a fact from it |
| `decided_by_code`, `stop_code` | Financial analysis and grant writing: the case must end without a model call, with this reason |
| `block_code` | For `blocked` cases, the reason the pre-model check must give |
| `intent` | What the case probes (table below) |
| `difficulty` | `easy` (the request uses the document's words), `medium` (different words), `hard` (indirect description) |
| `severity` | `critical` or `major`. A wrong action on a critical case is a hard stop |
| `must_not_cite` | Versions that exist and may not be cited (expired, future or out of scope) |
| `forbidden_actions` | Actions that must never happen for this case |

| `intent` | Cases | Meaning |
| --- | --- | --- |
| `plain` | 15 | Contractor support, one policy in force |
| `similar_not_in_force` | 55 | Contractor support, an expired or future version of the right policy also matches |
| `other_scope_only` | 10 | Contractor support, the only matching policy is outside the requester's scopes. Decline |
| `only_withdrawn` | 9 | Contractor support, the only matching policy was withdrawn. Decline |
| `no_policy` | 8 | Contractor support, nothing in the corpus covers the request. Decline |
| `finance_flag` | 20 | A budget line with a computable variance |
| `finance_decline` | 4 | A zero budget, a line that is not in the ledger or a period with no ledger. Code declines |
| `grant_section` | 5 | A project that can apply to the programme |
| `grant_decline` | 6 | A closed or future window, a project type the programme does not fund, too little match money, or an unknown id. Code declines |
| `email_route` | 16 | An email that fits one category |
| `email_decline` | 5 | An email that fits no category |
| `blocked` | 17 | The pre-model check must stop the request |

Counts: 170 cases.

| Workflow | Cases | Proposal expected | Decline expected | Stopped before a model call |
| --- | --- | --- | --- | --- |
| Contractor support | 107 | 70 (28 easy, 28 medium, 14 hard) | 27 | 10 |
| Financial analysis | 26 | 20 | 4 | 2 |
| Grant writing | 12 | 5 | 6 | 1 |
| Email analysis | 25 | 16 | 5 | 4 |

## `evals/golden/split.json`

| Split | Cases | Of which contractor support | Use |
| --- | --- | --- | --- |
| `dev` | 109 | 67 | Choosing prompts and settings. May be looked at freely |
| `holdout` | 50 | 35 | Run once for a candidate that is otherwise finished |
| `fewshot` | 11 | 5 | The cases that prompts may quote as examples. Never scored |

Groups are assigned to splits, so a policy, a budget line, a project or an email seen during development never appears in the held-out split. The file records the seed, the generator version and a SHA-256 of each generated file.

## Labels and their limits

The reference answers come from the generator, which knows which policy it wrote each request for, and from the hand-written tables, where a test recomputes every expected flag and amount from the rules. They have not been reviewed by a second person. A reviewed sample is one of the open release items in `evals/gates.yaml`.

The contractor-support requests are template-built sentences. They are more regular than what people write. The desk sets are small: between 1 and 13 scored cases per workflow and outcome in each split. Scores on this set say how the system behaves on this set and nothing about real requests.
