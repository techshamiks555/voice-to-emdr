# Reward-hack log

Every way found to earn training reward without doing the task, how it was found, and the commit that patches the training verifier. The hidden check is never used as reward and is not changed to hide a hack.

| ID | Hack | How it was found | Effect before the patch | Patch |
| --- | --- | --- | --- | --- |
| RH-001 | Field-blind reward: the training verifier counted rows with the right source system and product code, so a policy that ignored WSDL drift (lot and serial lost), the change files (stale lots) or the broken cursor's gaps still earned full or near-full reward | The scripted naive baseline (`sandbox baselines --policy naive`) earned mean reward 1.0 on soap_intake and feed_apply while failing the hidden check (ledger rows ES-L007 to ES-L012, raw file `ledger/raw/episodes-naive-v1.jsonl`) | Training reward did not separate a broken integration from a correct one | The training verifier now compares every expected field of every row (`env.training_reward`); commit recorded in the CHANGELOG entry for 2026-11-21 |
