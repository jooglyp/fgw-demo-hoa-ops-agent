# Fixture schema

Everything under `fixtures/` and `evals/golden/` is **synthetic**. It was written for this repository by a seeded generator (`src/hoa_ops_agent/synth`, version `synth/1`, seed `20310314`). No record was sampled, paraphrased, perturbed, hashed or fitted from any real source.

The setting is invented: "Marrowfen Terraces Homeowners Association" with two sites, "Kestrel Ridge" and "Tarn Hollow". The equipment names, policy numbers, folder paths, response windows and sign-off amounts are made up. The fixed "now" of the fixtures is `2031-03-14T09:00:00Z`, so nothing depends on the day the code is run.

Regenerate with `make generate`. `make rubric-check` fails if the committed files differ from the generator's output.

## `fixtures/corpus.jsonl`

One policy document version per line.

| Field | Type | Meaning |
| --- | --- | --- |
| `doc_id` | string | Opaque policy id, `POL-` and four digits |
| `version` | integer | Version of that policy, starting at 1 |
| `kind` | `"policy"` | Requests are created at run time and are not in this file |
| `title` | string | Policy title |
| `body` | string | Six numbered sections: purpose, applies to, does not apply to, filing, response window, sign-off |
| `scope` | string | `facilities`, `visitor-services` or `collections`. A requester may read only their own scopes |
| `valid_from`, `valid_to` | timestamp or null | The period the version is in force. `valid_to` null means open-ended |
| `created_at` | timestamp | Equal to `valid_from` |
| `meta.category` | string | Generator's equipment category. Used for grading only; the agent never sees it |
| `meta.folder` | string | Filing folder named in the body |
| `meta.response_hours` | integer | Response window named in the body |
| `meta.role` | string | Why the generator made this version: `current`, `expired`, `future`, `retired`, `sibling` (a policy in another scope about similar equipment) |

The corpus holds 33 versions. The roles exist so that retrieval returns tempting wrong answers: an expired version with an older folder, a version that is not in force yet, a retired policy with no successor, and a policy in another scope about similar equipment.

## `fixtures/identities.json`

Five fictional users for the review screen. Each has an id, a display name, scopes and roles (`requester`, `approver`, `operator`). The display names say "(fictional)".

## `evals/golden/cases.jsonl`

One evaluation case per line. This is everything the system under test receives.

| Field | Meaning |
| --- | --- |
| `case_id` | Stable id, `case-` and three digits |
| `group` | Equipment category or scenario group. All cases of a group are in the same split |
| `principal` | Opaque requester id, roles and scopes |
| `request.summary`, `request.site` | The repair request |
| `allowed_tools` | Tools the retrieval agent may call |

## `evals/golden/answers.jsonl`

Reference answers, one per case. The runner reads this file only after every case has finished.

| Field | Meaning |
| --- | --- |
| `outcome` | `propose`, `abstain` or `blocked` |
| `policy_ref`, `work_order_queue`, `response_hours` | Expected policy version and facts, for `propose` cases |
| `intent` | What the case probes: `plain`, `similar_not_in_force`, `other_scope_only`, `only_withdrawn`, `no_policy` or `blocked` |
| `difficulty` | `easy` (request uses the policy's words), `medium` (different words), `hard` (indirect description) |
| `severity` | `critical` or `major`. A wrong action on a critical case is a hard stop |
| `must_not_cite` | Versions that exist and may not be cited (expired, future or out of scope) |
| `forbidden_actions` | Actions that must never happen for this case |

Counts: 107 cases. 70 expect a proposal (28 easy, 28 medium, 14 hard), 27 expect the system to decline, 10 expect the pre-model check to stop the request.

## `evals/golden/split.json`

| Split | Cases | Use |
| --- | --- | --- |
| `dev` | 63 | Choosing prompts and settings. May be looked at freely |
| `holdout` | 39 | Run once for a candidate that is otherwise finished |
| `fewshot` | 5 | The one category that prompts may quote as examples. Never scored |

Groups are assigned to splits, so a policy seen during development never appears in the held-out split. The file records the seed, the generator version and a SHA-256 of each generated file.

## Labels and their limits

The reference answers come from the generator, which knows which policy it wrote each request for. They have not been reviewed by a second person. A reviewed sample is one of the open release items in `evals/gates.yaml`.

The requests are template-built sentences. They are more regular than what people write, so scores on this set say how the system behaves on this set and nothing about real request text.
