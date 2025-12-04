
from flask import Flask, request, jsonify
from flask_cors import CORS
from dotenv import load_dotenv
import os
from tempfile import mkstemp # Changed from NamedTemporaryFile
import json # Added for handling policy data from form data

from pydantic import BaseModel, Field
from typing import List, Dict, Any

from src.ingestion import chunk_file_with_unstructured
from src.analysis import (
    analyze_risk_with_gemini,
    generate_policies_with_gemini,
    compute_overall_risk, # Imported compute_overall_risk
    answer_question_with_gemini # Imported for chatbot
)
from src.models import RiskCheck, PolicyRule # Added PolicyRule import

# Load environment variables
load_dotenv()

app = Flask(__name__)
CORS(app) # Enable CORS for all origins

class PolicyRule(BaseModel):
    clause_name: str
    policy_rule: str
    risk_level_if_violated: str

class AnalyzeRequest(BaseModel):
    contract_content: str
    policy: List[PolicyRule]

class PolicyGenerationRequest(BaseModel):
    contract_content: str

@app.route('/')
def home():
    return "Legal Risk Analyzer API"

@app.route('/generate-policies', methods=['POST'])
def generate_policies():
    fd = None  # File descriptor
    temp_file_path = None # File path
    try:
        if not (os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_API_KEY")):
            return jsonify({"error": "API keys not set. Please set GEMINI_API_KEY or GOOGLE_API_KEY in your .env"}), 500
        
        contract_content = ""
        if request.is_json:
            data = request.json
            policy_gen_request = PolicyGenerationRequest(**data)
            contract_content = policy_gen_request.contract_content
        elif 'file' in request.files:
            file = request.files['file']
            contract_content = file.read().decode('utf-8')
        elif 'contract_content' in request.form: # Handle text content from form data
            contract_content = request.form.get('contract_content', '')
        else:
            return jsonify({"error": "No contract content or file provided."}), 400

        if not contract_content:
            return jsonify({"error": "Contract content is empty."}), 400

        # Create temporary file
        fd, temp_file_path = mkstemp(suffix=".txt")
        with os.fdopen(fd, 'w', encoding='utf-8') as tmp:
            tmp.write(contract_content)

        generated_policies = generate_policies_with_gemini(contract_content)

        response_policies = [
            {
                "clause_name": p.clause_name,
                "policy_rule": p.policy_rule,
                "risk_level_if_violated": p.risk_level_if_violated
            }
            for p in generated_policies
        ]

        return jsonify(response_policies)

    except Exception as e:
        app.logger.error(f"Error during policy generation: {e}")
        return jsonify({"error": str(e)}), 500
    finally:
        if temp_file_path and os.path.exists(temp_file_path):
            os.remove(temp_file_path) # Clean up temp file


@app.route('/chat', methods=['POST'])
def chat_with_contract():
    fd = None
    temp_file_path = None
    try:
        if not (os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_API_KEY")):
            return jsonify({"error": "API keys not set. Please set GEMINI_API_KEY or GOOGLE_API_KEY in your .env"}), 500
        
        question = request.form.get('question', '')
        contract_content = request.form.get('contract_content', '')

        if not question:
            return jsonify({"error": "No question provided."}), 400
        if not contract_content:
            return jsonify({"message": "Provided contract details for chatting further."}), 200
        
        # For answering questions, we don't need to chunk, just pass the full content
        answer = answer_question_with_gemini(question, contract_content)

        return jsonify({"answer": answer})

    except Exception as e:
        app.logger.error(f"Error during chatbot interaction: {e}")
        return jsonify({"error": str(e)}), 500
    finally:
        # No temp file for chat, so nothing to remove here unless we later decide to chunk for chat
        pass


@app.route('/analyze', methods=['POST'])
def analyze_contract():
    fd = None # File descriptor
    temp_file_path = None # File path
    try:
        if not (os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_API_KEY")):
            return jsonify({"error": "API keys not set. Please set GEMINI_API_KEY or GOOGLE_API_KEY in your .env"}), 500

        contract_content = ""
        policy_data = []

        if request.is_json:
            data = request.json
            analyze_request = AnalyzeRequest(**data)
            contract_content = analyze_request.contract_content
            policy_data = [p.model_dump() for p in analyze_request.policy]
        elif 'file' in request.files:
            file = request.files['file']
            contract_content = file.read().decode('utf-8')
            policy_json = request.form.get('policy')
            if policy_json:
                policy_data = json.loads(policy_json)
            else:
                return jsonify({"error": "Policy data not provided with file upload."}), 400
        elif 'contract_content' in request.form: # Handle text content from form data
            contract_content = request.form.get('contract_content', '')
            policy_json = request.form.get('policy')
            if policy_json:
                policy_data = json.loads(policy_json)
            else:
                return jsonify({"error": "Policy data not provided with text content."}), 400
        else:
            return jsonify({"error": "No contract content or file provided for analysis."}), 400

        if not contract_content:
            return jsonify({"error": "Contract content is empty."}), 400

        # Create temporary file
        fd, temp_file_path = mkstemp(suffix=".txt")
        with os.fdopen(fd, 'w', encoding='utf-8') as tmp:
            tmp.write(contract_content)

        chunks = chunk_file_with_unstructured(temp_file_path)

        if not chunks:
            return jsonify({"error": "No chunks generated from the contract content."}), 400

        results: List[RiskCheck] = analyze_risk_with_gemini(chunks, policy_data)

        overall_summary = compute_overall_risk(results, method="weighted") # Compute overall risk
        
        response_results = [
            {
                "clause_name": r.clause_name,
                "is_violation": r.is_violation,
                "policy_rule": r.policy_rule,
                "extracted_text": r.extracted_text,
                "reasoning": r.reasoning,
                "risk_level": r.risk_level,
                "citation": r.citation
            }
            for r in results
        ]

        return jsonify({"analysis_results": response_results, "overall_risk_summary": overall_summary}) # Return both

    except Exception as e:
        app.logger.error(f"Error during analysis: {e}")
        return jsonify({"error": str(e)}), 500
    finally:
        if temp_file_path and os.path.exists(temp_file_path):
            os.remove(temp_file_path) # Clean up temp file

if __name__ == '__main__':
    app.run(debug=True, port=5000)
