# Real-data benchmark

`python -m ml.lab.bench INvideos.csv` writes `frontend/public/lab_results.json`, which the landing page and `/lab` read.

Data: "Trending YouTube Video Statistics" (India file), Nov 2017 to Jun 2018. It is published on Kaggle; the copy
used here came from `github.com/neurodip/YouTube-Analytics-SQL-Project` (`INvideos_utf8.zip`). Download it from the
original Kaggle page for your submission and check the licence there.

What it shows: later-upload error against simple rules, three rolling windows, calibration, and two ideas that failed
(portfolio optimiser behind "recent average"; pilot-post correction). What it does not show: ordinary (non-trending)
posts, current platform behaviour, or real creator fees.

**The planner is a separate pipeline.** It runs on whatever `ml.harvest_youtube` loaded, not on this file.
Until a real harvest is run, planner creators and numbers are synthetic and must be labelled so.

Next experiments (decide on the calibration window, not the test window):
1. Portfolio needs expected views, but the model predicts the median. Add a mean or log-normal correction.
2. Sentence-embedding title features against the current character n-grams.
