# Compatibility patch for Python 3.12 multiprocessing issue
import sys
import threading
if sys.version_info >= (3, 12):
    if not hasattr(threading.RLock, "_recursion_count"):
        threading.RLock._recursion_count = property(lambda self: 0)

import os
from dotenv import load_dotenv

# load env first thing
load_dotenv()

from src.ingestion import chunk_file_with_unstructured
from src.analysis import analyze_risk_with_gemini

def display_results(results):
    print("\n" + "=" * 60)
    print("⚖  LEGAL RISK ANALYSIS REPORT")
    print("=" * 60 + "\n")
    if not results:
        print("No results found.")
        return
    for i, r in enumerate(results):
        status = "🚩 VIOLATION" if r.is_violation else "✅ COMPLIANT"
        print(f"Clause {i+1}: {r.clause_name}")
        print(f"Status:   {status}")
        print(f"Rule:     {r.policy_rule}")
        print(f"Found:    \"{r.extracted_text}\"")
        print(f"Reason:   {r.reasoning}")
        print("-" * 50 + "\n")

def main():
    # Check API key presence (debug)
    if not (os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_API_KEY")):
        print("❌ ERROR: Please set GEMINI_API_KEY and GOOGLE_API_KEY in your .env")
        return
    print("🔑 API keys found (not printing for security).")

    input_file = "sample_contract.txt"
    if not os.path.exists(input_file):
        with open(input_file, "w", encoding="utf-8") as f:
            f.write("SECTION 8: CONFIDENTIALITY\nObligations. Confidentiality lasts 2 years.\n\nSECTION 9: LIMITATION OF LIABILITY\nCap. Liability is limited to total fees paid.")

    chunks = chunk_file_with_unstructured(input_file)
    if not chunks:
        print("❌ No chunks generated. Exiting.")
        return

    policy = [
        {"clause_name": "Confidentiality Term", "policy_rule": "The confidentiality obligation must last for at least 3 years.", "risk_level_if_violated": "Medium"},
        {"clause_name": "Liability Cap", "policy_rule": "The liability cap must not exceed 1.5x the total fees paid.", "risk_level_if_violated": "High"}
    ]

    results = analyze_risk_with_gemini(chunks, policy)
    display_results(results)

if __name__ == "__main__":
    main()
