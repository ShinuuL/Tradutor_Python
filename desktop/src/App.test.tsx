import { render, screen } from "@testing-library/react";
import App from "./App";

test("renders the four-stage application landmark", () => {
  render(<App />);
  expect(screen.getByRole("main")).toBeInTheDocument();
  expect(screen.getByRole("heading", { name: "Preparar" })).toBeInTheDocument();
});
