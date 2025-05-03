import logo from './logo.svg';
import './App.css';
import React, { useState } from 'react';
import { Environment } from "@people_and_robots/open-vp"

function App() {
  const [inputText, setInputText] = useState('');
  const [response, setResponse] = useState('');

  const sendTextToFlask = async () => {
    try {
      const res = await fetch(`${process.env.REACT_APP_API_BASE}/send-text`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ text: inputText }),
      });
      const data = await res.json();
      setResponse(data.response);
    } catch (err) {
      console.error('Error:', err);
    }
  };

  return (
    <div>
      <h1>React ⇄ Flask</h1>
      <input
        type="text"
        value={inputText}
        onChange={e => setInputText(e.target.value)}
        placeholder="Type something"
      />
      <button onClick={sendTextToFlask}>Send to Flask</button>
      <p>{response}</p>
    </div>

    // <div style={{ height: 400, width: "100%" }}>
    //   <Environment />
    // </div>
  );
}

export default App;