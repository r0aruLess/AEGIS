"""
Aegis GRC - Finding-to-Control Classifier

TF-IDF + LinearSVC over 10 ISO/IEC 27001:2022 Annex A controls. Run
`uv run python -m ml_engine.train_model` to evaluate it and rewrite the reports.
"""
import json
from functools import lru_cache
from pathlib import Path
from string import Template

import pandas as pd
from sklearn.calibration import CalibratedClassifierCV
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.metrics import accuracy_score, classification_report, confusion_matrix
from sklearn.model_selection import cross_val_score, train_test_split
from sklearn.pipeline import make_pipeline
from sklearn.svm import LinearSVC

from backend.db import load_controls_file

ML_DIR = Path(__file__).resolve().parent
DATA_DIR = ML_DIR.parent / "data"
DATASET_PATH = DATA_DIR / "training_dataset.csv"
EXTERNAL_DATASET_PATH = DATA_DIR / "real_vulnerabilities_dataset.csv"
REPORT_JSON_PATH = ML_DIR / "model_evaluation_report.json"
REPORT_MD_PATH = ML_DIR / "model_evaluation_report.md"
DISCUSSION_TEMPLATE_PATH = ML_DIR / "report_discussion.md.tmpl"

BENCHMARK_PCT = 80.0
RANDOM_STATE = 42
CV_FOLDS = 5


# --- Model -------------------------------------------------------------------

def build_model():
    return make_pipeline(
        TfidfVectorizer(ngram_range=(1, 2), sublinear_tf=True, stop_words="english"),
        LinearSVC(C=1.0, random_state=RANDOM_STATE, max_iter=2000),
    )


def load_dataset(path: Path = DATASET_PATH):
    df = pd.read_csv(path)
    return df["Finding_Text"], df["Target_Control_ID"]


class MLFindingClassifier:
    """Predicts with the evaluated SVC, and reports a cross-validated probability as confidence."""

    def __init__(self, texts, labels):
        # ensemble=False fits one SVC on all the data and calibrates it on held-out folds.
        self._calibrated = CalibratedClassifierCV(build_model(), cv=CV_FOLDS, ensemble=False).fit(texts, labels)
        self._svc = self._calibrated.calibrated_classifiers_[0].estimator

    def predict_one(self, text: str) -> tuple:
        control_id = self._svc.predict([text])[0]
        probabilities = dict(zip(self._calibrated.classes_, self._calibrated.predict_proba([text])[0]))
        return control_id, float(probabilities[control_id])


@lru_cache(maxsize=1)
def get_trained_classifier() -> MLFindingClassifier:
    """Train once per process."""
    return MLFindingClassifier(*load_dataset())


# --- Evaluation --------------------------------------------------------------

def _pct(value: float) -> float:
    return round(float(value) * 100, 2)


def evaluate() -> dict:
    texts, labels = load_dataset()
    classes = sorted(labels.unique())
    x_train, x_test, y_train, y_test = train_test_split(
        texts, labels, test_size=0.20, random_state=RANDOM_STATE, stratify=labels
    )
    predictions = build_model().fit(x_train, y_train).predict(x_test)
    per_class = classification_report(y_test, predictions, labels=classes, output_dict=True, zero_division=0)
    macro = per_class["macro avg"]

    cv_scores = cross_val_score(build_model(), texts, labels, cv=CV_FOLDS)
    external_texts, external_labels = load_dataset(EXTERNAL_DATASET_PATH)
    external_predictions = build_model().fit(texts, labels).predict(external_texts)
    covered = external_labels.isin(classes)
    titles = {control["id"]: control["title"] for control in load_controls_file("iso27001_2022.json")}

    return {
        "dataset_total": len(texts),
        "train_samples_80pct": len(x_train),
        "test_samples_20pct": len(x_test),
        "accuracy": _pct(accuracy_score(y_test, predictions)),
        "macro_precision": _pct(macro["precision"]),
        "macro_recall": _pct(macro["recall"]),
        "macro_f1_score": _pct(macro["f1-score"]),
        "cross_validation_accuracy": _pct(cv_scores.mean()),
        "external_cve_samples": len(external_texts),
        "external_cve_accuracy": _pct(accuracy_score(external_labels, external_predictions)),
        "external_cve_covered_samples": int(covered.sum()),
        "external_cve_covered_accuracy": _pct(
            accuracy_score(external_labels[covered], external_predictions[covered])
        ),
        "classes_evaluated": classes,
        "confusion_matrix": confusion_matrix(y_test, predictions, labels=classes).tolist(),
        "per_class_metrics": {
            cid: {
                "control_name": titles[cid],
                "test_samples": int(per_class[cid]["support"]),
                "precision": _pct(per_class[cid]["precision"]),
                "recall": _pct(per_class[cid]["recall"]),
                "f1_score": _pct(per_class[cid]["f1-score"]),
            }
            for cid in classes
        },
    }


# --- Reporting ---------------------------------------------------------------

def _table(headers, rows) -> str:
    lines = [headers, [":---"] + [":---:"] * (len(headers) - 1), *rows]
    return "\n".join("| " + " | ".join(str(cell) for cell in line) + " |" for line in lines)


def render_markdown(report: dict) -> str:
    classes = report["classes_evaluated"]
    benchmarks = _table(
        ["Evaluation Metric", "Model Result", "Benchmark Target", "Status"],
        [
            [f"**{label}**", f"**{report[key]:.2f}%**", f"≥ {BENCHMARK_PCT:.2f}%",
             "🟢 PASS" if report[key] >= BENCHMARK_PCT else "🔴 FAIL"]
            for label, key in (
                ("Model Accuracy", "accuracy"),
                ("Macro Precision", "macro_precision"),
                ("Macro Recall", "macro_recall"),
                ("Macro F1-Score", "macro_f1_score"),
                (f"{CV_FOLDS}-Fold Cross-Validation Accuracy", "cross_validation_accuracy"),
                (f"Accuracy on {report['external_cve_samples']} Real CVE / CIS Findings", "external_cve_accuracy"),
            )
        ],
    )
    per_class = _table(
        ["Control ID", "Control Name", "Test Samples", "Precision", "Recall", "F1-Score"],
        [
            [f"**{cid}**", m["control_name"], m["test_samples"],
             f"{m['precision']:.2f}%", f"{m['recall']:.2f}%", f"{m['f1_score']:.2f}%"]
            for cid, m in report["per_class_metrics"].items()
        ],
    )
    confusion = _table(
        ["True \\ Pred", *classes],
        [[f"**{cid}**", *counts] for cid, counts in zip(classes, report["confusion_matrix"])],
    )
    discussion = Template(DISCUSSION_TEMPLATE_PATH.read_text(encoding="utf-8")).substitute(
        accuracy=f"{report['accuracy']:.2f}"
    )
    return f"""# AEGIS GRC NLP Control Gap Classifier — Model Evaluation Report
**Model Type:** TF-IDF Vectorizer (1,2 n-grams) + Linear Support Vector Classifier (LinearSVC)  
**Standard Framework:** ISO/IEC 27001:2022 Annex A Controls  
**Evaluation Protocol:** Stratified 80/20 Train/Test Holdout Split

---

## 1. Executive Benchmark Summary

{benchmarks}

- **Total Samples:** {report['dataset_total']}
- **Training Samples (80%):** {report['train_samples_80pct']}
- **Holdout Testing Samples (20%):** {report['test_samples_20pct']}

The holdout set is small, so cross-validation is the steadier estimate. The real CVE / CIS
findings come from a separate dataset and show how the model copes with unfamiliar wording.
Only {report['external_cve_covered_samples']} of those {report['external_cve_samples']} belong to a control the model was trained on; on them it scores {report['external_cve_covered_accuracy']:.2f}%.

---

## 2. Per-Class Precision, Recall & F1-Scores

{per_class}

---

## 3. Confusion Matrix

{confusion}

---

{discussion}"""


def train_and_evaluate() -> dict:
    report = evaluate()
    REPORT_JSON_PATH.write_text(json.dumps(report, indent=2), encoding="utf-8")
    REPORT_MD_PATH.write_text(render_markdown(report), encoding="utf-8")

    for key in ("accuracy", "macro_precision", "macro_recall", "macro_f1_score",
                "cross_validation_accuracy", "external_cve_accuracy"):
        print(f"{key:<28}{report[key]:.2f}%")
    print(f"Reports saved to {REPORT_JSON_PATH} and {REPORT_MD_PATH}")
    return report


if __name__ == "__main__":
    train_and_evaluate()
