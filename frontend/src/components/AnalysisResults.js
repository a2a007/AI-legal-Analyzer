import React from 'react';
import './style.css';

function AnalysisResults({ results, overallRiskSummary }) {
  if (!results || results.length === 0) {
    return <div className="analysis-results">No analysis results to display.</div>;
  }

  const isLowRisk = overallRiskSummary && overallRiskSummary.overall_percent < 20;

  return (
    <div className="analysis-results">
      {overallRiskSummary && (
        <div className="overall-risk-summary">
          <h3>Overall Risk Summary:</h3>
          {isLowRisk && (
            <p className="low-risk-indicator">✅ Low Risk Document - You can proceed.</p>
          )}
          <p><strong>Total Rules Checked:</strong> {overallRiskSummary.total_rules}</p>
          <p><strong>Violations Found:</strong> {overallRiskSummary.violations_count}</p>
          <p><strong>Overall Risk Percentage:</strong> {overallRiskSummary.overall_percent}%</p>
          {overallRiskSummary.highly_violated && overallRiskSummary.highly_violated.length > 0 && (
            <div>
              <h4>Highly Violated Rules:</h4>
              <ul>
                {overallRiskSummary.highly_violated.map((hv, idx) => (
                  <li key={idx}>
                    <strong>{hv.clause_name}</strong> [{hv.risk_level}] - {hv.reasoning}
                  </li>
                ))}
              </ul>
            </div>
          )}
        </div>
      )}

      <h2>Detailed Analysis:</h2>
      {results.map((result, index) => (
        <div key={index} className="result-item">
          <h3>Clause {index + 1}: {result.clause_name}</h3>
          <p><strong>Status:</strong> {result.is_violation ? '🚩 VIOLATION' : '✅ COMPLIANT'}</p>
          <p><strong>Rule:</strong> {result.policy_rule}</p>
          <p><strong>Found Text:</strong> "{result.extracted_text}"</p>
          <p><strong>Reasoning:</strong> {result.reasoning}</p>
          <p><strong>Risk Level:</strong> {result.risk_level}</p>
          <p><strong>Citation:</strong> {result.citation}</p>
        </div>
      ))}
    </div>
  );
}

export default AnalysisResults;
