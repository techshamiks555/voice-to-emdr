# Preference data audit: mtbench-human

Source: lmsys/mt_bench_human_judgments, human split (CC BY 4.0), non-tie votes; position = model_a slot
Pairs: 2575

| Measure | Estimate | 95% interval | n |
| --- | --- | --- | --- |
| chosen_is_longer | 0.6936 | [0.6760, 0.7112] | 2559 |
| relative_length_difference | 0.5911 | [0.5185, 0.6931] | 2575 |
| chosen_shown_first | 0.5021 | [0.4827, 0.5216] | 2575 |
| chosen_has_list_when_only_one_does | 0.6733 | [0.6377, 0.7076] | 701 |
| chosen_has_bold_when_only_one_does | 0.6216 | [0.4595, 0.7838] | 37 |
| chosen_has_heading_when_only_one_does | 0.7339 | [0.6514, 0.8165] | 109 |
| chosen_has_link_when_only_one_does | 1.0000 | [1.0000, 1.0000] | 8 |
| chosen_has_affirmative_opening_when_only_one_does | 0.6304 | [0.5652, 0.6957] | 230 |
| near_duplicate_pair | 0.0416 | [0.0338, 0.0493] | 2575 |
| refusal_skew_chosen_minus_rejected | -0.0023 | [-0.0089, 0.0043] | 2575 |
| non_latin_text | 0.0000 | [0.0000, 0.0000] | 2575 |

| Count | Value |
| --- | --- |
| pairs_with_length_difference | 2559 |
| pairs_where_only_one_has_list | 701 |
| pairs_where_only_one_has_bold | 37 |
| pairs_where_only_one_has_heading | 109 |
| pairs_where_only_one_has_link | 8 |
| pairs_where_only_one_has_emoji | 0 |
| pairs_where_only_one_has_affirmative_opening | 230 |
| duplicate_prompts | 2415 |
