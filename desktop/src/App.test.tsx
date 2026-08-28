import { render, screen } from "@testing-library/react";
import App from "./App";

test("renders the four-stage application landmark", () => {
  render(<App />);
  expect(screen.getByRole("main")).toBeInTheDocument();
  for (const stage of ["Preparar", "Traduzir", "Revisar", "Aplicar"]) {
    expect(screen.getByRole("heading", { name: stage })).toBeInTheDocument();
  }
  expect(screen.getByRole("listitem", { current: "step" })).toHaveTextContent("Preparar");
});
