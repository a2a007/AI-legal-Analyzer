import React, { useState, useEffect } from 'react';
import './style.css';

function ContractInput({ onAnalyze, onContractInputChange, contractContent, selectedFile }) {
  // No internal state for contractContent or selectedFile, as they are now props

  const handleFileChange = (event) => {
    const file = event.target.files[0];
    onContractInputChange('', file); // Clear text content, set new file
  };

  const handleTextChange = (e) => {
    const content = e.target.value;
    onContractInputChange(content, null); // Set text content, clear file
    // Clear the file input element when text is changed
    if (document.getElementById('contract-file-input')) {
        document.getElementById('contract-file-input').value = '';
    }
  };

  const handleClearInput = () => {
    onContractInputChange('', null);
    // Clear the file input element
    if (document.getElementById('contract-file-input')) {
      document.getElementById('contract-file-input').value = '';
    }
  };

  const handleSubmit = () => {
    if (selectedFile) {
      onAnalyze(selectedFile, 'file');
    } else if (contractContent) {
      onAnalyze(contractContent, 'text');
    } else {
      alert('Please enter contract content or upload a file.');
    }
  };

  return (
    <div className="contract-input">
      <textarea
        placeholder="Paste your contract content here..."
        rows="15"
        cols="80"
        value={contractContent}
        onChange={handleTextChange}
        disabled={selectedFile !== null} // Disable textarea if file is selected
      ></textarea>
      <p className="or-separator">OR</p>
      <div className="file-input-container">
        <label htmlFor="contract-file-input" className="choose-file-button">
          Choose File
        </label>
        <span className="file-name-display">
          {selectedFile ? selectedFile.name : 'No file chosen'}
        </span>
        <input
          type="file"
          id="contract-file-input"
          accept=".txt,.pdf,.docx"
          onChange={handleFileChange}
        />
      </div>
      {/* Removed the original selectedFile display <p> */}
      <br />
      <button onClick={handleSubmit}>Analyze Contract</button>
      <button onClick={handleClearInput} className="secondary" style={{ marginLeft: '10px' }}>Clear Input</button>
      
    </div>
  );
}

export default ContractInput;
