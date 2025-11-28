import os
import json
import re
import time
import random
from typing import List, Dict, Any, Optional

from src.models import RiskCheck
from src.retrieval import retrieve_relevant_chunk, load_embedding_model

# ---------------------------
# Helpers
# ---------------------------

def _extract_json_from_text(text: str) -> Optional[Dict[str, Any]]:
    """Try to parse JSON from a text blob (full JSON or first {...} block)."""
    if not text:
        return None
    # direct parse
    try:
        parsed = json.loads(text)
        if isinstance(parsed, dict):
            return parsed
    except Exception:
        pass

    # find first {...} block
    m = re.search(r"(\{[\s\S]*\})", text)
    if not m:
        return None
    candidate = m.group(1)
    # progressive trimming attempt
    for end in range(len(candidate), 0, -1):
        try:
            parsed = json.loads(candidate[:end])
            if isinstance(parsed, dict):
                return parsed
        except Exception:
            continue
    return None

def call_with_backoff(fn, retries=4, base_delay=1.0, factor=2.0, jitter=0.5):
    """
    Call fn() with exponential backoff for quota/rate errors.
    fn should be a zero-arg callable.
    """
    for attempt in range(retries):
        try:
            return fn()
        except Exception as e:
            err = str(e).lower()
            if "quota" in err or "429" in err or "rate" in err:
                wait = base_delay * (factor ** attempt) + random.random() * jitter
                print(f"   ⚠ Quota/rate error — retrying in {wait:.1f}s (attempt {attempt+1}/{retries})")
                time.sleep(wait)
                continue
            raise
    raise RuntimeError("Exceeded retries due to quota/rate errors.")

def local_rule_fallback(clause_name: str, policy_rule: str, relevant_text: str) -> Optional[Dict[str, Any]]:
    """A small deterministic fallback to keep the pipeline producing results when the API fails."""
    txt = (relevant_text or "").lower()
    if "confidenti" in clause_name.lower() or "confidential" in txt:
        if "2 year" in txt or "2 years" in txt:
            return {
                "clause_name": clause_name,
                "policy_rule": policy_rule,
                "extracted_text": relevant_text[:400],
                "is_violation": True,
                "risk_level": "MEDIUM",
                "citation": "SECTION (fallback)",
                "reasoning": "Found confidentiality duration 2 years but policy requires >= 3 years (fallback)."
            }
    if "liability" in clause_name.lower() or "cap" in clause_name.lower():
        if "limited to" in txt or "liability is limited" in txt:
            if not re.search(r"(\d+\.?\d*)\s*(x|times)?\s*(total|fees|payment)", txt):
                return {
                    "clause_name": clause_name,
                    "policy_rule": policy_rule,
                    "extracted_text": relevant_text[:400],
                    "is_violation": True,
                    "risk_level": "HIGH",
                    "citation": "SECTION (fallback)",
                    "reasoning": "Liability cap present but numeric threshold not safe per policy (fallback)."
                }
    return None

def _try_stringify(obj) -> Optional[str]:
    """
    Convert various SDK response objects into a plain string for parsing.
    Returns None if conversion fails.
    """
    if obj is None:
        return None
    if isinstance(obj, str):
        return obj

    # Try common attributes that may hold text
    for attr in ("content", "text", "output_text", "message", "payload"):
        try:
            val = getattr(obj, attr, None)
        except Exception:
            val = None
        if isinstance(val, str):
            return val
        if isinstance(val, (list, tuple)):
            parts = []
            for p in val:
                if isinstance(p, str):
                    parts.append(p)
                else:
                    try:
                        parts.append(str(p))
                    except Exception:
                        continue
            if parts:
                return "\n".join(parts)

    # dict-like => dump JSON
    try:
        if isinstance(obj, dict):
            return json.dumps(obj)
    except Exception:
        pass

    # fallback to stringification
    try:
        return str(obj)
    except Exception:
        return None

# ---------------------------
# Main analysis function
# ---------------------------

def analyze_risk_with_gemini(chunks: List[Dict[str, Any]], risk_policy: List[Dict[str, str]]) -> List[RiskCheck]:
    """
    For each rule in risk_policy:
      - retrieve the most relevant chunk using the embedding model
      - call Gemini (via google.generativeai) to produce a JSON RiskCheck
      - parse and validate into RiskCheck pydantic model
      - on API errors or parse failures, attempt a deterministic fallback
    """
    print("\n➡ Step 2: Loading BGE-M3 & Analyzing Risks...")

    # Load embedding model (BGE wrapper)
    retrieval_model = load_embedding_model()

    # Lazy import the generative SDK to avoid import-time stalls
    try:
        import google.generativeai as genai
    except Exception as e:
        print("ERROR: could not import google.generativeai:", e)
        # Return empty list so the pipeline can continue or rely on fallback
        return []

    # Configure client (use GEMINI_API_KEY or GOOGLE_API_KEY)
    genai.configure(api_key=os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_API_KEY"))

    # Preferred model: override with env var if needed
    preferred_model = os.environ.get("PREFERRED_GEMINI_MODEL", "models/gemini-flash-latest")
    print(f"   ✅ Using model: {preferred_model}")

    # Try creating a GenerativeModel wrapper if SDK supports it
    try:
        generation_config = {"response_mime_type": "application/json"}
        gemini_model = genai.GenerativeModel(preferred_model, generation_config=generation_config)
    except Exception:
        gemini_model = None

    all_risk_checks: List[RiskCheck] = []

    for rule in risk_policy:
        clause_name = rule.get("clause_name", "Unnamed Clause")
        policy_rule = rule.get("policy_rule", "")

        print(f"\n   ...Processing '{clause_name}'")

        # Retrieve the most relevant chunk
        relevant_context = retrieve_relevant_chunk(retrieval_model, chunks, clause_name + ": " + policy_rule)

        # Build the prompt asking for strict JSON output
        prompt = f"""
Policy Rule: {policy_rule}
Relevant Contract Text:
---
{relevant_context}
---
Task: Compare the text against the rule. Return a single JSON object matching:
{{ 
"clause_name":"...", "policy_rule":"...", "extracted_text":"...", 
"is_violation": true|false, "risk_level":"LOW|MEDIUM|HIGH", "citation":"...", "reasoning":"..."
}}
"""

        try:
            # choose and call generation method via wrapper or direct SDK methods
            def _call():
                if gemini_model is not None:
                    return gemini_model.generate_content(prompt)
                if hasattr(genai, "generate_content"):
                    return genai.generate_content(model=preferred_model, prompt=prompt)
                if hasattr(genai, "generate"):
                    return genai.generate(prompt, model=preferred_model)
                raise RuntimeError("No supported generate method found in genai SDK.")

            # Call with backoff to handle transient quota errors
            response = call_with_backoff(_call, retries=3)

            # Robust extraction: try common response shapes
            content_text: Optional[str] = None

            # 1) Common: response.candidates[0]
            if hasattr(response, "candidates") and getattr(response, "candidates"):
                cand0 = response.candidates[0]
                # cand0.content could itself be an object; attempt to stringify sensibly
                content_text = _try_stringify(getattr(cand0, "content", None))
                if not content_text:
                    content_text = _try_stringify(getattr(cand0, "text", None))
                if not content_text:
                    content_text = _try_stringify(cand0)

            # 2) Some SDKs use 'output' or 'outputs'
            if not content_text and hasattr(response, "output"):
                out = response.output
                if isinstance(out, (list, tuple)) and out:
                    content_text = _try_stringify(out[0])
                    if not content_text and hasattr(out[0], "text"):
                        content_text = _try_stringify(out[0].text)
                else:
                    content_text = _try_stringify(out)

            # 3) Some responses expose .text directly
            if not content_text and hasattr(response, "text"):
                content_text = _try_stringify(getattr(response, "text"))

            # 4) Final fallback
            if not content_text:
                content_text = _try_stringify(response)

            if content_text is None:
                content_text = ""

            # -----------------------
            # NEW: unwrap protobuf-like "parts { text: \"...\" }" wrappers
            # -----------------------
            if content_text and "parts" in content_text and "text:" in content_text:
                m = re.search(r'text:\s*"(.*?)"\s*\}', content_text, flags=re.DOTALL)
                if m:
                    inner = m.group(1)
                    try:
                        inner_unescaped = inner.encode("utf-8").decode("unicode_escape")
                    except Exception:
                        inner_unescaped = inner.replace('\\"', '"').replace('\\n', '\n')
                    content_text = inner_unescaped.strip()

            # Try extracting JSON from the content text
            json_dict = _extract_json_from_text(content_text)
            if json_dict is None:
                print("   🚨 JSON not found in model output. RAW (truncated):")
                print(content_text[:1000])
                # try deterministic fallback
                fb = local_rule_fallback(clause_name, policy_rule, relevant_context)
                if fb:
                    try:
                        all_risk_checks.append(RiskCheck(**fb))
                        print("   ✅ Added fallback RiskCheck for", clause_name)
                    except Exception as ex:
                        print("   ❌ Fallback RiskCheck creation failed:", ex)
                continue

            # Validate and append RiskCheck
            try:
                rc = RiskCheck(**json_dict)
                all_risk_checks.append(rc)
                print(f"   Parsed RiskCheck for '{clause_name}'")
            except Exception as e_rc:
                print("   RiskCheck validation error:", e_rc)
                print("   Parsed JSON:", json_dict)
                fb = local_rule_fallback(clause_name, policy_rule, relevant_context)
                if fb:
                    try:
                        all_risk_checks.append(RiskCheck(**fb))
                        print("   ✅ Added fallback RiskCheck after validation failure for", clause_name)
                    except Exception as ex:
                        print("   ❌ fallback also failed:", ex)
                continue

        except Exception as e:
            print(f"🚨 Error calling model `{preferred_model}` for '{clause_name}': {e}")
            # Final fallback attempt on error
            fb = local_rule_fallback(clause_name, policy_rule, relevant_context)
            if fb:
                try:
                    all_risk_checks.append(RiskCheck(**fb))
                    print("   ✅ Added fallback RiskCheck after error.")
                except Exception as ex:
                    print("   ❌ fallback also failed:", ex)
            continue

    return all_risk_checks
# ---------- Add this helper section to analysis.py ----------

from typing import Tuple

def _risk_score_for_level(level: str) -> float:
    """Numeric score for a risk level used in weighted percentage."""
    lvl = (level or "").upper()
    if lvl == "HIGH":
        return 1.0
    if lvl == "MEDIUM":
        return 0.5
    if lvl == "LOW":
        return 0.2
    return 0.0

def compute_overall_risk(risk_checks: List[RiskCheck],
                         method: str = "weighted") -> Dict[str, Any]:
    """
    Compute an overall risk summary.

    method:
      - "simple": percent = (number of violations / total rules) * 100
      - "weighted": percent = (sum(scores for violations) / sum(max_scores)) * 100
          where max_score per-rule = 1.0 (HIGH). For non-violation, score=0.
    Returns a dict containing:
      - total_rules, violations_count, overall_percent, method
      - weighted_score (if method==weighted)
      - highly_violated: list of RiskCheck items considered 'highly violated'
    """
    total = len(risk_checks)
    if total == 0:
        return {
            "total_rules": 0,
            "violations_count": 0,
            "overall_percent": 0.0,
            "method": method,
            "highly_violated": []
        }

    # Simple counting of violations
    violations = [r for r in risk_checks if getattr(r, "is_violation", False) is True]
    violations_count = len(violations)

    if method == "simple":
        overall_percent = (violations_count / total) * 100.0
    else:
        # weighted: use risk level numeric mapping; treat non-violations as score 0
        numerator = 0.0
        denominator = 0.0
        for r in risk_checks:
            max_score = 1.0  # highest possible per-rule (HIGH -> 1.0)
            denominator += max_score
            if getattr(r, "is_violation", False):
                numerator += _risk_score_for_level(getattr(r, "risk_level", ""))
        overall_percent = (numerator / denominator) * 100.0

    # Highly violated rules: flagged if is_violation True AND risk_level == HIGH,
    # or if reasoning contains words like "missing" or "omission" (helps surface missing-required clauses)
    highly_violated = []
    for r in risk_checks:
        if getattr(r, "is_violation", False):
            lvl = (getattr(r, "risk_level", "") or "").upper()
            reason = (getattr(r, "reasoning", "") or "").lower()
            if lvl == "HIGH" or "missing" in reason or "omission" in reason:
                highly_violated.append({
                    "clause_name": getattr(r, "clause_name", ""),
                    "policy_rule": getattr(r, "policy_rule", ""),
                    "extracted_text": getattr(r, "extracted_text", ""),
                    "risk_level": getattr(r, "risk_level", ""),
                    "citation": getattr(r, "citation", ""),
                    "reasoning": getattr(r, "reasoning", "")
                })

    summary = {
        "total_rules": total,
        "violations_count": violations_count,
        "overall_percent": round(overall_percent, 2),
        "method": method,
        "highly_violated": highly_violated
    }
    return summary

# ---------- End helper section ----------

# ---------- Small integration: print & return summary from analyze_risk_with_gemini ----------

# Inside analyze_risk_with_gemini, just before the final `return all_risk_checks`,
# add these lines to compute & print the summary (non-breaking):

    # <-- after collecting all_risk_checks in the loop and before return
    try:
        # compute both simple and weighted summaries and print them
        simple_summary = compute_overall_risk(all_risk_checks, method="simple")
        weighted_summary = compute_overall_risk(all_risk_checks, method="weighted")

        print("\n➡ Overall risk summary (simple count):")
        print(f"   Rules checked: {simple_summary['total_rules']}")
        print(f"   Violations found: {simple_summary['violations_count']}")
        print(f"   Overall risk: {simple_summary['overall_percent']}%")

        print("\n➡ Overall risk summary (weighted by severity):")
        print(f"   Overall risk (weighted): {weighted_summary['overall_percent']}%")
        if weighted_summary["highly_violated"]:
            print("\n   Highly violated rules:")
            for hv in weighted_summary["highly_violated"]:
                print(f"    - {hv['clause_name']} [{hv['risk_level']}] — {hv['reasoning'][:140]}")
        else:
            print("   None flagged as highly violated.")
    except Exception as _e:
        # Never crash on summary printing
        print("   ⚠ Error computing summary:", _e)

    # then return as before
    return all_risk_checks

# ---------- End integration ----------

