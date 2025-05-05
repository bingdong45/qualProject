import './App.css';
import React, { useState } from 'react';
import { Environment } from "@people_and_robots/open-vp";
import { imperativeTypes, imperativeDrawers } from "@people_and_robots/open-vp-example";
import { PrimitiveType } from "@people_and_robots/open-core";

function App() {
  // const [inputText, setInputText] = useState('');
  // const [response, setResponse] = useState('');

  // const sendTextToFlask = async () => {
  //   try {
  //     const res = await fetch(`${process.env.REACT_APP_API_BASE}/send-text`, {
  //       method: 'POST',
  //       headers: { 'Content-Type': 'application/json' },
  //       body: JSON.stringify({ text: inputText }),
  //     });
  //     const data = await res.json();
  //     setResponse(data.response);
  //   } catch (err) {
  //     console.error('Error:', err);
  //   }
  // };

  return (
    
    <div style={{ height: 400, width: "100%" }}>
      <Environment 
        initial={{
          programSpec: {
            drawers: imperativeDrawers,
            objectTypes: imperativeTypes,
          },
        }}
      />
    </div>
  );
}

export default App;