import React, { useState } from 'react';
import './App.css';
import ContractInput from './components/ContractInput';
import PolicyDefinition from './components/PolicyDefinition';
import AnalysisResults from './components/AnalysisResults';
import Chatbot from './components/Chatbot'; // Import Chatbot component

const defaultPolicies = [
  { clause_name: 'Confidentiality Term', policy_rule: 'The confidentiality obligation must last for at least 3 years.', risk_level_if_violated: 'Medium' },
  { clause_name: 'Liability Cap', policy_rule: 'The liability cap must not exceed 1.5x the total fees paid.', risk_level_if_violated: 'High' }
];

function App() {
  const [contractContent, setContractContent] = useState(''); // Holds text from textarea
  const [selectedFile, setSelectedFile] = useState(null); // Holds File object
  const [policies, setPolicies] = useState(defaultPolicies);
  const [analysisResults, setAnalysisResults] = useState(null);
  const [overallRiskSummary, setOverallRiskSummary] = useState(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState(null);
  const [generatingPolicies, setGeneratingPolicies] = useState(false);
  const [selectedTab, setSelectedTab] = useState('analysis'); // New state for tabs: 'analysis' or 'chat'

  // Helper to get actual content (string) from either text or file
  const getActualContentString = async () => {
    if (contractContent) {
      return contractContent;
    } else if (selectedFile) {
      return new Promise((resolve) => {
        const reader = new FileReader();
        reader.onload = (e) => resolve(e.target.result);
        reader.readAsText(selectedFile);
      });
    }
    return '';
  };

  const handleAnalyze = async (inputType) => {
    setLoading(true);
    setError(null);
    setAnalysisResults(null);
    setOverallRiskSummary(null);

    const formData = new FormData();
    let url = 'http://localhost:5000/analyze';

    try {
      if (selectedFile) {
        formData.append('file', selectedFile);
      } else if (contractContent) {
        formData.append('contract_content', contractContent);
      } else {
        throw new Error("Please provide contract content or upload a file.");
      }
      formData.append('policy', JSON.stringify(policies));

      const response = await fetch(url, {
        method: 'POST',
        body: formData,
      });

      if (!response.ok) {
        const errorData = await response.json();
        throw new Error(errorData.error || 'Analysis failed');
      }

      const responseData = await response.json();
      setAnalysisResults(responseData.analysis_results);
      setOverallRiskSummary(responseData.overall_risk_summary);
    } catch (err) {
      setError(err.message);
    }
    setLoading(false);
  };

  const handleGeneratePolicies = async () => {
    setGeneratingPolicies(true);
    setError(null);

    const formData = new FormData();
    let url = 'http://localhost:5000/generate-policies';

    try {
      if (selectedFile) {
        formData.append('file', selectedFile);
      } else if (contractContent) {
        formData.append('contract_content', contractContent);
      } else {
        throw new Error("Please provide contract content or upload a file to generate policies.");
      }

      const response = await fetch(url, {
        method: 'POST',
        body: formData,
      });

      if (!response.ok) {
        const errorData = await response.json();
        throw new Error(errorData.error || 'Policy generation failed');
      }

      const data = await response.json();
      setPolicies(data); 
    } catch (err) {
      setError(err.message);
    }
    setGeneratingPolicies(false);
  };

  const handlePolicyChange = (updatedPolicies) => {
    setPolicies(updatedPolicies);
  };

  const handleClearResults = () => {
    setAnalysisResults(null);
    setOverallRiskSummary(null);
  };

  const handleContractInputChange = (content, file) => {
    if (file) {
      setSelectedFile(file);
      setContractContent(''); // Clear textarea content if a file is selected
    } else { // content provided (from textarea) or cleared
      setContractContent(content);
      setSelectedFile(null); // Clear selected file if text is entered
    }
  };

  const handleOverallReset = () => {
    handleContractInputChange('', null); // Clears text input and file selection
    setPolicies(defaultPolicies); // Resets policies to default
    handleClearResults(); // Clears analysis results
    // Optionally, navigate back to the analysis tab if needed
    setSelectedTab('analysis');
  };

  return (
    <div className="App">
      <header className="App-header">
        <h1>Legal Risk Analyzer Dashboard</h1>
        <nav className="tabs">
          <button
            className={selectedTab === 'analysis' ? 'active' : ''}
            onClick={() => setSelectedTab('analysis')}
          >
            Analysis
          </button>
          <button
            className={selectedTab === 'chat' ? 'active' : ''}
            onClick={() => setSelectedTab('chat')}
          >
            Get AI Assistance !
          </button>
        </nav>
        <button onClick={handleOverallReset} className="secondary overall-reset-button">Overall Reset</button>
      </header>
      <main>
        {selectedTab === 'analysis' && (
          <div className="analysis-container">
            <div className="input-policy-column">
              <section className="contract-input-section">
                <h2>Contract Input</h2>
                <ContractInput 
                  onAnalyze={handleAnalyze}
                  onContractInputChange={handleContractInputChange}
                  contractContent={contractContent}
                  selectedFile={selectedFile}
                />
              </section>

              <section className="policy-definition-section">
                <h2>Policy Definition</h2>
                {generatingPolicies && <p>Generating policies...</p>}
                <PolicyDefinition
                  policies={policies}
                  onPolicyChange={handlePolicyChange}
                  onGeneratePolicies={handleGeneratePolicies}
                  contractContent={contractContent || (selectedFile ? selectedFile.name : '')} 
                />
              </section>
            </div>

            <section className="analysis-results-section results-column">
              <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
                <h2>Analysis Results</h2>
                {analysisResults && (
                  <button onClick={handleClearResults} className="secondary" style={{ marginBottom: '10px' }}>Clear Results</button>
                )}
              </div>
              {loading && <p>Analyzing contract...</p>}
              {error && <p style={{ color: 'red' }}>Error: {error}</p>}
              {analysisResults && <AnalysisResults results={analysisResults} overallRiskSummary={overallRiskSummary} />}
            </section>
          </div>
        )}

        {selectedTab === 'chat' && (
          <section className="chatbot-section">
            <h2>Chat with Contract</h2>
            <Chatbot 
              contractContent={contractContent} 
              selectedFile={selectedFile}
              getActualContentString={getActualContentString} 
            />
          </section>
        )}
      </main>
    </div>
  );
}

export default App;
