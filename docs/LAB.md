# Replaying Apriori

The current Evidence Lab uses the 2026 corpus. The older trending-video benchmark in ml/lab/bench.py is a separate experiment and writes to the same output path. Keep its outputs separate.

Run python -m ml.fair_replay first, then python -m ml.lab.eval_live_corpus with the same populated database and frozen features. Rebuild the jury PDF with python -m scripts.jury_report. The planner and lab ablations have different fits. See START_HERE.md for historical measurement limits.
