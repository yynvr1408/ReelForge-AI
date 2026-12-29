# Training Studio Guide

The Training Studio provides real, local machine-learning model training to refine editing pacing preferences based on your explicit editing ratings.

## Conceptual Framework

Unlike generic deep learning or generative video tools, ReelForge AI does **not** hallucinate video frames or alter human subjects. The Training Studio trains a lightweight, auditable preference model that learns whether you prefer faster or slower cuts for a given generated timeline duration and clip count.

The current model learns pacing only. Theme recipes are hand-authored local rules, not learned from reference reels. Staged videos alone do not provide labels: a person must rate a generated timeline **Too Fast** or **Too Slow** for the example to be used. Synthetic demo samples and heuristic labels inferred from video duration are excluded from training.

## The Training Lifecycle

```mermaid
flowchart LR
    A["User Ratings<br>(Too Fast / Too Slow)"] --> B["Dataset Manifest<br>(Validation & Balance)"]
    B --> C["Stratified 25% Holdout"]
    C --> D["Fit Logistic Model"]
    D --> E["Evaluation Gate<br>(Accuracy > Baseline)"]
    E -->|Pass| F["Candidate Checkpoint"]
    E -->|Fail| G["Rejection Notice"]
    F --> H["User Approval & Promotion"]
    H --> I["Active Model in Editor"]
    I --> J["Rollback Available"]
```

## Step-by-Step Training Workflow

1. **Provide Feedback in the Editor**:
   - As you generate and review timelines, click the **"Too Fast"** or **"Too Slow"** buttons in the Editor.
   - At least **8 ratings** (with at least 3 in each direction) are required to build a balanced dataset.
   - The recorded example uses the generated timeline's actual duration and clip count, including when the duration came from the editing brief.
2. **Inspect the Dataset Manifest**:
   - Open the **Training Studio** page.
   - The *Feedback Dataset Manifest* card displays verified user sample counts, class distribution and balance ratio, exact shared feature names (`log_target_duration`, `log_clip_count`), and excluded counts (**unverified legacy**, **synthetic/reel**, and **malformed**).
3. **Train the Model**:
   - Click **"Train model"**.
   - Training runs as a background process with real-time stage progress reporting and cancellation support.
4. **Evaluate the Candidate**:
   - The candidate model is tested against a deterministic 25% stratified holdout set and reports the 95% Wilson confidence interval, repeated-holdout balanced accuracy (when enough data exists), and small-dataset warnings (minimum 8 ratings unlocks training; **30+ balanced ratings** are recommended).
   - It must meet the majority-class baseline and exceed chance-level balanced accuracy (50%) to pass the promotion gate.
5. **Promote, Import Offline, or Roll Back**:
   - Click **"Promote evaluated candidate"** to activate the new model.
   - In **Model Manager**, you can also import a local pacing checkpoint (`.json`) with optional SHA-256 verification; imported models land as candidates and must still pass the promotion gate.
   - If desired, click **"Roll back"** at any time to restore the previous model version.
