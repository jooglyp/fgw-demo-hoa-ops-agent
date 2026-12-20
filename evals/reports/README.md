# Sample reports

Synthetic data. These files are copies of reports from real local runs, placed here after reading them. Run folders themselves stay under `var/runs` and are not committed.

| File | Run |
| --- | --- |
| `dev-offline.md` | Development split, offline profile (scripted stand-in). A contract test of the software around the model |
| `dev-local-model.md` | Development split, local-model profile. Decision RED, failures listed |
| `holdout-local-model.md` | Held-out split, local-model profile, run once on commit `f79b687`. Decision RED, failures listed |
| `retrieval-comparison.md` | Retrieval settings compared on the development split, no language model involved |

The two development reports show the code version `no-git-revision` because they were produced on the working tree before the repository had its first commit. A release candidate needs both runs repeated on the release commit, see `evals/release_evidence.yaml`.
