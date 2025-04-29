import logo from './logo.svg';
import './App.css';
import { Environment } from "@people_and_robots/open-vp"

function App(props) {
  return (
    <div style={{ height: 400, width: "100%" }}>
      <Environment />
    </div>
  );
}

export default App;