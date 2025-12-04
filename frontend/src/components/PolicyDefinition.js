import React, { useState, useEffect } from 'react';
import './style.css';

const defaultPolicies = [
  { clause_name: 'Confidentiality Term', policy_rule: 'The confidentiality obligation must last for at least 3 years.', risk_level_if_violated: 'Medium' },
  { clause_name: 'Liability Cap', policy_rule: 'The liability cap must not exceed 1.5x the total fees paid.', risk_level_if_violated: 'High' }
];

function PolicyDefinition({ policies, onPolicyChange, onGeneratePolicies, contractContent }) {
  const [newClauseName, setNewClauseName] = useState('');
  const [newPolicyRule, setNewPolicyRule] = useState('');
  const [newRiskLevel, setNewRiskLevel] = useState('Medium');

  const handleAddPolicy = () => {
    if (newClauseName && newPolicyRule) {
      const updatedPolicies = [...policies, {
        clause_name: newClauseName,
        policy_rule: newPolicyRule,
        risk_level_if_violated: newRiskLevel
      }];
      onPolicyChange(updatedPolicies);
      setNewClauseName('');
      setNewPolicyRule('');
      setNewRiskLevel('Medium');
    }
  };

  const handleResetPolicies = () => {
    onPolicyChange(defaultPolicies);
  };

  const handleClearAllPolicies = () => {
    onPolicyChange([]);
  };

  const handleRemovePolicy = (indexToRemove) => {
    const updatedPolicies = policies.filter((_, index) => index !== indexToRemove);
    onPolicyChange(updatedPolicies);
  };

  return (
    <div className="policy-definition">
      <h3>Current Policies:</h3>
      {
        policies.length === 0 ? (
          <p>No policies defined yet.</p>
        ) : (
          <ul>
            {policies.map((policy, index) => (
              <li key={index} className="policy-item">
                <div>
                  <strong>{policy.clause_name}:</strong> {policy.policy_rule} (Risk: {policy.risk_level_if_violated})
                </div>
                <button onClick={() => handleRemovePolicy(index)} className="remove-policy-button secondary">Remove</button>
              </li>
            ))}
          </ul>
        )
      }

      <div className="policy-actions">
        <button onClick={() => onGeneratePolicies(contractContent, contractContent ? 'text' : 'file')} disabled={!contractContent}>Generate Policies from Contract</button>
        <button onClick={handleResetPolicies} className="secondary" style={{ marginLeft: '10px' }}>Reset Policies</button>
        <button onClick={handleClearAllPolicies} className="secondary" style={{ marginLeft: '10px' }}>Clear All Policies</button>
      </div>

      <h3>Add New Policy:</h3>
      <div className="add-policy-form">
        <input
          type="text"
          placeholder="Clause Name"
          value={newClauseName}
          onChange={(e) => setNewClauseName(e.target.value)}
        />
        <input
          type="text"
          placeholder="Policy Rule"
          value={newPolicyRule}
          onChange={(e) => setNewPolicyRule(e.target.value)}
        />
        <select value={newRiskLevel} onChange={(e) => setNewRiskLevel(e.target.value)}>
          <option value="Low">Low</option>
          <option value="Medium">Medium</option>
          <option value="High">High</option>
        </select>
        <button onClick={handleAddPolicy}>Add Policy</button>
      </div>
    </div>
  );
}

export default PolicyDefinition;
