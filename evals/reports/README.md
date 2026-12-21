# Sample reports

Synthetic data. These files are copies of reports from real local runs, placed here after reading them. Run folders themselves stay under `var/runs` and are not committed.

| File | Run |
| --- | --- |
| `dev-offline.md` | Development split (109 cases), offline profile (scripted stand-in), commit `8af2c74`. A contract test of the software around the model. Decision GREEN against the accepted baseline |
| `dev-local-model.md` | Development split, local-model profile, commit `8af2c74`. Decision RED, failures listed |
| `holdout-local-model.md` | Held-out split (50 cases), local-model profile, run once on commit `8af2c74`. Decision RED, failures listed |
| `retrieval-comparison.md` | Retrieval settings compared on the development split, no language model involved |

The two local-model reports were compared with no baseline, so their pipeline regression line reads AMBER. The RED comes from hard stops. The local-model development run shared the machine with other work, which makes its run times longer than a quiet run would show.
