# Judge fixture

24 frozen, hand-written items for failure mode FM-CIT-02 ("claim is not supported by the text it cites").
Each item has a request, one claim and the cited text. All of it is synthetic.

`labels.jsonl` holds one reference label per item with a one-line reason, so every label can be checked by reading the item.

Label provenance: `authored_reference`. The labels were written together with the items during the build of this repository.
They are not independent human labels and must not be reported as human calibration.
Human labels collected with `make review` are stored outside Git and reported separately.

The set is small on purpose so that the expected judge scores can be worked out by hand:

| Judge | Reference passes accepted | Reference failures caught |
| --- | --- | --- |
| lexical-v1 | 9 of 11 | 7 of 13 |
| lexical-v2 | 10 of 11 | 13 of 13 |

Item jf-11 is a valid claim that both lexical judges reject, because the request and the policy share no words.
The judge grades contractor-support claims only. Claims of the three desk workflows are graded by code: citations, numbers and the expected change.
It stays in the set as a known limit of a word-matching judge.
