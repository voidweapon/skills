---
"mattpocock-skills": patch
---

`to-spec` and `to-tickets` can send published issues to a DSH review gate when the repository has a `.review-git/` review bridge and the `send-review` skill. `to-tickets` also refuses to split a source issue whose Gate A review has not passed.
