import React, { useState } from 'react';

import './style.css';

function Chatbot({ contractContent, selectedFile, getActualContentString }) {
  const [messages, setMessages] = useState([]);
  const [question, setQuestion] = useState('');
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState(null);

  const handleSendMessage = async () => {
    if (!question.trim()) return;

    const userMessage = { sender: 'user', text: question };
    setMessages((prevMessages) => [...prevMessages, userMessage]);
    setQuestion('');
    setLoading(true);
    setError(null);

    try {
      const actualContractContent = await getActualContentString(); // Get content dynamically
      
      const formData = new FormData();
      formData.append('question', question);
      formData.append('contract_content', actualContractContent);

      const response = await fetch('http://localhost:5000/chat', {
        method: 'POST',
        body: formData,
      });

      if (!response.ok) {
        const errorData = await response.json();
        throw new Error(errorData.error || 'Failed to get answer from chatbot');
      }

      const data = await response.json();
      const botResponseText = data.message || data.answer;
      const botMessage = { sender: 'bot', text: botResponseText };
      setMessages((prevMessages) => [...prevMessages, botMessage]);
    } catch (err) {
      setError(err.message);
      setMessages((prevMessages) => [
        ...prevMessages,
        { sender: 'bot', text: `Error: ${err.message}` },
      ]);
    }
    setLoading(false);
  };

  return (
    <div className="chatbot-container">
      <div className="chatbot-messages">
        {messages.length === 0 && <p className="no-messages">Ask me anything about the contract!</p>}
        {messages.map((msg, index) => (
          <div key={index} className={`message-bubble ${msg.sender}`}>
            {msg.text}
          </div>
        ))}
        {loading && <div className="message-bubble bot loading">Typing...</div>}
        {error && <div className="message-bubble bot error">Error: {error}</div>}
      </div>
      <div className="chatbot-input-area">
        <input
          type="text"
          value={question}
          onChange={(e) => setQuestion(e.target.value)}
          onKeyPress={(e) => {
            if (e.key === 'Enter') handleSendMessage();
          }}
          placeholder="Ask a question about the contract..."
          disabled={loading}
        />
        <button onClick={handleSendMessage} disabled={loading}>Send</button>
      </div>
    </div>
  );
}

export default Chatbot;
