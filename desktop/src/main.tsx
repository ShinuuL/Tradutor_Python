import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import App from "./App";
import "./styles/fluent-night.css";

createRoot(document.getElementById("root")!).render(
  <StrictMode><App /></StrictMode>,
);
