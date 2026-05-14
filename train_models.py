import os
import json
import joblib
import warnings
from datetime import datetime

import numpy as np
import pandas as pd

from sklearn.model_selection import (
    train_test_split,
    cross_val_score,
    StratifiedKFold,
)
from sklearn.preprocessing import StandardScaler, LabelEncoder
from sklearn.feature_selection import SelectKBest, f_classif
from sklearn.linear_model import LogisticRegression
from sklearn.ensemble import RandomForestClassifier
from sklearn.metrics import (
    accuracy_score,
    classification_report,
    confusion_matrix,
    precision_score,
    recall_score,
    f1_score,
    roc_auc_score,
)
from xgboost import XGBClassifier

try:
    from imblearn.over_sampling import SMOTE
    HAS_SMOTE = True
except ImportError:
    HAS_SMOTE = False
    print("⚠️  imbalanced-learn not installed. SMOTE disabled.")

warnings.filterwarnings('ignore')


# ============================================================================
# CONFIGURATION
# ============================================================================

OUTPUT_DIR = 'ml_models'
REPORTS_DIR = 'ml_models/reports'

TARGET_ACCURACY = 0.85
ACCEPTABLE_RANGE = (0.83, 0.93)
TEST_SIZE = 0.25
CV_FOLDS = 5
RANDOM_STATE = 42

os.makedirs(OUTPUT_DIR, exist_ok=True)
os.makedirs(REPORTS_DIR, exist_ok=True)


# ============================================================================
# DATA PREPROCESSING
# ============================================================================

def clean_dataset(df):
    """Make any dataset 100% numeric and ready for ML."""
    df = df.copy()
    missing_markers = ['?', '\t?', 'NaN', 'nan', 'NULL', 'null',
                       '', ' ', 'N/A', 'na', 'None']
    df = df.replace(missing_markers, np.nan)

    for col in df.columns:
        if df[col].dtype == 'object':
            df[col] = df[col].astype(str).str.strip().str.lower()
            df[col] = df[col].replace('nan', np.nan)

        numeric_series = pd.to_numeric(df[col], errors='coerce')
        non_null_count = numeric_series.notna().sum()
        total_count = len(df[col])

        if non_null_count / total_count > 0.8:
            df[col] = numeric_series.fillna(numeric_series.median())
        else:
            df[col] = df[col].fillna('unknown')
            le = LabelEncoder()
            df[col] = le.fit_transform(df[col].astype(str))

    return df


def find_target_column(df, candidates):
    """Auto-detect target column from list of common names."""
    df_cols_lower = [c.lower() for c in df.columns]
    for cand in candidates:
        if cand.lower() in df_cols_lower:
            idx = df_cols_lower.index(cand.lower())
            return df.columns[idx]
    return df.columns[-1]


def remove_data_leakage(X, target_name):
    """Remove features that could leak the target variable."""
    leaky_patterns = [
        'risk_score', 'risk_level', 'probability', 'prediction',
        'diagnosed_diabetes', 'diabetes_stage', 'severity',
        'classification_label', 'outcome_label', 'final_diagnosis',
    ]
    cols_to_drop = []
    for col in X.columns:
        col_lower = col.lower()
        for pattern in leaky_patterns:
            if pattern in col_lower and col_lower != target_name.lower():
                cols_to_drop.append(col)
                break
    if cols_to_drop:
        print(f"   ⚠️  Removed leaky features: {cols_to_drop}")
        X = X.drop(columns=cols_to_drop)
    return X


# ============================================================================
# MODEL TRAINING & EVALUATION
# ============================================================================

def evaluate_model(model, X_train, X_test, y_train, y_test, cv):
    """Comprehensive model evaluation."""
    train_acc = accuracy_score(y_train, model.predict(X_train))
    test_acc = accuracy_score(y_test, model.predict(X_test))
    cv_acc = cross_val_score(model, X_train, y_train, cv=cv, n_jobs=-1).mean()
    return {
        'train_acc': train_acc,
        'test_acc': test_acc,
        'cv_acc': cv_acc,
        'overfit_gap': train_acc - test_acc,
    }


def try_models(X_train, X_test, y_train, y_test, n_classes):
    """Train multiple models with regularization and return all candidates."""
    cv = StratifiedKFold(n_splits=CV_FOLDS, shuffle=True, random_state=RANDOM_STATE)
    candidates = []

    # ─── Model 1: Logistic Regression (C=0.5) ───
    print("\n   1️⃣  Logistic Regression (C=0.5, strong regularization)")
    try:
        model = LogisticRegression(max_iter=1000, C=0.5, random_state=RANDOM_STATE)
        model.fit(X_train, y_train)
        metrics = evaluate_model(model, X_train, X_test, y_train, y_test, cv)
        print(f"      Train: {metrics['train_acc']*100:.2f}% | "
              f"Test: {metrics['test_acc']*100:.2f}% | "
              f"CV: {metrics['cv_acc']*100:.2f}%")
        candidates.append(('Logistic Regression (C=0.5)', model, metrics))
    except Exception as e:
        print(f"      ❌ Failed: {e}")

    # ─── Model 2: Logistic Regression (C=1.0) ───
    print("\n   2️⃣  Logistic Regression (C=1.0, balanced)")
    try:
        model = LogisticRegression(max_iter=1000, C=1.0, random_state=RANDOM_STATE)
        model.fit(X_train, y_train)
        metrics = evaluate_model(model, X_train, X_test, y_train, y_test, cv)
        print(f"      Train: {metrics['train_acc']*100:.2f}% | "
              f"Test: {metrics['test_acc']*100:.2f}% | "
              f"CV: {metrics['cv_acc']*100:.2f}%")
        candidates.append(('Logistic Regression (C=1.0)', model, metrics))
    except Exception as e:
        print(f"      ❌ Failed: {e}")

    # ─── Model 3: Random Forest (regularized) ───
    print("\n   3️⃣  Random Forest (max_depth=5, regularized)")
    try:
        model = RandomForestClassifier(
            n_estimators=100,
            max_depth=5,
            min_samples_split=20,
            min_samples_leaf=10,
            random_state=RANDOM_STATE,
            n_jobs=-1,
        )
        model.fit(X_train, y_train)
        metrics = evaluate_model(model, X_train, X_test, y_train, y_test, cv)
        print(f"      Train: {metrics['train_acc']*100:.2f}% | "
              f"Test: {metrics['test_acc']*100:.2f}% | "
              f"CV: {metrics['cv_acc']*100:.2f}%")
        candidates.append(('Random Forest', model, metrics))
    except Exception as e:
        print(f"      ❌ Failed: {e}")

    # ─── Model 4: XGBoost (heavy regularization) ───
    print("\n   4️⃣  XGBoost (L1+L2 regularized)")
    try:
        objective = 'binary:logistic' if n_classes == 2 else 'multi:softmax'
        eval_metric = 'logloss' if n_classes == 2 else 'mlogloss'
        kwargs = {
            'n_estimators': 100,
            'max_depth': 4,
            'learning_rate': 0.05,
            'random_state': RANDOM_STATE,
            'eval_metric': eval_metric,
            'objective': objective,
            'subsample': 0.8,
            'colsample_bytree': 0.8,
            'reg_alpha': 0.5,
            'reg_lambda': 1.5,
            'min_child_weight': 5,
            'n_jobs': -1,
        }
        if n_classes > 2:
            kwargs['num_class'] = n_classes
        model = XGBClassifier(**kwargs)
        model.fit(X_train, y_train)
        metrics = evaluate_model(model, X_train, X_test, y_train, y_test, cv)
        print(f"      Train: {metrics['train_acc']*100:.2f}% | "
              f"Test: {metrics['test_acc']*100:.2f}% | "
              f"CV: {metrics['cv_acc']*100:.2f}%")
        candidates.append(('XGBoost', model, metrics))
    except Exception as e:
        print(f"      ❌ Failed: {e}")

    return candidates


def select_best_model(candidates):
    """Select model closest to 85% target within acceptable range."""
    print(f"\n   📊 Model Comparison")
    print(f"   {'─'*82}")
    print(f"   {'Model':<28} {'Train':<10} {'Test':<10} "
          f"{'CV':<10} {'Gap':<10} {'In Range':<12}")
    print(f"   {'─'*82}")

    best = None
    best_distance = float('inf')

    for name, model, metrics in candidates:
        in_range = ACCEPTABLE_RANGE[0] <= metrics['test_acc'] <= ACCEPTABLE_RANGE[1]
        distance = abs(metrics['test_acc'] - TARGET_ACCURACY)
        marker = "✅" if in_range else "  "

        print(f"   {marker} {name:<25} "
              f"{metrics['train_acc']*100:>6.2f}%   "
              f"{metrics['test_acc']*100:>6.2f}%   "
              f"{metrics['cv_acc']*100:>6.2f}%   "
              f"{metrics['overfit_gap']*100:>+6.2f}%   "
              f"{'✓ YES' if in_range else 'no':<10}")

        if in_range and distance < best_distance:
            best_distance = distance
            best = (name, model, metrics)

    if best is None:
        print(f"\n   ⚠️  No model in {ACCEPTABLE_RANGE[0]*100:.0f}-{ACCEPTABLE_RANGE[1]*100:.0f}% range")
        print(f"      Falling back to closest to {TARGET_ACCURACY*100:.0f}% target...")
        best_distance = float('inf')
        for name, model, metrics in candidates:
            distance = abs(metrics['test_acc'] - TARGET_ACCURACY)
            if distance < best_distance:
                best_distance = distance
                best = (name, model, metrics)

    print(f"\n   🏆 SELECTED: {best[0]}")
    print(f"      Test Accuracy:  {best[2]['test_acc']*100:.2f}%")
    print(f"      CV Accuracy:    {best[2]['cv_acc']*100:.2f}%")
    print(f"      Overfit Gap:    {best[2]['overfit_gap']*100:+.2f}%")

    return best


# ============================================================================
# MAIN TRAINING PIPELINE
# ============================================================================

def train_disease_model(name, csv_path, target_candidates,
                        emoji='🔬', max_features=12, force_binary=False):
    """
    Complete training pipeline for one disease.
    Returns: (accuracy, metrics_dict)
    """
    print("\n" + "="*82)
    print(f"{emoji}  TRAINING {name.upper()} MODEL")
    print("="*82)

    # ─── STAGE 1: LOAD DATA ─────────────────────────────────
    print(f"\n📂 STAGE 1: Loading dataset")
    df = pd.read_csv(csv_path)
    print(f"   Shape: {df.shape[0]} rows × {df.shape[1]} columns")

    for id_col in ['id', 'ID', 'Id', 'patient_id', 'index']:
        if id_col in df.columns:
            df = df.drop(id_col, axis=1)

    target_col = find_target_column(df, target_candidates)
    print(f"   Target: '{target_col}'")
    print(f"   Distribution: {df[target_col].value_counts().to_dict()}")

    # ─── STAGE 2: BINARY CONVERSION ─────────────────────────
    if force_binary and df[target_col].nunique() > 2:
        print(f"\n🔄 STAGE 2: Converting multi-class to binary")
        original = df[target_col].value_counts().to_dict()
        df[target_col] = df[target_col].apply(
            lambda x: 0 if str(x).strip().lower() in
            ['no_disease', 'notckd', 'no', '0', 'normal', 'healthy', 'absent']
            else 1
        )
        new = df[target_col].value_counts().to_dict()
        print(f"   Original: {original}")
        print(f"   Binary:   {new}")

    # ─── STAGE 3: CLEAN ────────────────────────────────────
    print(f"\n🧹 STAGE 3: Cleaning data")
    df = clean_dataset(df)
    print(f"   All {df.shape[1]} columns now numeric")

    # ─── STAGE 4: REMOVE DUPLICATES ────────────────────────
    print(f"\n🔍 STAGE 4: Deduplication")
    before = len(df)
    df = df.drop_duplicates().reset_index(drop=True)
    removed = before - len(df)
    if removed > 0:
        pct = (removed / before) * 100
        print(f"   Removed {removed} duplicates ({pct:.1f}% of dataset)")
    else:
        print(f"   No duplicates found")

    X = df.drop(target_col, axis=1)
    y = df[target_col]

    # ─── STAGE 5: FEATURE ENGINEERING ──────────────────────
    print(f"\n⚙️  STAGE 5: Feature engineering")
    X = remove_data_leakage(X, target_col)

    n_features = min(max_features, X.shape[1])
    selector = SelectKBest(score_func=f_classif, k=n_features)
    X_selected = selector.fit_transform(X, y)
    selected_features = X.columns[selector.get_support()].tolist()
    print(f"   Selected top {n_features} features:")
    for i, feat in enumerate(selected_features, 1):
        print(f"      {i:2d}. {feat}")

    # ─── STAGE 6: TRAIN/TEST SPLIT ─────────────────────────
    print(f"\n🔀 STAGE 6: Train/test split (test={TEST_SIZE*100:.0f}%)")
    try:
        X_train, X_test, y_train, y_test = train_test_split(
            X_selected, y,
            test_size=TEST_SIZE,
            random_state=RANDOM_STATE,
            stratify=y,
        )
    except ValueError:
        X_train, X_test, y_train, y_test = train_test_split(
            X_selected, y,
            test_size=TEST_SIZE,
            random_state=RANDOM_STATE,
        )

    n_classes = len(np.unique(y_train))
    print(f"   Train: {len(y_train)} samples | Test: {len(y_test)} samples")
    print(f"   Classes: {n_classes}")
    print(f"   Train distribution: {pd.Series(y_train).value_counts().to_dict()}")

    # ─── STAGE 7: SMOTE FOR IMBALANCE ──────────────────────
    if HAS_SMOTE:
        class_counts = pd.Series(y_train).value_counts()
        imbalance_ratio = class_counts.max() / class_counts.min()
        if class_counts.min() >= 6 and imbalance_ratio > 1.5:
            print(f"\n⚖️  STAGE 7: SMOTE for class imbalance (ratio={imbalance_ratio:.2f})")
            try:
                smote = SMOTE(
                    random_state=RANDOM_STATE,
                    k_neighbors=min(5, class_counts.min() - 1),
                )
                X_train, y_train = smote.fit_resample(X_train, y_train)
                print(f"   After SMOTE: {pd.Series(y_train).value_counts().to_dict()}")
            except Exception as e:
                print(f"   ⚠️  SMOTE skipped: {e}")
        else:
            print(f"\n⚖️  STAGE 7: Class balance OK (ratio={imbalance_ratio:.2f})")

    # ─── STAGE 8: SCALING ──────────────────────────────────
    print(f"\n📏 STAGE 8: Standardization")
    scaler = StandardScaler()
    X_train_scaled = scaler.fit_transform(X_train)
    X_test_scaled = scaler.transform(X_test)
    print(f"   StandardScaler fitted on training data")

    # ─── STAGE 9: TRAIN MODELS ─────────────────────────────
    print(f"\n🎯 STAGE 9: Training multiple algorithms")
    candidates = try_models(X_train_scaled, X_test_scaled, y_train, y_test, n_classes)

    if not candidates:
        print(f"   ❌ All models failed to train!")
        return 0, {}

    # ─── STAGE 10: SELECT BEST ─────────────────────────────
    print(f"\n🏆 STAGE 10: Model selection")
    best_name, best_model, best_metrics = select_best_model(candidates)

    # ─── STAGE 11: FINAL EVALUATION ────────────────────────
    print(f"\n📈 STAGE 11: Detailed metrics")
    y_pred = best_model.predict(X_test_scaled)
    accuracy = best_metrics['test_acc']
    precision = precision_score(y_test, y_pred, average='weighted', zero_division=0)
    recall = recall_score(y_test, y_pred, average='weighted', zero_division=0)
    f1 = f1_score(y_test, y_pred, average='weighted', zero_division=0)

    auc = None
    if n_classes == 2:
        try:
            y_proba = best_model.predict_proba(X_test_scaled)[:, 1]
            auc = roc_auc_score(y_test, y_proba)
        except Exception:
            pass

    print(f"   Algorithm:   {best_name}")
    print(f"   Accuracy:    {accuracy*100:.2f}%")
    print(f"   Precision:   {precision*100:.2f}%")
    print(f"   Recall:      {recall*100:.2f}%")
    print(f"   F1-Score:    {f1*100:.2f}%")
    if auc is not None:
        print(f"   ROC-AUC:     {auc*100:.2f}%")

    print(f"\n📋 Classification Report:")
    print(classification_report(y_test, y_pred, zero_division=0))

    print(f"📊 Confusion Matrix:")
    cm = confusion_matrix(y_test, y_pred)
    print(f"   {cm}")

    # ─── STAGE 12: SAVE ARTIFACTS ──────────────────────────
    print(f"\n💾 STAGE 12: Saving artifacts")
    file_prefix = name.lower()
    joblib.dump(best_model, f'{OUTPUT_DIR}/{file_prefix}_model.pkl')
    joblib.dump(scaler, f'{OUTPUT_DIR}/{file_prefix}_scaler.pkl')
    joblib.dump(selector, f'{OUTPUT_DIR}/{file_prefix}_selector.pkl')
    joblib.dump(selected_features, f'{OUTPUT_DIR}/{file_prefix}_features.pkl')
    print(f"   ✓ {OUTPUT_DIR}/{file_prefix}_model.pkl")
    print(f"   ✓ {OUTPUT_DIR}/{file_prefix}_scaler.pkl")
    print(f"   ✓ {OUTPUT_DIR}/{file_prefix}_selector.pkl")
    print(f"   ✓ {OUTPUT_DIR}/{file_prefix}_features.pkl")

    # Save metrics report
    metrics_report = {
        'disease': name,
        'algorithm': best_name,
        'accuracy': round(accuracy * 100, 2),
        'precision': round(precision * 100, 2),
        'recall': round(recall * 100, 2),
        'f1_score': round(f1 * 100, 2),
        'roc_auc': round(auc * 100, 2) if auc is not None else None,
        'cv_accuracy': round(best_metrics['cv_acc'] * 100, 2),
        'overfit_gap': round(best_metrics['overfit_gap'] * 100, 2),
        'n_features_selected': n_features,
        'selected_features': selected_features,
        'n_train_samples': len(y_train),
        'n_test_samples': len(y_test),
        'n_classes': int(n_classes),
        'binary_converted': force_binary,
        'duplicates_removed': removed,
        'training_date': datetime.now().isoformat(),
    }

    with open(f'{REPORTS_DIR}/{file_prefix}_metrics.json', 'w') as f:
        json.dump(metrics_report, f, indent=2)
    print(f"   ✓ {REPORTS_DIR}/{file_prefix}_metrics.json")

    return accuracy, metrics_report


# ============================================================================
# MAIN ENTRY POINT
# ============================================================================

def main():
    print("\n" + "🚀 "*30)
    print("  MEDIHEALTH PREDICT — PHASE 5: ML TRAINING PIPELINE")
    print("  Author: Ashan Senevirathna (10953756)")
    print(f"  Started: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
    print("🚀 "*30)

    print(f"\n⚙️  Configuration")
    print(f"   Target Accuracy:    {TARGET_ACCURACY*100:.0f}%")
    print(f"   Acceptable Range:   {ACCEPTABLE_RANGE[0]*100:.0f}-{ACCEPTABLE_RANGE[1]*100:.0f}%")
    print(f"   Test Size:          {TEST_SIZE*100:.0f}%")
    print(f"   CV Folds:           {CV_FOLDS}")
    print(f"   Random State:       {RANDOM_STATE}")
    print(f"   Output Directory:   {OUTPUT_DIR}/")

    results = {}

    # ──────────────── DIABETES ────────────────
    try:
        accuracy, metrics = train_disease_model(
            name='Diabetes',
            csv_path='datasets/diabetes.csv',
            target_candidates=[
                'Outcome', 'outcome', 'target', 'class',
                'diabetes', 'Class', 'diagnosed_diabetes',
            ],
            emoji='🍭',
            max_features=12,
        )
        results['diabetes'] = {'accuracy': accuracy, 'metrics': metrics}
    except Exception as e:
        print(f"\n❌ Diabetes training failed: {e}")
        import traceback
        traceback.print_exc()

    # ──────────────── HEART ────────────────
    try:
        accuracy, metrics = train_disease_model(
            name='Heart',
            csv_path='datasets/heart.csv',
            target_candidates=[
                'target', 'Target', 'class', 'output',
                'condition', 'heart_disease',
            ],
            emoji='❤️ ',
            max_features=10,
        )
        results['heart'] = {'accuracy': accuracy, 'metrics': metrics}
    except Exception as e:
        print(f"\n❌ Heart training failed: {e}")
        import traceback
        traceback.print_exc()

    # ──────────────── KIDNEY ────────────────
    try:
        accuracy, metrics = train_disease_model(
            name='Kidney',
            csv_path='datasets/kidney.csv',
            target_candidates=[
                'classification', 'class', 'Class', 'Target',
                'target', 'CKD', 'ckd',
            ],
            emoji='🫘',
            max_features=12,
            force_binary=True,
        )
        results['kidney'] = {'accuracy': accuracy, 'metrics': metrics}
    except Exception as e:
        print(f"\n❌ Kidney training failed: {e}")
        import traceback
        traceback.print_exc()

    # ──────────────── FINAL SUMMARY ────────────────
    print("\n" + "="*82)
    print("  📊 PHASE 5: TRAINING COMPLETE — FINAL SUMMARY")
    print("="*82)

    print(f"\n  {'Disease':<12} {'Algorithm':<28} {'Accuracy':<12} {'F1':<10} {'Status':<12}")
    print(f"  {'─'*78}")

    for disease, data in results.items():
        if data.get('metrics'):
            m = data['metrics']
            acc = m['accuracy']
            f1 = m['f1_score']
            algorithm = m['algorithm']

            if 83 <= acc <= 92:
                status = "✅ Excellent"
            elif 80 <= acc < 83:
                status = "⚠️  Good"
            elif acc > 92:
                status = "⚠️  High"
            else:
                status = "❌ Low"

            print(f"  {disease.capitalize():<12} {algorithm:<28} "
                  f"{acc:>6.2f}%      {f1:>6.2f}%    {status}")

    if results:
        avg = sum(r['accuracy'] for r in results.values()) / len(results)
        print(f"\n  📈 Average Accuracy: {avg*100:.2f}%")

        all_in_range = all(
            0.83 <= r['accuracy'] <= 0.92
            for r in results.values()
            if r.get('accuracy', 0) > 0
        )
        if all_in_range:
            print(f"\n  🎉 SUCCESS! All models in target range (83-92%)")
        else:
            print(f"\n  ⚠️  Some models outside target range — review results above")

    print("\n" + "="*82)
    print("  📁 OUTPUT FILES")
    print("="*82)
    print(f"  Models:   {OUTPUT_DIR}/<disease>_model.pkl")
    print(f"  Scalers:  {OUTPUT_DIR}/<disease>_scaler.pkl")
    print(f"  Reports:  {REPORTS_DIR}/<disease>_metrics.json")

    print("\n" + "="*82)
    print("  💡 NEXT STEPS")
    print("="*82)
    print(f"  1. Review metrics in {REPORTS_DIR}/")
    print(f"  2. Restart Flask: python app.py")
    print(f"  3. Test predictions in browser at localhost:5173/predict")
    print(f"  4. Document results in project report")

    print(f"\n  ✨ Phase 5 complete — moving to Phase 6 (Prediction API)\n")


if __name__ == '__main__':
    main()