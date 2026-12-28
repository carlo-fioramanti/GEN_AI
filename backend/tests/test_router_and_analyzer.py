"""Test unitari per Patch Analyzer statico e Router deterministico (incluso degradazione fallback)."""

from __future__ import annotations

from app.schemas import RouterPolicyConfig
from app.services.patch_analyzer import analyze_unified_diff
from app.services.router_service import decide_route


SAMPLE_AUTH_DIFF = """--- a/auth.py
+++ b/auth.py
@@ -10,4 +10,7 @@
 def validate_token(token):
-    return True
+    if not token:
+        return False
+    return check_expiry(token)
"""

SAMPLE_SIMPLE_DIFF = """--- a/utils.py
+++ b/utils.py
@@ -1,3 +1,4 @@
 def greet(name):
+    \"\"\"Restituisce un saluto.\"\"\"
     return f"Ciao {name}"
"""


def test_patch_analyzer_extracts_signals_and_sensitive_paths() -> None:
    res = analyze_unified_diff(
        SAMPLE_AUTH_DIFF,
        sensitive_patterns=["auth", "security"],
        has_repository=True,
    )
    assert res.status == "analyzed"
    assert res.files_changed == 1
    assert res.file_paths == ["auth.py"]
    assert res.lines_added == 3
    assert res.lines_removed == 1
    assert res.total_changed_lines == 4
    assert res.critical_files_touched is True
    assert res.matched_sensitive_patterns == ["auth"]
    assert res.test_files_touched is False


def test_patch_analyzer_handles_no_repo_empty_and_malformed() -> None:
    no_repo = analyze_unified_diff(None, has_repository=False)
    assert no_repo.status == "not_applicable"

    empty = analyze_unified_diff("   ", has_repository=True)
    assert empty.status == "empty"

    malformed = analyze_unified_diff("just some random text not a diff", has_repository=True)
    assert malformed.status == "malformed"
    assert len(malformed.parse_warnings) >= 1


def test_router_respects_user_overrides_and_honest_verification_fallback() -> None:
    auth_patch = analyze_unified_diff(SAMPLE_AUTH_DIFF, sensitive_patterns=["auth"], has_repository=True)

    # Override MAI prevale anche su alto rischio
    never_dec = decide_route("high", auth_patch, user_override="never", verification_available=True)
    assert never_dec.strategy == "direct"
    assert never_dec.requested_strategy == "direct"

    # Override SEMPRE senza verifica -> debate_judge
    always_dec = decide_route("low", None, user_override="always", force_verification=False)
    assert always_dec.strategy == "debate_judge"

    # Override SEMPRE con verifica ma sandbox disabilitata -> degrada strategy a debate_judge
    always_verify_fallback = decide_route(
        "low", auth_patch, user_override="always", force_verification=True, verification_available=False
    )
    assert always_verify_fallback.requested_strategy == "debate_judge_verify"
    assert always_verify_fallback.strategy == "debate_judge"
    assert always_verify_fallback.verification_requested is True
    assert always_verify_fallback.verification_fallback is True
    assert always_verify_fallback.fallback_reason == "verification_unavailable"

    # Con sandbox disponibile -> esegue davvero debate_judge_verify
    always_verify_ok = decide_route(
        "low", auth_patch, user_override="always", force_verification=True, verification_available=True
    )
    assert always_verify_ok.strategy == "debate_judge_verify"
    assert always_verify_ok.verification_fallback is False


def test_router_auto_branches_low_medium_high_and_malformed() -> None:
    policy = RouterPolicyConfig(
        large_diff_lines_threshold=40,
        many_files_threshold=3,
        sensitive_path_patterns=["auth", "token"],
    )
    simple_patch = analyze_unified_diff(SAMPLE_SIMPLE_DIFF, sensitive_patterns=policy.sensitive_path_patterns)
    auth_patch = analyze_unified_diff(SAMPLE_AUTH_DIFF, sensitive_patterns=policy.sensitive_path_patterns)
    malformed = analyze_unified_diff("bad diff", has_repository=True)

    d_low = decide_route("low", simple_patch, user_override="auto", policy=policy)
    assert d_low.strategy == "direct"

    no_repo = analyze_unified_diff(None, has_repository=False)
    d_med = decide_route("medium", no_repo, user_override="auto", policy=policy)
    assert d_med.strategy == "debate_judge"
    assert d_med.signals["patch_status"] == "not_applicable"

    # High con sandbox disabilitata -> degrada a debate_judge + fallback_reason esplicito
    d_high_fallback = decide_route(
        "high", auth_patch, user_override="auto", verification_available=False, policy=policy
    )
    assert d_high_fallback.requested_strategy == "debate_judge_verify"
    assert d_high_fallback.strategy == "debate_judge"
    assert d_high_fallback.verification_fallback is True
    assert d_high_fallback.fallback_reason == "verification_unavailable"

    # High con sandbox attiva -> debate_judge_verify reale
    d_high_real = decide_route(
        "high", auth_patch, user_override="auto", verification_available=True, policy=policy
    )
    assert d_high_real.strategy == "debate_judge_verify"
    assert d_high_real.verification_fallback is False

    d_bad = decide_route("low", malformed, user_override="auto", policy=policy)
    assert d_bad.strategy == "debate_judge"
