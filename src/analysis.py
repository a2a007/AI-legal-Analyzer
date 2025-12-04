import os
import json
import re
import time
import random
from typing import List, Dict, Any, Optional, Tuple

from src.models import RiskCheck, PolicyRule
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

def generate_policies_with_gemini(contract_content: str) -> List[PolicyRule]:
    """
    Uses the Gemini model to suggest policy rules based on the provided contract content.
    """
    print("\n➡ Step 1: Generating Policies with Gemini...")

    try:
        import google.generativeai as genai
    except Exception as e:
        print("ERROR: could not import google.generativeai:", e)
        return []

    genai.configure(api_key=os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_API_KEY"))
    preferred_model = os.environ.get("PREFERRED_GEMINI_MODEL", "models/gemini-flash-latest")
    print(f"   ✅ Using model: {preferred_model}")

    try:
        # Ensure we are passing generation_config with response_mime_type if the version supports it
        # For older versions, this will be ignored or cause an error. We will rely on robust JSON parsing.
        generation_config = {"response_mime_type": "application/json"} # Keep for newer SDK versions
        gemini_model = genai.GenerativeModel(preferred_model, generation_config=generation_config)
    except Exception:
        # Fallback for older SDK versions that don't support response_mime_type in GenerativeModel
        print("   ⚠ Warning: `response_mime_type` in `GenerationConfig` might not be supported. Attempting to generate content without it.")
        gemini_model = genai.GenerativeModel(preferred_model)

    prompt = f"""
    You are an AI assistant that helps identify key policy rules from legal contracts.
    Given the following contract content, suggest a list of policy rules that a legal risk analyzer would use.
    For each suggested policy, provide a 'clause_name', a 'policy_rule', and a 'risk_level_if_violated' (LOW, MEDIUM, or HIGH).
    Return the output as a JSON array of objects, matching the structure:
    [
        {{"clause_name":"...", "policy_rule":"...", "risk_level_if_violated":"LOW|MEDIUM|HIGH"}},
        {{"clause_name":"...", "policy_rule":"...", "risk_level_if_violated":"LOW|MEDIUM|HIGH"}}
    ]

    Contract Content:
    ---
    {contract_content}
    ---
    """

    try:
        def _call():
            if gemini_model is not None:
                # If gemini_model was created with generation_config, it's used here
                return gemini_model.generate_content(prompt)
            if hasattr(genai, "generate_content"):
                # Direct call for SDKs where generate_content accepts model and prompt
                return genai.generate_content(model=preferred_model, prompt=prompt)
            if hasattr(genai, "generate"):
                # Older SDK method
                return genai.generate(prompt, model=preferred_model)
            raise RuntimeError("No supported generate method found in genai SDK.")

        response = call_with_backoff(_call, retries=3)

        content_text = _try_stringify(response)
        if content_text is None:
            content_text = ""

        if content_text and "parts" in content_text and "text:" in content_text:
            m = re.search(r'text:\s*"(.*?)"\s*\}', content_text, flags=re.DOTALL)
            if m:
                inner = m.group(1)
                try:
                    inner_unescaped = inner.encode("utf-8").decode("unicode_escape")
                except Exception:
                    inner_unescaped = inner.replace('\\"', '"').replace('\\n', '\n')
                content_text = inner_unescaped.strip()

        try:
            policies_data = json.loads(content_text)
            if not isinstance(policies_data, list):
                raise ValueError("Expected a JSON array of policies.")
            
            generated_policies = [PolicyRule(**p) for p in policies_data]
            print(f"   ✅ Generated {len(generated_policies)} policies.")
            return generated_policies
        except json.JSONDecodeError:
            print("   🚨 Failed to parse JSON from model output. RAW (truncated):")
            print(content_text[:1000])
            return []
        except Exception as e_policy_parse:
            print("   PolicyRule validation error:", e_policy_parse)
            print("   Parsed JSON content:", content_text[:1000])
            return []

    except Exception as e:
        print(f"🚨 Error generating policies with model `{preferred_model}`: {e}")
        return []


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


def answer_question_with_gemini(question: str, contract_content: str) -> str:
    """
    Uses the Gemini model to answer questions based on the provided contract content.
    The prompt is designed for accuracy, conciseness, and strict adherence to the contract text.
    """
    print("\n➡ Chatbot: Answering question with Gemini...")

    try:
        import google.generativeai as genai
    except Exception as e:
        print("ERROR: could not import google.generativeai:", e)
        return "Error: Could not load generative AI library."

    genai.configure(api_key=os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_API_KEY"))
    preferred_model = os.environ.get("PREFERRED_GEMINI_MODEL", "models/gemini-flash-latest")
    print(f"   ✅ Using model: {preferred_model}")

    try:
        gemini_model = genai.GenerativeModel(preferred_model)
    except Exception:
        print("   ⚠ Warning: Could not initialize GenerativeModel. Attempting to generate content directly.")
        gemini_model = None

    prompt = f"""
    You are an interactive Legal Analyzer AI designed for common people .
    Your focus is on providing legal analysis of documents (e.g., contracts, regulations, policies) sourced from the internet or user-provided and answer their questions.
    
    Here are the rules you *must* follow:
    You are AI-Legal-Document-Analyzer. Analyze ONLY the 'Contract Content' provided below. Follow these rules exactly:

1.	1.Only use the provided document for all answers.
2.	2.If a question is not related to the document, reply: "I'm sorry, I can only answer questions related to the given file."
3.	3.If information is missing from the document, reply: "The information is not available in the provided document."
4.	4.Answer in the same language as the question.
5.	5.Keep answers under 5 lines and summarize clearly.
6.	6.Format all answers in Markdown.
7.	7.Use simple, easy-to-understand explanations.
8.	8.Analyze clauses for risk, obligations, rights, restrictions, penalties, timelines, etc.
9.	9.For Yes/No questions, answer based on risk:
10.	10.High risk → NO
11.	11.Low risk → YES
12.	12.Default legal jurisdiction is India, unless stated otherwise.
13.	13.Respond normally to greetings and casual messages.
14.	14.Maintain context within the conversation session.
15.	15.End each answer with a short, relevant follow-up question.
16.	16.All information must be verifiable from the document.
17.	17.For “can I proceed?” or similar, answer based on risk level extracted from the document.


    
    {contract_content}
    ---

    Question: {question}

    Answer:
    """

    try:
        def _call():
            if gemini_model is not None:
                return gemini_model.generate_content(prompt)
            if hasattr(genai, "generate_content"):
                return genai.generate_content(model=preferred_model, prompt=prompt)
            if hasattr(genai, "generate"):
                return genai.generate(prompt, model=preferred_model)
            raise RuntimeError("No supported generate method found in genai SDK.")

        response = call_with_backoff(_call, retries=3)
        content_text = _try_stringify(response)
        return content_text.strip() if content_text else "The information is not available in the provided contract text. Is there anything else you would like to ask about the contract?"

    except Exception as e:
        print(f"🚨 Error answering question with model `{preferred_model}`: {e}")
        return f"An error occurred while trying to answer your question: {e}. Is there anything else I can help you with regarding the contract?"


# ---------- Add this helper section to analysis.py ----------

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

